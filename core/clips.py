"""A dinosaur's animations, taken out of the game as they are: still compressed. src/Chimera.Core/Animation plays what this writes.

Needs cobra-tools started (core/cobra.py). The game's files are copied first and never opened themselves.
"""
import json
import sqlite3
import struct
from itertools import count
from pathlib import Path

from core import places
from core.archive import family, unpack
from core.cobra import GAME
from core.convert import skeleton
from core.gamefiles import other_sex

DATABASE_MARK = struct.pack("<I", 0xAC11DB01)
JOINT_TRACKS = 12


class NoAnimations(Exception):
    pass


def write(model_id, out, work):
    """clips.json and clips.bin in out, an empty folder. A dinosaur without animations of its own gets those it borrows in the game."""
    numbers, seen, own = count(), set(), None
    for owner in _lenders(model_id, work):
        archive = _archive(owner)
        if archive is None or archive in seen:
            continue
        seen.add(archive)
        folder = unpack(family(archive), Path(work) / str(next(numbers)), lambda name: name.endswith((".manis", ".ms2")))
        own = own or (folder, archive.stem)
        data, about = _collect(folder)
        if about["clips"]:
            # Animations in an archive of their own have no model beside them. They were made for the body that uses them.
            of, name = (folder, archive.stem) if any(folder.glob("*.ms2")) else own
            (out / "clips.bin").write_bytes(data)
            (out / "clips.json").write_text(json.dumps({
                "owner": archive.relative_to(places.game_data()).with_suffix("").as_posix().lower(), "ownerSize": archive.stat().st_size,
                "joints": skeleton(sorted(of.glob("*.ms2")), name), **about}), encoding="utf-8")
            return
    raise NoAnimations("There are no animations for this body in the game.")


def _collect(folder):
    """The clips of every file in there. Each needs the database of its file, which holds the finer movements of all its clips."""
    from generated.formats.manis import ManisFile
    from source.formats.manis.database import find_database, locate_bulk, read_bulk_info
    from source.formats.manis.inspect import _clip_blob_map
    data, databases, layouts, clips = bytearray(), [], {}, {}

    def keep(part):
        data.extend(b"\0" * (-len(data) % 16) + part)
        return {"offset": len(data) - len(part), "size": len(part)}

    for path in sorted(folder.glob("*.manis")):
        file, raw = ManisFile(), path.read_bytes()
        file.game = GAME
        file.load(str(path))
        packed = [(name.rpartition("$")[2].lower(), info) for name, info in zip(file.names, file.mani_infos) if info.dtype.compression]
        blobs = [b for b in _clip_blob_map(raw) if b["track_type"] == JOINT_TRACKS]
        if len(packed) != len(blobs):
            raise ValueError(f"{path.name} has {len(packed)} animations, but data for {len(blobs)}")
        chosen = [(name, info, blob) for (name, info), blob in zip(packed, blobs) if "camera" not in name and "partial" not in name and name not in clips]
        if not chosen:
            continue
        number, database = len(databases), b""
        if DATABASE_MARK in raw:
            (at, size), bulk, sizes = find_database(raw), locate_bulk(raw), read_bulk_info(raw)
            if bulk is None:
                raise ValueError(f"the database of {path.name} is not complete")
            # The decoder looks for the last two at the end of a file.
            low, medium = bulk["low_offset"], bulk["medium_offset"]
            database = raw[at:at + size] + raw[low:low + sizes["low_size"]] + raw[medium:medium + sizes["medium_size"]]
        databases.append(keep(database))
        for name, info, blob in chosen:
            layout = layouts.setdefault(_layout(info.keys, blob["num_tracks"]), len(layouts))
            clips[name] = {"name": name, "seconds": float(info.duration), "layout": layout, "database": number, **keep(raw[blob["offset"]:blob["offset"] + blob["size"]])}

    # A walk on the spot is the same movement as the walk, which doesn't go anywhere here either.
    whole = [clip for name, clip in clips.items() if "onspot" not in name or name.replace("onspot", "") not in clips]
    return data, {"layouts": list(layouts), "databases": databases, "clips": sorted(whole, key=lambda c: c["name"])}


def _layout(keys, tracks):
    """The name of the joint that each track moves; empty for a track that moves none."""
    names = [""] * tracks
    for kind in ("pos", "ori", "scl"):
        for name, track in zip(getattr(keys, f"{kind}_bones_names"), getattr(keys, f"{kind}_channel_to_bone")):
            names[int(track)] = str(name)
    return tuple(names)


def _lenders(model_id, work):
    """The dinosaur itself, then whose animations the game gives it, the likeliest first."""
    yield model_id
    pack, name = model_id.split("/")[0], model_id.rpartition("/")[2]
    rows = [r for p in dict.fromkeys((pack, "content0")) for r in _rows(p, work) if _is_about(r, name)]
    yield from (r["AnimationPackageNameOverride"] for r in rows)
    yield from (r["PackageName"] for r in rows)
    yield other_sex(model_id)
    for sex in ("_female", "_male", ""):
        yield from (r["RetargetSpeciesNameOverride"] and r["RetargetSpeciesNameOverride"] + sex for r in rows)


def _is_about(row, name):
    package, prefab = (row["PackageName"] or "").lower(), (row["Prefab"] or "").lower()
    return name in (package, prefab) or prefab.startswith(name + "_")


def _rows(pack, work):
    """What the databases of the game or a mod say about the looks of its dinosaurs."""
    from generated.formats.ovl import OvlFile

    class Quick(OvlFile):
        def load_pointers(self):                # takes most of the time, and a database needs none
            pass

    archive = places.game_data() / pack / "Main.ovl"
    if not archive.is_file():
        return
    copy = Path(work) / f"main_{pack}"
    copy.mkdir()
    for f in family(archive):
        (copy / f.name).write_bytes(f.read_bytes())
    main = Quick()
    main.load(str(copy / archive.name), {"game": GAME})
    for loader in [one for one in main.loaders.values() if one.ext == ".fdb"]:
        for entry in loader.data_entries.values():
            file = copy / loader.name
            file.write_bytes(entry.buffer_datas[1])
            database = sqlite3.connect(file)
            database.row_factory = sqlite3.Row
            try:
                yield from database.execute("SELECT DISTINCT PackageName, Prefab, AnimationPackageNameOverride, RetargetSpeciesNameOverride FROM SpeciesCosmeticSets").fetchall()
            except sqlite3.DatabaseError:
                pass                            # it is about something else
            finally:
                database.close()


def _archive(name):
    """The archive of a dinosaur, by its place in the game or only its name. None if there isn't one."""
    if not name:
        return None
    if "/" in name:
        found = [(places.game_data() / name).with_suffix(".ovl")]
    else:
        found = places.game_data().glob(f"*/Dinosaurs/*/**/{name}.ovl")
    return next((f for f in found if f.is_file()), None)
