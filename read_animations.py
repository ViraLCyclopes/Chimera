"""Reads the animations of one body from the game. Chimera's window starts this the first time they are wanted; AnimationReader.cs has the other side.

python read_animations.py <model id> <folder>
    Writes clips.json and clips.bin there, or says in its last line why not.
"""
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from core import cobra        # noqa: E402


def main(model_id, folder):
    folder = Path(folder).resolve()
    folder.parent.mkdir(parents=True, exist_ok=True)
    said = sys.stderr
    cobra.start()
    from core.clips import NoAnimations, write
    # The folder only appears once it is complete.
    with tempfile.TemporaryDirectory(prefix="work_", dir=folder.parent, ignore_cleanup_errors=True) as work:
        made = Path(work) / "made"
        made.mkdir()
        try:
            write(model_id, made, work)
        except NoAnimations as why:
            print(why, file=said)
            return 1
        if folder.exists():
            shutil.rmtree(folder)
        made.rename(folder)
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
