"""Общий стиль приложений Largo: нейтральные серые, шрифт Onest, свой цвет (здесь фиолетовый).

Тема берётся из Windows при запуске.
"""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path

ASSETS = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "assets"


def _windows_is_light() -> bool:
    try:
        import winreg

        path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            return bool(winreg.QueryValueEx(key, "AppsUseLightTheme")[0])
    except (ImportError, OSError):
        return False


LIGHT = _windows_is_light()


def _pick(light: str, dark: str) -> str:
    return light if LIGHT else dark


BG = _pick("#ebebeb", "#171717")
CARD = _pick("#f8f8f8", "#0f0f0f")
CARD_HOVER = _pick("#ffffff", "#1d1d1d")
BUTTON = _pick("#dcdcdc", "#2a2a2a")
BUTTON_HOVER = _pick("#d0d0d0", "#363636")
FIELD = _pick("#ffffff", "#262626")
LINE = _pick("#d6d6d6", "#2b2b2b")
TEXT = _pick("#161616", "#fafafa")
TEXT_SECONDARY = _pick("#2c2c2c", "#e6e6e6")
TEXT_DIM = _pick("#444444", "#cacaca")
TEXT_MUTED = _pick("#666666", "#a1a1a1")
SELECTION = _pick("#d5c8ff", "#4b3a86")
SWITCH_OFF = _pick("#b9b9b9", "#4a4a4a")
LAMP_OFF = _pick("#a9a9a9", "#5a5a5a")
LAMP_ONLINE = _pick("#17713f", "#3fc97a")
DANGER = _pick("#b3261e", "#f08a83")

# Фиолетовый: заливка одна для обеих тем (как плитка на сайте), текст и линии темнее на светлом
ACCENT_FILL = "#b9a3ff"
ACCENT_FILL_HOVER = "#a78dfa"
ACCENT_INK = "#1c0f3d"
ACCENT = _pick("#4d2bc4", "#b9a3ff")
ACCENT_TINT = _pick("#e2d9ff", "#2a2147")
ACCENT_TINT_HOVER = _pick("#d5c8ff", "#352a59")


def load_fonts() -> None:
    """Шрифт Onest только для этой программы, в систему не ставится."""
    try:
        for file in (ASSETS / "fonts").glob("*.ttf"):
            ctypes.windll.gdi32.AddFontResourceExW(str(file), 0x10, 0)  # 0x10 = FR_PRIVATE
    except (AttributeError, OSError):
        pass


def round_corners(hwnd: int) -> None:
    """Скруглённые углы окна в Windows 11; в Windows 10 ничего не меняется."""
    try:
        value = ctypes.c_int(2)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), 33, ctypes.byref(value), 4)
    except (AttributeError, OSError):
        pass
