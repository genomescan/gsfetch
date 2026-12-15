# GSFetch

GSFetch is a command-line tool designed to accelerate file downloads from the GenomeScan Customer Portal. It downloads files in parallel to significantly improve download speeds and efficiency. Works on Linux, Windows and macOS.

## NOTE: Official release date of the new portal is 2027-01-11. Before that date we cannot guarantee that this tool works properly

## Contents

- [Installation](#installation)
  - [Option 1: Executable](#option-1-executable)
  - [Option 2: pip](#option-2-pip)
  - [Option 3: From source](#option-3-from-source)
- [Quick start](#quick-start)
  - [`configure`: set up your API credentials](#configure-set-up-your-api-credentials)
  - [`list`: browse your projects and files](#list-browse-your-projects-and-files)
  - [`download`: download files](#download-download-files)
  - [General options](#general-options)
- [Getting help](#getting-help)

## Installation

There are three ways to install GSFetch:

| Option | Best for | Requirements |
| --- | --- | --- |
| 1. Executable | Quick use without Python | Windows or Linux |
| 2. pip | Most users | Python 3.10+ |
| 3. From source | Development | Python 3.10+, git |

### Option 1: Executable

Download the executable for your platform from the [latest release](https://github.com/genomescan/gsfetch/releases/latest). It is currently available for Windows and Linux only. The executable can take a few seconds to start up.

### Option 2: pip

We recommend installing GSFetch in a virtual environment.

**Linux / macOS**

```bash
python3 -m venv env
source env/bin/activate
pip install gsfetch
```

**Windows**

```bash
python -m venv env
env\Scripts\activate
pip install gsfetch
```

After installation the `gsfetch` command is available while the virtual environment is active.

### Option 3: From source

**Linux / macOS**

```bash
git clone https://github.com/genomescan/gsfetch.git
cd gsfetch
python3 -m venv env
source env/bin/activate
pip install -e .
```

**Windows**

```bash
git clone https://github.com/genomescan/gsfetch.git
cd gsfetch
python -m venv env
env\Scripts\activate
pip install -e .
```

After installation the `gsfetch` command is available while the virtual environment is active, just like with pip. You can also run it as `python -m gsfetch`.

## Quick start

The examples below use project `100000`. Replace it with your own project code.

GSFetch has three subcommands:

| Subcommand | What it does |
| --- | --- |
| `configure` | Store the API credentials GSFetch uses to log in |
| `list` | Show your projects, or the files inside a project |
| `download` | Download a whole project, a directory, or specific files |

Every subcommand has its own help page, for example `gsfetch list -h`.

### `configure`: set up your API credentials

GSFetch logs in with an **API client ID and secret**, not with your email and password. You only have to set this up once per computer.

**1. Create an API secret in the Customer Portal**

Log in to the Customer Portal and go to [API credentials](https://my.portal.genomescan.nl/users/api-credentials). Create a new secret and keep the page open: you need both the **client ID** and the **client secret**.

Treat the client secret like a password. Anyone who has it can download your data.

**2. Store the credentials in GSFetch**

```bash
gsfetch configure
```

GSFetch asks for the client ID and the client secret. The secret is not shown while you type or paste it.

```
Create an API secret at https://my.portal.genomescan.nl/users/api-credentials and enter it below.
Client ID: AbC123...
Client secret (input hidden):
Credentials verified and saved in /home/you/.config/gsfetch/config.ini.
```

GSFetch first checks the credentials with the portal and only saves them if they are accepted. If you skip this step, GSFetch starts the same setup automatically the first time you run `list` or `download`.

**Check or remove your credentials**

```bash
gsfetch configure --show     # show the config file location and the client ID, never the secret
gsfetch configure --clear    # remove the stored credentials for this portal
```

To replace your credentials, for example after revoking a secret in the portal, simply run `gsfetch configure` again.

| Option | Description |
| --- | --- |
| `--show` | Show where the credentials are stored and which client ID is used. The secret is never printed. |
| `--clear` | Remove the stored credentials for the current host. |

### `list`: browse your projects and files

Show all projects you have access to:

```bash
gsfetch list
```

Show all files in project `100000`, including everything in subdirectories:

```bash
gsfetch list 100000
```

Show only the files in the top level of the project (not recursive):

```bash
gsfetch list 100000 -n
```

Show the contents of a specific directory inside the project:

```bash
gsfetch list 100000 Raw_data          # everything in Raw_data, including subdirectories
gsfetch list 100000 Raw_data -n       # only the files directly in Raw_data
```

Print a flat list of file paths with their MD5 checksums, so you can verify your downloads afterwards:

```bash
gsfetch list 100000 -md5
```

| Option | Description |
| --- | --- |
| `PROJECT` | Project code, e.g. `100000`. Leave it out to list all your projects. |
| `PATH` | Directory inside the project to list. Defaults to the whole project. |
| `-n`, `--non-recursive` | Don't descend into subdirectories. |
| `-md5`, `--md5sums` | Print file paths with their MD5 checksums. |

### `download`: download files

Download the complete project `100000` to the current directory:

```bash
gsfetch download 100000
```

Download to a different folder (it is created if it doesn't exist):

```bash
gsfetch download 100000 -o C:\data\project100000
```

Download only the files in the top level of the project:

```bash
gsfetch download 100000 -n
```

Download a specific directory, a specific file, or a combination (separate them with spaces):

```bash
gsfetch download 100000 Raw_data
gsfetch download 100000 Raw_data/sample1_R1.fastq.gz
gsfetch download 100000 Raw_data Reports/summary.pdf
```

GSFetch shows how many files it found and then starts downloading, with a progress overview per file.

Tip: run `gsfetch list 100000` first to see the exact paths you can pass to `download`.

| Option | Description |
| --- | --- |
| `PROJECT` | Project code, e.g. `100000`. Required. |
| `TARGET` | One or more files or directories to download, separated by spaces. Leave it out to download the whole project. |
| `-o`, `--output` | Folder to save the files in. Defaults to the current directory. |
| `-n`, `--non-recursive` | Don't descend into subdirectories. |
| `-t`, `--threads` | Number of parallel downloads. Defaults to the number of CPU cores. |

### General options

These options go **before** the subcommand, or are used on their own:

| Option | Description |
| --- | --- |
| `-h`, `--help` | Show the help page. |
| `-v`, `--version` | Show the GSFetch version. |
| `-c`, `--config` | Use a different config file for your credentials. See [Where your credentials are stored](#where-your-credentials-are-stored). |
| `-H`, `--host` | Use a different portal URL (normally not needed). |

```bash
gsfetch --version
gsfetch --config ~/gsfetch.ini list
```

## Getting help

- Run `gsfetch --help`, `gsfetch configure -h`, `gsfetch list -h` or `gsfetch download -h` for all options.
