"""Brings dinosaurs from the game into the library. Chimera's window starts this; Importer.cs writes the job.

python import_dinosaurs.py <job.json>
    Says one line of JSON for every dinosaur: its name, and the problem if there was one. Stops when its input closes.
"""
import json
import os
import shutil
import sys
import tempfile
import threading
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from core import cobra        # noqa: E402


def import_one(one, library, unfinished):
    """In a process with cobra-tools started. The dinosaur only appears in the library once it is complete."""
    from core.convert import convert
    # What can't be deleted now is deleted at the end of the import. It must not hide the real problem.
    with tempfile.TemporaryDirectory(prefix="work_", dir=unfinished, ignore_cleanup_errors=True) as work:
        made = Path(work) / "made"
        made.mkdir()
        entry = one["entry"]
        entry["textures"] = convert(one["files"], one.get("otherSex"), made, work)
        (made / "entry.json").write_text(json.dumps(entry, indent=2), encoding="utf-8")
        place = Path(library) / entry["modelId"].replace("/", "__")
        if place.exists():
            place.rename(Path(work) / "before")
        made.rename(place)


class Worker:
    """A process that imports one dinosaur after another. If one crashes it, that costs only that one."""

    def __init__(self):
        self.start = lambda: ProcessPoolExecutor(1, initializer=cobra.start)
        self.process = self.start()

    def run(self, *what):
        try:
            self.process.submit(import_one, *what).result()
        except BrokenProcessPool:
            self.process = self.start()
            return "cobra-tools crashed on this one."
        except Exception as e:
            return f"{type(e).__name__}: {e}"


def main(job_file):
    job = json.loads(Path(job_file).read_text(encoding="utf-8-sig"))
    library, dinosaurs = job["library"], job["dinosaurs"]
    unfinished = str(Path(job_file).parent)
    cobra.check()
    mine = threading.local()

    def one(dinosaur):
        if not hasattr(mine, "worker"):
            mine.worker = Worker()
        return {"modelId": dinosaur["entry"]["modelId"], "name": dinosaur["entry"]["displayName"], "problem": mine.worker.run(dinosaur, library, unfinished)}

    # Reading is mostly work for the processor, but every process takes about half a gigabyte.
    with ThreadPoolExecutor(min(max(os.cpu_count() // 2, 1), 6, len(dinosaurs))) as pool:
        for done in as_completed([pool.submit(one, d) for d in dinosaurs]):
            print(json.dumps(done.result()), flush=True)


def stop_with_window():
    """When the window is gone, however that came, nobody waits for the rest."""
    # Only we may listen to it: on Windows a process that is started while its own input is being read would wait for that forever.
    window = os.dup(0)
    nothing = os.open(os.devnull, os.O_RDONLY)
    os.dup2(nothing, 0)

    def wait():
        while os.read(window, 1024):
            pass
        os._exit(1)
    threading.Thread(target=wait, daemon=True).start()


if __name__ == "__main__":
    stop_with_window()
    main(sys.argv[1])
