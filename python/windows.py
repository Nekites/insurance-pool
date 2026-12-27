import ctypes
import sys
from ctypes import wintypes

IS_WINDOWS = sys.platform == "win32"
STYLE_INDEX = -16
STYLE_CAPTION = 0x00C00000
FRAME_CHANGED = 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020
CAPTION_MESSAGE = 0x00A1
CAPTION_AREA = 2
CAPTION_COLOR = 35
CLIENT_AREA_ANIMATION = 0x1042
WORK_AREA = 0x0030
CAPTION_HEIGHT = 4

if IS_WINDOWS:
    user32 = ctypes.WinDLL("user32")
    user32.GetParent.argtypes = [wintypes.HWND]
    user32.GetParent.restype = wintypes.HWND
    user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, *[ctypes.c_int] * 4, wintypes.UINT]
    user32.PostMessageW.argtypes = [
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
    ]


def enable_high_dpi():
    if IS_WINDOWS:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)


def get_handle(window):
    return user32.GetParent(window.winfo_id())


def remove_title_bar(window, color):
    handle = get_handle(window)
    style = user32.GetWindowLongPtrW(handle, STYLE_INDEX)
    user32.SetWindowLongPtrW(handle, STYLE_INDEX, style & ~STYLE_CAPTION)
    red, green, blue = (int(color[i : i + 2], 16) for i in (1, 3, 5))
    value = ctypes.c_int(blue << 16 | green << 8 | red)
    ctypes.windll.dwmapi.DwmSetWindowAttribute(
        wintypes.HWND(handle), CAPTION_COLOR, ctypes.byref(value), ctypes.sizeof(value)
    )
    user32.SetWindowPos(handle, None, 0, 0, 0, 0, FRAME_CHANGED)


def keep_taskbar_visible(window):
    area = wintypes.RECT()
    user32.SystemParametersInfoW(WORK_AREA, 0, ctypes.byref(area), 0)
    caption = user32.GetSystemMetrics(CAPTION_HEIGHT)
    window.maxsize(area.right - area.left, area.bottom - area.top - caption)


def start_moving(window):
    user32.ReleaseCapture()
    user32.PostMessageW(get_handle(window), CAPTION_MESSAGE, CAPTION_AREA, 0)


def animations_enabled():
    if not IS_WINDOWS:
        return True
    enabled = ctypes.c_int(1)
    user32.SystemParametersInfoW(CLIENT_AREA_ANIMATION, 0, ctypes.byref(enabled), 0)
    return bool(enabled.value)


def enable_shortcuts_in_any_layout(window):
    if not IS_WINDOWS:
        return
    events = {65: "<<SelectAll>>", 67: "<<Copy>>", 86: "<<Paste>>", 88: "<<Cut>>"}

    def on_key(event):
        if event.keysym.lower() not in ("a", "c", "v", "x") and event.keycode in events:
            event.widget.event_generate(events[event.keycode])

    window.bind_all("<Control-KeyPress>", on_key)
