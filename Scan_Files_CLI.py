"""Console entry point for Scan_Files_CLI.exe (junk scan / clean / top). See scan_files/cli.py."""

import sys

from scan_files.cli import main

if __name__ == "__main__":
    sys.exit(main())
