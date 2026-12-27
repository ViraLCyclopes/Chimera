"""Taking files out of the game's archives, by way of a copy. Needs cobra-tools started (core/cobra.py)."""
import shutil
from pathlib import Path

from core.cobra import GAME


def family(archive):
    """An archive and the files that belong to it."""
    archive = Path(archive)
    return [archive] + [f for f in archive.parent.iterdir() if f.suffix.lower() == ".aux" or f.name.lower().startswith(archive.stem.lower() + ".ovs.")]


def unpack(files, work, wanted):
    """files: an archive with those that belong to it. wanted: says for a name inside whether to take it out. Returns the folder they are in."""
    from generated.formats.ovl import OvlFile
    source, out = Path(work) / "source", Path(work) / "out"
    source.mkdir(parents=True)
    out.mkdir()
    for f in files:
        shutil.copyfile(f, source / Path(f).name)
    archive = OvlFile()
    try:
        archive.load(str(source / next(Path(f).name for f in files if str(f).lower().endswith(".ovl"))), {"game": GAME})
        names = [n for n in archive.loaders if wanted(n)]
        if names:                               # none would mean everything
            archive.extract(str(out), only_names=names)
    finally:
        for loader in getattr(archive, "loaders", {}).values():
            loader.close_aux_handles()          # else the copies can't be deleted
    return out
