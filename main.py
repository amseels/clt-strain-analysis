"""
Desktop app entry point (also the entry point of the Windows .exe).

    python main.py

settings/, data/ and output/ are used next to this file, or next to the .exe
when frozen with PyInstaller.
"""

import multiprocessing
import os
import sys
from pathlib import Path


def app_root():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def keep_matplotlib_cache():
    """PyInstaller points matplotlib at a temporary folder, so the font cache is
    rebuilt (slowly) on every start. Use a lasting per-user folder instead."""
    base = os.environ.get("LOCALAPPDATA") or Path.home() / ".cache"
    folder = Path(base) / "CLTStrain" / "matplotlib"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        os.environ["MPLCONFIGDIR"] = str(folder)
    except OSError:
        pass                             # keep PyInstaller's temporary folder


if __name__ == "__main__":
    multiprocessing.freeze_support()     # needed for the render processes in the .exe
    if getattr(sys, "frozen", False):
        keep_matplotlib_cache()
    from clt.gui import main
    main(app_root())
