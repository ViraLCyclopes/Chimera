"""Starting cobra-tools inside this process, to read the game's files."""
import logging
import os
import shutil
import sys

from core import places

GAME = "Jurassic World Evolution 3"


def check():
    """Say what is missing before any work starts."""
    if not (places.cobra() / "generated" / "formats" / "ovl").is_dir():
        raise FileNotFoundError(f"cobra-tools is not at {places.cobra()}.")
    _borrow_oodle()


def start():
    check()
    folder = places.cobra()
    os.dup2(2, 1)                               # cobra-tools and its helpers talk a lot; what we say ourselves goes another way
    sys.path.insert(0, str(folder))
    os.chdir(folder)
    from utils.logs import logging_setup        # it can't do without its own way of logging
    logging_setup("chimera", log_to_file=False)
    for one in (logging.getLogger(), *logging.getLogger().handlers):
        one.setLevel(logging.ERROR)
    import generated.formats.ms2                # noqa: F401  the first import takes a while
    import generated.formats.ovl                # noqa: F401


def _borrow_oodle():
    """cobra-tools needs the Oodle library and normally brings it. If it is gone, copy the one the player has with the game."""
    wanted = places.cobra() / "modules" / "formats" / "utils" / "oodle" / "oo2core_8_win64.dll"
    if wanted.is_file():
        return
    win64 = places.game_data().parent
    for folder in (win64.parent, win64):
        for found in sorted(folder.glob("oo2core_*_win64.dll")):
            unfinished = wanted.with_suffix(f".{os.getpid()}")
            wanted.parent.mkdir(exist_ok=True)
            shutil.copyfile(found, unfinished)
            os.replace(unfinished, wanted)      # several processes may do this at once
            return
    raise FileNotFoundError("oo2core_9_win64.dll was not found in the game's folder. Let Steam verify the game's files.")
