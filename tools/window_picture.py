"""A picture of a program's window, for checking what it really shows."""
import ctypes
import subprocess
import time
from ctypes import wintypes

from PIL import Image

user, gdi = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("gdi32")
for f, result, *arguments in ((user.GetDC, wintypes.HDC, wintypes.HWND), (user.PrintWindow, wintypes.BOOL, wintypes.HWND, wintypes.HDC, wintypes.UINT),
                              (gdi.CreateCompatibleDC, wintypes.HDC, wintypes.HDC), (gdi.CreateCompatibleBitmap, wintypes.HBITMAP, wintypes.HDC, ctypes.c_int, ctypes.c_int),
                              (gdi.SelectObject, wintypes.HGDIOBJ, wintypes.HDC, wintypes.HGDIOBJ), (gdi.DeleteObject, wintypes.BOOL, wintypes.HGDIOBJ),
                              (gdi.DeleteDC, wintypes.BOOL, wintypes.HDC), (user.ReleaseDC, ctypes.c_int, wintypes.HWND, wintypes.HDC),
                              (gdi.GetDIBits, ctypes.c_int, wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT),
                              (user.SetWindowPos, wintypes.BOOL, wintypes.HWND, wintypes.HWND, *[ctypes.c_int] * 4, wintypes.UINT)):
    f.restype, f.argtypes = result, arguments
LISTING = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
OUT_OF_SIGHT, KEEP_ORDER_AND_FOCUS, WITH_3D = -6000, 0x14, 2


def of(command, size=(1360, 860), settle=8, env=None):
    """Start it where nobody sees it, wait until it has settled, take the picture and close it."""
    return series(command, (settle, 0.3), size, env)[-1]        # the first one is sometimes black where the 3D view is


def series(command, seconds, size=(1360, 860), env=None):
    """The same with several pictures, one after each of these pauses."""
    program = subprocess.Popen([str(c) for c in command], env=env)
    try:
        end = time.time() + 30
        while not (window := _window(program.pid)):
            if program.poll() is not None or time.time() > end:
                raise RuntimeError("It showed no window.")
            time.sleep(0.1)
        user.SetWindowPos(window, None, OUT_OF_SIGHT, 100, *size, KEEP_ORDER_AND_FOCUS)
        pictures = []
        for pause in seconds:
            time.sleep(pause)
            pictures.append(_picture(window, size))
        return pictures
    finally:
        program.kill()
        program.wait()


def _window(process):
    found = []

    def look(window, _):
        owner = wintypes.DWORD()
        user.GetWindowThreadProcessId(window, ctypes.byref(owner))
        if owner.value == process and user.IsWindowVisible(window) and user.GetWindowTextLengthW(window):
            found.append(window)
        return True
    user.EnumWindows(LISTING(look), 0)
    return found[0] if found else None


def _picture(window, size):
    width, height = size
    screen = user.GetDC(None)
    memory, bitmap = gdi.CreateCompatibleDC(screen), gdi.CreateCompatibleBitmap(screen, width, height)
    before = gdi.SelectObject(memory, bitmap)
    user.PrintWindow(window, memory, WITH_3D)
    gdi.SelectObject(memory, before)
    header = (ctypes.c_uint32 * 11)(40, width, 2 ** 32 - height, 1 | 32 << 16)          # rows from the top, 32 bits a pixel
    pixels = ctypes.create_string_buffer(width * height * 4)
    gdi.GetDIBits(memory, bitmap, 0, height, pixels, header, 0)
    gdi.DeleteObject(bitmap), gdi.DeleteDC(memory), user.ReleaseDC(None, screen)
    return Image.frombuffer("RGB", size, pixels.raw, "raw", "BGRX", 0, 1)
