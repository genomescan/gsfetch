import os

from gsfetch import __version__ as GSFETCH_VERSION

CLIENT_VERSION = f"CLI_{GSFETCH_VERSION}"

HOST_URL = os.getenv("HOST_URL", "https://my.portal.genomescan.nl/")
ALL_PROJECTS_API = "public_api/projects"
LIST_FILES_URL = "public_api/downloads/list/"
DOWNLOAD_URL = "public_api/downloads/"
TOKEN_ENDPOINT = "o/token/"
API_CREDENTIALS_PAGE = "users/api-credentials"
CA_BUNDLE = True

DOWNLOAD_CHUNK_SIZE = 10


LIST_EXAMPLE_MESSAGE = """
example usage:
  gsfetch list                                                   Show all projects currently available to you
  gsfetch list 100000                                            Show all project recursively
  gsfetch list 100000 -n                                         Show only file in the project root directory
  gsfetch list 100000 directory                                  Show all files inside directory recursively
  gsfetch list 100000 directory -n                               Show only the files in the directory, non recursively
  gsfetch list 100000 -md5                                       Show a list of md5 sum file pairs to allow for checking of correct file transfers
"""
DOWNLOAD_EXAMPLE_MESSAGE = """
example usage:
  gsfetch download 100000                                        Download all files of the project recursively
  gsfetch download 100000 -n                                     Downloads only file in the project root directory
  gsfetch download 100000 directory                              Downloads all files inside directory recursively
  gsfetch download 100000 directory -n                           Downloads only the files in the directory, non recursively
  gsfetch download 100000 -o output                              Downloads all files of the project to the folder named output
  gsfetch download 100000 file file                              Downloads all the files separated by spaces
  gsfetch download 100000 directory file                         Downloads directory recursively and specific file
"""
CONFIGURE_EXAMPLE_MESSAGE = """
example usage:
  gsfetch configure                                              Ask for your client ID and secret, verify and store them
  gsfetch configure --show                                       Show where the credentials for the host are stored
  gsfetch configure --clear                                      Remove the stored credentials for the host
  gsfetch --config ~/gsfetch.ini configure                       Use a custom config file location

environment variables:
  GSFETCH_CONFIG                                                 Path of the config file
  GSFETCH_CLIENT_ID / GSFETCH_CLIENT_SECRET                      Credentials that override the config file (CI, HPC jobs)
"""
