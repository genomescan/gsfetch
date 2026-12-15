import os
import queue
import sys
import time
from collections import namedtuple
from multiprocessing import Process, Queue
from pathlib import Path
from typing import Any, Dict, List

from gsfetch.helpers.constants import DOWNLOAD_CHUNK_SIZE, DOWNLOAD_URL, LIST_FILES_URL
from gsfetch.helpers.print_functions import print_error, print_info, print_warning
from gsfetch.helpers.utils import human_readable_eta, size_of_metric_fmt
from gsfetch.options import UserInput
from gsfetch.session import Session

DownloadFile = namedtuple(
    "DownloadFile", ["url", "parameters", "byte_size", "destination"]
)


class Downloader:
    def __init__(self, user_input: UserInput, session: Session) -> None:
        self._user_input = user_input
        self._session = session
        self.printed_lines: int = 0
        self.queue = Queue()

    def run(self) -> None:
        found_files = self._prepare_download()
        # make any missing output directories
        self._create_missing_dirs(
            found_files, output_folder=self._user_input.output_folder
        )
        download_lst = self._generate_download_definitions(found_files)
        self._download_parallel(download_lst)

    def _prepare_download(self) -> list[dict[str, Any]]:
        """
        Verify the files specified with the download command and passes the approved files to the get url.
        """
        recursive_str = "true" if self._user_input.recursive else "false"
        response = self._session.get(
            LIST_FILES_URL,
            params={
                "paths": ";".join(self._user_input.download_paths),
                "recursive": recursive_str,
                "projectcode": self._user_input.project,
            },
        )

        found_files = response.json()["data"]
        if len(found_files) == 0:
            print_error("Found no files matching the current filters")
            sys.exit(1)
        if self._user_input.download_paths is not None:
            print_info(f"Found {len(found_files)} files to download")
        return found_files

    def _generate_download_definitions(
        self, files: List[Dict[str, Any]]
    ) -> list[DownloadFile]:
        download_list = []

        for file in files:
            local_path = Path(file["path"])
            # strip the project that will always be there
            local_path = Path(*local_path.parts[1:])
            url = DOWNLOAD_URL
            params = {
                "project": self._user_input.project,
                "file": file["path"],
                "projectcode": self._user_input.project,
            }
            download_list.append(
                DownloadFile(
                    url=url,
                    parameters=params,
                    byte_size=file["byte_size"],
                    destination=self._user_input.output_folder / local_path,
                )
            )
        return download_list

    def _create_missing_dirs(
        self, files: List[Dict[str, Any]], output_folder: Path
    ) -> None:
        if not output_folder.exists():
            os.makedirs(output_folder)

        for file in files:
            local_path = Path(file["path"])
            # strip the project that will always be there
            local_path = Path(*local_path.parts[1:])
            wanted_dir = output_folder / local_path.parent
            os.makedirs(wanted_dir, exist_ok=True)

    def _download_parallel(self, download_lst: list[DownloadFile]) -> None:
        current_processes_amount = 0
        max_process_amount = int(self._user_input.threads)
        total_nr_processes = len(download_lst)
        finished_nr_processes = 0
        failed_files = []
        current_process_index = 0
        downloaded_bytes = 0
        processes = []
        total_sum = sum(dd.byte_size for dd in download_lst)
        active_downloads: dict[int, int] = {}

        for index, download_def in enumerate(download_lst):
            processes.append(
                Process(
                    target=self._download_single_process,
                    kwargs={"index": index, "download_def": download_def},
                )
            )

        start = time.time()
        started = []
        while True:
            if (
                current_processes_amount < max_process_amount
                and finished_nr_processes < total_nr_processes
                and current_process_index < total_nr_processes
            ):
                processes[current_process_index].start()
                started.append(processes[current_process_index])
                active_downloads[current_process_index] = 0
                current_process_index += 1
                current_processes_amount += 1
            if (
                current_processes_amount < max_process_amount
                and current_process_index < total_nr_processes
            ):
                # keep starting processes
                continue

            if finished_nr_processes >= total_nr_processes:
                self._clear_progress()
                _finished_message(total_nr_processes, failed_files)
                break

            # purge dead processes
            for index, process in enumerate(started):
                if not process.is_alive():
                    # if its None we assume a normal process closure
                    if process.exitcode != 0:
                        active_downloads.pop(processes.index(process), None)
                        process.close()
                        started.remove(process)
                        finished_nr_processes += 1
                        failed_files.append(download_lst[index])
                        current_processes_amount -= 1

            # communicate with active processes
            try:
                status: tuple[int, int, bool] = self.queue.get(timeout=30)
            except queue.Empty:
                print_warning(
                    "No reply for a long time from any of the download processes. Retrying..."
                )
                continue
            index, nr_bytes, is_done = status
            downloaded_bytes += nr_bytes
            if index in active_downloads:
                active_downloads[index] += nr_bytes

            if is_done:
                active_downloads.pop(index, None)
                current_processes_amount -= 1
                finished_nr_processes += 1

            if (time.time() - start) == 0:
                rate = 0
            else:
                rate = downloaded_bytes // (time.time() - start)
            self._print_progress(
                downloaded_bytes, total_sum, rate, active_downloads, download_lst
            )

            if finished_nr_processes >= total_nr_processes:
                self._clear_progress()
                _finished_message(total_nr_processes, failed_files)
                break

    def _print_progress(
        self,
        downloaded_bytes: int,
        total_sum: int,
        rate: float,
        active_downloads: dict[int, int],
        download_lst: list[DownloadFile],
    ) -> None:
        estimated_time_of_arrival = "Never"  # It was this or "After the heat death of the universe" by mmterpstra.
        if rate > 0:
            estimated_time_of_arrival = human_readable_eta(
                (total_sum - downloaded_bytes) / rate
            )
        if total_sum == 0:
            total_sum = 1
        lines = [
            f"{round(downloaded_bytes / total_sum * 100)}% Downloading {size_of_metric_fmt(downloaded_bytes)} "
            f"of {size_of_metric_fmt(total_sum)} {size_of_metric_fmt(rate)}/sec ETA: {estimated_time_of_arrival}"
        ]
        for index, file_bytes in active_downloads.items():
            download_def = download_lst[index]
            percentage = (
                round(file_bytes / download_def.byte_size * 100)
                if download_def.byte_size
                else 100
            )
            lines.append(
                f"  {index + 1}. {percentage:>3}% {size_of_metric_fmt(file_bytes)} of {size_of_metric_fmt(download_def.byte_size)} "
                f"{download_def.destination.name}"
            )
        self._clear_progress()
        sys.stdout.write("\n".join(lines) + "\n")
        sys.stdout.flush()
        self.printed_lines = len(lines)

    def _clear_progress(self) -> None:
        # VT100 escape codes: move cursor up to the first progress line and clear everything below it
        if self.printed_lines > 0:
            sys.stdout.write(f"\033[{self.printed_lines}F\033[J")
            sys.stdout.flush()
        self.printed_lines = 0

    def _download_single_process(self, index: int, download_def: DownloadFile) -> None:
        with self._session.get(
            download_def.url, stream=True, params=download_def.parameters
        ) as r:
            r.raise_for_status()
            with open(download_def.destination, "wb") as f:
                for chunk in r.iter_content(chunk_size=DOWNLOAD_CHUNK_SIZE):
                    if chunk:  # filter out keep-alive new chunks
                        f.write(chunk)
                        self.queue.put([index, len(chunk), False])

        self.queue.put([index, 0, True])


def _finished_message(total_process, failed_files):
    print_info(
        f"{total_process - len(failed_files)}/{total_process} succeeded. {len(failed_files)} have failed"
    )
    if not failed_files:
        return
    print_error("The following files failed to download:")
    for download_def in failed_files:
        print_error(f"  {download_def.parameters['file']}")
