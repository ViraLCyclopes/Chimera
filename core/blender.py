"""Running a script in a Blender of our own, in the background. Windows the user has open are not touched."""
import subprocess

from core import places


class BlenderError(Exception):
    pass


def run(script, *args, timeout=300):
    done = subprocess.run([str(places.blender()), "-b", "--factory-startup", "--python-exit-code", "1", "--python", script, "--", *args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    log = done.stdout + done.stderr
    if done.returncode:
        raise BlenderError("Blender failed:\n" + "\n".join(log.splitlines()[-40:]))
    return log
