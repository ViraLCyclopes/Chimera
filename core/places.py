"""Where things are on this PC. The program writes them to settings.json, and an environment variable such as CHIMERA_GAME goes before that."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("CHIMERA_DATA") or Path(os.environ["LOCALAPPDATA"]) / "Chimera")


class PlaceError(Exception):
    pass


def setting(name):
    """One of: game, blender, cobra, library, originals. None if it isn't set."""
    found = os.environ.get("CHIMERA_" + name.upper())
    file = DATA / "settings.json"
    if not found and file.is_file():
        found = json.loads(file.read_text(encoding="utf-8")).get(name)
    return found or None


def game_data():
    """The folder with the game's archives."""
    return Path(_needed("game", "Choose the game's folder")) / "Win64" / "ovldata"


def blender():
    return Path(_needed("blender", "Choose where blender.exe is"))


def cobra():
    """The cobra-tools that comes with Chimera, unless another is set."""
    return Path(setting("cobra") or ROOT / "cobra-tools")


def library():
    """The folder of imported dinosaurs."""
    return Path(setting("library") or DATA / "models")


def imported(model_id):
    """A dinosaur's folder in the library."""
    return library() / model_id.replace("/", "__")


def _needed(name, how):
    found = setting(name)
    if not found:
        raise PlaceError(f"{how} in Chimera's settings, or set CHIMERA_{name.upper()}.")
    return found
