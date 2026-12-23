"""PyInstaller entry point for the bundled Dotrys engine."""

import multiprocessing

from dotrys.__main__ import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
