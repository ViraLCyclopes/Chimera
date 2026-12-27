"""A joined hybrid as plain data: running Chimera.Join and reading what it writes."""
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np      # nothing else from outside: Blender's own Python reads this file too

ROOT = Path(__file__).resolve().parent.parent
PROGRAM = ROOT / "src" / "Chimera.Join" / "bin" / "Release" / "net10.0-windows" / "Chimera.Join.exe"
FINISHED = ROOT / "Chimera.exe"         # the released program is this one, and has no source beside it

ARRAYS = ("positions", "normals", "uvs", "triangles", "joints", "weights", "seam")


class JoinError(Exception):
    pass


@dataclass
class Skeleton:
    names: list
    parents: np.ndarray      # (n,), -1 for a root
    rest: np.ndarray         # (n,10) rotation xyzw, position, scale; local, game space (Y up)
    from_donor: np.ndarray   # (n,) bool

    def world(self):
        """(n,4,4) rest matrices in game space."""
        out = np.tile(np.eye(4), (len(self.names), 1, 1))
        x, y, z, w = (self.rest[:, :4] / np.linalg.norm(self.rest[:, :4], axis=1, keepdims=True)).T
        out[:, :3, :3] = np.stack([
            1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w),
            2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w),
            2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)], axis=1).reshape(-1, 3, 3) * self.rest[:, None, 7:10]
        out[:, :3, 3] = self.rest[:, 4:7]
        for i, parent in enumerate(self.parents):      # parents always come first
            if parent >= 0:
                out[i] = out[parent] @ out[i]
        return out

    def heads(self):
        """(n,3) joint positions in mesh space, which is Blender's (Z up)."""
        x, y, z = self.world()[:, :3, 3].T
        return np.stack([-x, -z, y], axis=1)


@dataclass
class Piece:
    material: str
    is_skin: bool
    source: int              # index into Bundle.sources
    positions: np.ndarray    # (v,3) mesh space
    normals: np.ndarray      # (v,3)
    uvs: np.ndarray          # (v,2) as in the game, V downwards
    triangles: np.ndarray    # (t,3)
    joints: np.ndarray       # (v,4)
    weights: np.ndarray      # (v,4)
    seam: np.ndarray         # (v,) how close to a join, 0 to 1
    cards: np.ndarray = None     # (v,2) of feathers: where they are on the cards that cut them out, V downwards


@dataclass
class Coat:
    """How a piece that is not skin looks."""
    source: int
    material: str
    colour: Path             # its own
    painted: Path            # the hybrid's
    cards: Path = None       # pictures of single feathers, with their shape as the opacity


@dataclass
class Bundle:
    folder: Path
    name: str
    sex: str
    sources: list            # model ids, [0] is the base
    labels: list             # the same, as names for people
    parts: dict              # part -> {"from": model id or None, "size", "length", "thickness"}
    pieces: list
    skeleton: Skeleton       # as the preview shows it
    base_pieces: list
    base_skeleton: Skeleton
    own: list                # per source, the pieces of its whole model as the game has it
    problems: dict           # part -> why it could not be exchanged
    plain: tuple             # colour of pieces that are not skin
    pattern: bool            # False if it was switched off
    coats: list              # of the pieces that are not skin, as far as their pictures were imported


def load(folder):
    folder = Path(folder)
    info = json.loads((folder / "bundle.json").read_text(encoding="utf-8"))
    data = (folder / "data.bin").read_bytes()

    def array(stored):
        at, kind, rows, columns = stored
        out = np.frombuffer(data, "<" + kind, rows * columns, at)
        out = out.astype({"f": np.float64, "i": np.int64, "u": np.int64}[kind[0]])
        return out if columns == 1 else out.reshape(rows, columns)

    def pieces(stored):
        return [Piece(p["material"], p["is_skin"], p["source"], *(array(p[k]) for k in ARRAYS), array(p["cards"]) if p["cards"] else None) for p in stored]

    def skeleton(s):
        return Skeleton(s["names"], array(s["parents"]), array(s["rest"]), array(s["from_donor"]).astype(bool))

    return Bundle(folder, info["name"], info["sex"], info["sources"], info["labels"], info["parts"],
                  pieces(info["pieces"]), skeleton(info["skeleton"]),
                  pieces(info["base_pieces"]), skeleton(info["base_skeleton"]),
                  [pieces(p) for p in info["own"]], info["problems"], tuple(info["plain"]), info["pattern"],
                  [Coat(c["source"], c["material"], *(folder / c[k] if c[k] else None for k in ("colour", "painted", "cards"))) for c in info["coats"]])


def save_pieces(path, pieces):
    np.savez(path, about=json.dumps([[p.material, p.is_skin, p.source] for p in pieces]),
             **{f"{i}_{k}": getattr(p, k) for i, p in enumerate(pieces) for k in (*ARRAYS, "cards") if getattr(p, k) is not None})


def load_pieces(path):
    with np.load(path) as stored:
        return [Piece(*about, *(stored[f"{i}_{k}"] for k in ARRAYS), stored[f"{i}_cards"] if f"{i}_cards" in stored else None)
                for i, about in enumerate(json.loads(str(stored["about"])))]


def join(hybrid, out, sex="female", sliders="all"):
    """Join a .hybrid.json. sliders: "all", or "thickness" to ignore size and length."""
    if FINISHED.is_file():
        program = [str(FINISHED), "join"]
    else:
        _build_program()
        program = [str(PROGRAM)]
    done = subprocess.run([*program, str(hybrid), str(out), sex, sliders], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode:
        raise JoinError(done.stderr.strip() or done.stdout.strip())
    return load(out)


def _build_program():
    """Build src/Chimera.Join if its source is newer."""
    source = ROOT / "src"
    changed = [f.stat().st_mtime for project in ("Chimera.Core", "Chimera.Join") for f in (source / project).rglob("*.cs*") if "obj" not in f.parts]
    if PROGRAM.exists() and PROGRAM.stat().st_mtime > max(changed):
        return
    done = subprocess.run(["dotnet", "build", str(source / "Chimera.Join"), "-c", "Release", "-v", "q", "-nologo"],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode:
        raise JoinError("Chimera.Join could not be built:\n" + done.stdout[-3000:])
    PROGRAM.touch()
