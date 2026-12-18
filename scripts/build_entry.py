"""Entry point for the PyInstaller build (``livetrans.spec``).

PyInstaller treats its script argument like ``python script.py``: a script
inside the package could not use relative imports.  Importing the package
properly here keeps ``python -m livetrans`` as the single entry point.
"""

import multiprocessing

from livetrans.__main__ import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
