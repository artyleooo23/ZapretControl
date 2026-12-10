"""Точка входа ZapretControl (используется PyInstaller и ярлыками)."""

import sys

from zapretcontrol.cli import main

if __name__ == "__main__":
    sys.exit(main())
