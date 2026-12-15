from terminalcolorpy import printcolor


def print_error(text: str, end="\n") -> None:
    printcolor({"text": text, "color": "red"}, end=end)


def print_info(text: str, end="\n") -> None:
    printcolor({"text": text, "color": "cyan"}, end=end)


def print_warning(text: str, end="\n") -> None:
    printcolor({"text": text, "color": "yellow"}, end=end)


def print_file(text: str, end="\n") -> None:
    printcolor({"text": text, "color": "green"}, end=end)
