"""Makes the zip that people download.

python tools/release.py [--words <file>]
    Builds release/Chimera/ and release/Chimera-<version>.zip, with everything a player needs besides the game and Blender.
    --words: a text file with one expression a line that must not turn up anywhere in it, apart from CREDITS.md.

python tools/release.py --try
    Unpacks that zip somewhere else and lets it import and export there, without the Python, .NET, settings or cobra-tools of this PC.
"""
import argparse
import getpass
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import ImageChops

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core import gamefiles, places          # noqa: E402
from core.archive import family             # noqa: E402
import window_picture                       # noqa: E402

OUT, KEPT = ROOT / "release", ROOT / "work"
VERSION = ET.parse(ROOT / "Directory.Build.props").findtext(".//Version")
PYTHON = "https://www.nuget.org/api/v2/package/python/3.11.9", "9283876d58c017e0e846f95b490da3bca0fc0a6ee1134b2870677cfb7eec3c67"
PACKAGES = "numpy==1.26.4", "scipy==1.17.1", "pillow==12.0.0", "imageio==2.26.1"
NO_PYTHON = "Lib/site-packages/", "Lib/ensurepip/", "Lib/idlelib/", "Lib/lib2to3/", "Lib/pydoc_data/", "Lib/test/", "Lib/tkinter/", "Lib/turtledemo/", "Lib/venv/"

# From cobra-tools: what reads and writes models and textures, and what its generated code is made from. The helpers for Lua and sound are not needed.
COBRA = ("__init__.py", "__version__.py", "LICENSE", "README.md", "ovl_tool_cmd.py", "codegen", "source", "generated", "modules", "plugin", "utils", "icons",
         "bin/jwe3_acl_decode.exe", "constants/__init__.py", "constants/converter.py", "constants/Jurassic World Evolution 3")
NO_COBRA = re.compile(r"__pycache__|\.log$|\.pyc$|_updater/|/utils/(luadec|luacheck|revorb|ww2ogg)/")

FEATHERED = "content0/dinosaurs/land/atrociraptor/male/atrociraptor_male"        # not in the hybrid that --try uses

GAME_FILES = re.compile(r"\.(ovl|ovs(\..*)?|aux|glb|ms2|manis|tex|dds|fgm|dinosaurmaterial\w+)$|^(config|settings)\.json$|\.log$|\.pdb$|\.pyc$", re.I)


def program(source, folder):
    """Chimera.exe, with .NET inside."""
    subprocess.run(["dotnet", "publish", str(source / "src/Chimera.App"), "-c", "Release", "-r", "win-x64", "--self-contained", "-v", "q", "-nologo",
                    "-p:PublishSingleFile=true", "-p:IncludeNativeLibrariesForSelfExtract=true", "-p:DebugType=none", "-p:SatelliteResourceLanguages=en",
                    "-o", str(folder)], check=True)


def python(folder):
    package = KEPT / "python.nupkg"
    if not package.is_file():
        KEPT.mkdir(exist_ok=True)
        package.write_bytes(urllib.request.urlopen(PYTHON[0]).read())
    if hashlib.sha256(package.read_bytes()).hexdigest() != PYTHON[1]:
        raise SystemExit(f"{package} is not the Python that was expected.")
    with zipfile.ZipFile(package) as z:
        for one in z.infolist():
            name = one.filename.removeprefix("tools/")
            if one.filename.startswith("tools/") and name.startswith(("Lib/", "DLLs/")) or re.fullmatch(r"(python\w*\.(exe|dll)|vcruntime\w*\.dll|LICENSE\.txt)", name):
                if not name.startswith(NO_PYTHON) and not re.search(r"tcl|_tkinter|tk86|_test", name):
                    to = folder / name
                    to.parent.mkdir(parents=True, exist_ok=True)
                    to.write_bytes(z.read(one))
    site = folder / "Lib" / "site-packages"
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check", "--no-deps", "--only-binary=:all:", "--no-compile",
                    "--python-version", "3.11", "--platform", "win_amd64", "--target", str(site), *PACKAGES], check=True)
    for unneeded in [d for name in ("tests", "__pycache__") for d in site.rglob(name) if d.is_dir()]:
        shutil.rmtree(unneeded, ignore_errors=True)         # one may have been inside another
    shutil.rmtree(site / "bin", ignore_errors=True)


def cobra_tools(folder):
    original = places.cobra()
    menus = [f.relative_to(original).as_posix() for f in original.glob("constants/*/shaders.py")]        # its add-on lists the shaders of every game
    for wanted in {*COBRA, *menus}:
        for file in [original / wanted] if (original / wanted).is_file() else (original / wanted).rglob("*"):
            name = file.relative_to(original).as_posix()
            if file.is_file() and not NO_COBRA.search("/" + name):
                (folder / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(file, folder / name)


def own_files(folder):
    """Chimera's own files: everything in the repository that isn't ignored."""
    listed = subprocess.run(["git", "-c", "core.quotepath=off", "ls-files", "-co", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True)
    for name in listed.stdout.splitlines():
        if (ROOT / name).is_file():
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, folder / name)


def problems(folder, words):
    """What must not be in there: files of the game, traces of this PC, and the given words."""
    found = [f"{f.relative_to(folder)}: does not belong in it" for f in folder.rglob("*") if f.is_file() and GAME_FILES.search(f.name)]
    kit = str(ROOT.parents[1])
    traces = [re.escape(x) for p in (kit, str(Path.home())) for x in (p, p.replace("\\", "/"), p.replace("\\", "\\\\"))] + [rf"users[\\/]+{re.escape(getpass.getuser())}\b"]
    expressions = [(re.compile(t.encode(), re.I), re.compile(t.encode("utf-16-le"), re.I) if re.fullmatch(r"[\w ]+", t) else None, t) for t in traces + words]
    for file in folder.rglob("*"):
        if not file.is_file():
            continue
        data = file.read_bytes()
        for plain, wide, text in expressions:
            if text in words and file.name == "CREDITS.md":
                continue
            if plain.search(data) or wide and wide.search(data):
                found.append(f"{file.relative_to(folder)}: has {text!r} in it")
    return found


def make(words):
    folder = OUT / "Chimera"
    if folder.exists():
        shutil.rmtree(folder)
    source = folder / "source"
    own_files(source)
    for name in ("README.md", "LICENSE", "CREDITS.md", "chimera.py", "import_dinosaurs.py", "read_animations.py", "core", "blender"):
        (shutil.copytree if (source / name).is_dir() else shutil.copyfile)(source / name, folder / name)
    with tempfile.TemporaryDirectory(prefix="chimera_release_") as work, ThreadPoolExecutor(3) as pool:
        own_files(Path(work) / "source")                 # built from the very files that are passed on, but not beside them
        for done in [pool.submit(program, Path(work) / "source", Path(work) / "out"), pool.submit(python, folder / "python"), pool.submit(cobra_tools, folder / "cobra-tools")]:
            done.result()
        shutil.copyfile(Path(work) / "out" / "Chimera.exe", folder / "Chimera.exe")
        extra = [f.name for f in (Path(work) / "out").iterdir() if f.name != "Chimera.exe"]
    wrong = problems(folder, words) + [f"{name}: was published beside Chimera.exe" for name in extra]
    if wrong:
        raise SystemExit("Not zipped:\n" + "\n".join(wrong[:40]))
    file = OUT / f"Chimera-{VERSION}.zip"
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for f in sorted(folder.rglob("*")):
            if f.is_file():
                z.write(f, Path("Chimera") / f.relative_to(folder))
    print(f"{file}: {file.stat().st_size / 1e6:.0f} MB, unpacked {sum(f.stat().st_size for f in folder.rglob('*') if f.is_file()) / 1e6:.0f} MB")


def in_3d(program, hybrid, env):
    """What the middle of the window shows with a hybrid opened: after how many seconds there is something, how many colours it has, and how much of it
    changes within a second. An empty view has a handful of colours, a dinosaur thousands, and one that is animated moves."""
    pictures = [p.crop((340, 160, 1040, 760)) for p in window_picture.series([program, hybrid], [1] * 30, env=env)]
    colours = [len(p.getcolors(1 << 24)) for p in pictures]
    first = next((i for i, c in enumerate(colours) if c >= 1000), None)
    changed = ImageChops.difference(*pictures[-2:]).convert("L").point(lambda v: 255 * (v > 8)).histogram()[255]
    return first, colours[-1], changed / (pictures[0].width * pictures[0].height)


def try_out():
    """What someone does with it, on a PC with only the game and Blender."""
    with tempfile.TemporaryDirectory(prefix="Chimera né ", ignore_cleanup_errors=True) as place:
        place = Path(place)
        with zipfile.ZipFile(OUT / f"Chimera-{VERSION}.zip") as z:
            z.extractall(place)
        home, data, windows = place / "Chimera", place / "data", os.environ["SystemRoot"]
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("PYTHON", "DOTNET", "CHIMERA"))}
        env |= {"PATH": rf"{windows}\System32;{windows}", "CHIMERA_DATA": str(data), "CHIMERA_GAME": str(places.setting("game")), "CHIMERA_BLENDER": str(places.blender())}
        library = data / "models"
        library.mkdir(parents=True)

        def run(*args):
            theirs, ours = os.pipe()            # an import stops when its input closes, so that stays open
            done = subprocess.run([str(home / "python" / "python.exe"), "-I", "-X", "utf8", *map(str, args)], env=env, cwd=place, stdin=theirs,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
            os.close(theirs), os.close(ours)
            if done.returncode:
                raise SystemExit(done.stdout + done.stderr)
            return done.stdout

        hybrid = ROOT / "tests" / "fixtures" / "new_hybrid.hybrid.json"
        look = json.loads(hybrid.read_text(encoding="utf-8"))["looks"]
        wanted = [look["body"]["modelId"]] + [p["modelId"] for p in look["parts"].values() if "modelId" in p]
        wanted.append(FEATHERED)
        entries = [json.loads((places.imported(m) / "entry.json").read_text(encoding="utf-8")) for m in wanted]
        kept = places.setting("originals")
        jobs = []
        for entry in entries:                   # as Importer.cs writes them
            other = gamefiles.other_sex(entry["modelId"])
            other = other and (places.game_data() / other).with_suffix(".ovl")
            jobs.append({"entry": entry, "files": [str(f) for f in family(gamefiles._original(entry["modelId"]))], "otherSex": [str(f) for f in family(other)] if other and other.is_file() else None})
        (library / "job.json").write_text(json.dumps({"library": str(library), "dinosaurs": jobs}), encoding="utf-8")
        said = [json.loads(line) for line in run(home / "import_dinosaurs.py", library / "job.json").splitlines()]
        print("imported:", ", ".join(s["name"] for s in said if not s["problem"]), "| problems:", [s for s in said if s["problem"]])
        if not list((library / FEATHERED.replace("/", "__")).glob("*.cards.png")):
            raise SystemExit("The feathers were not imported.")
        if kept:
            env["CHIMERA_ORIGINALS"] = kept

        def export(kind):
            made = [run(home / "chimera.py", kind, hybrid, "--out", place / "out").strip().splitlines()[-1].removeprefix("Written to ")]
            made.append(run(home / "chimera.py", "combine", made[0]).strip().splitlines()[-1].removeprefix("Written to "))
            return [f"{Path(m).name}: " + ", ".join(sorted(f.name for f in Path(m).iterdir())) for m in made]

        after, colours, moving = in_3d(home / "Chimera.exe", hybrid, env)
        print(f"the window's 3D view: filled after {after} s, {colours} colours, {moving:.1%} of it moves")
        if after is None or colours < 1000 or moving < 0.001:
            raise SystemExit("The window doesn't show the hybrid, or it doesn't move.")
        with ThreadPoolExecutor(2) as pool:
            for lines in pool.map(export, ("preview", "rig")):
                print(*lines, sep="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--words", type=Path)
    parser.add_argument("--try", dest="try_it", action="store_true")
    chosen = parser.parse_args()
    if chosen.try_it:
        try_out()
    else:
        make([w for w in chosen.words.read_text(encoding="utf-8").splitlines() if w] if chosen.words else [])
