"""The finished program: one Chimera.exe that also joins for the exports, and a folder of its own for everything it keeps."""
import hashlib
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "tests" / "fixtures" / "new_hybrid.hybrid.json"
JOIN = ROOT / "src/Chimera.Join/bin/Release/net10.0-windows/Chimera.Join.exe"


@pytest.fixture(scope="module")
def window():
    done = subprocess.run(["dotnet", "build", str(ROOT / "src/Chimera.App"), "-c", "Release", "-v", "q", "-nologo"], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout[-2000:]
    return ROOT / "src/Chimera.App/bin/Release/net10.0-windows/Chimera.exe"


def run(*args, **settings):
    return subprocess.run([str(a) for a in args], capture_output=True, text=True, encoding="utf-8", timeout=20, env={**os.environ, **{k: str(v) for k, v in settings.items()}})


def test_the_window_program_joins_just_like_the_small_one(window, tmp_path):
    sys.path.insert(0, str(ROOT))
    from core import bundle
    bundle._build_program()
    for program, out in (([window, "join"], tmp_path / "a"), ([JOIN], tmp_path / "b")):
        done = run(*program, FIXTURE, out, "female", "all")
        assert done.returncode == 0, done.stderr
    a, b = ({f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in (tmp_path / x).rglob("*") if f.is_file()} for x in "ab")
    assert a == b and len(a) > 2


def test_it_keeps_everything_in_the_folder_it_is_told(window, tmp_path):
    done = run(window, "join", FIXTURE, tmp_path / "out", "female", "all", CHIMERA_DATA=tmp_path / "data")
    assert done.returncode == 1 and "isn't imported yet" in done.stderr          # nothing is in there
    said = run(sys.executable, "-c", "from core import places; print(places.library()); print(places.setting('cobra'))", PYTHONPATH=ROOT, CHIMERA_DATA=tmp_path / "data")
    assert said.stdout.splitlines() == [str(tmp_path / "data" / "models"), "None"], said.stderr
