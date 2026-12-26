"""Choose which part of a picture becomes a background: drag to move, wheel or slider to zoom."""

from __future__ import annotations

import tkinter as tk
import json
from collections.abc import Callable
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageOps, ImageTk

import theme
from paths import PROFILES_DIR

MAX_ZOOM = 5.0
_BG = theme.BG
_TEXT = theme.TEXT
_MUTED = theme.TEXT_MUTED
_ACCENT = theme.ACCENT_FILL


# Originals kept by the previous version; read once to move them into the background library.


def recall(kind: str, installed: Path) -> tuple[Path, tuple[int, int, int, int] | None]:
    """Original and box of the installed picture; the installed copy itself if there is no original."""
    try:
        saved = json.loads((PROFILES_DIR / f"{kind}_source.json").read_text(encoding="utf-8"))
        original = PROFILES_DIR / saved["file"]
        if original.is_file():
            return original, tuple(saved["box"])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return installed, None


def is_kept_copy(path: Path) -> bool:
    return path.parent == PROFILES_DIR


class CropView:
    """Which rectangle of the source is visible. All numbers are source pixels."""

    def __init__(self, size: tuple[int, int], aspect: float) -> None:
        self.width, self.height = size
        self.aspect = aspect
        self.zoom = 1.0
        self.cx, self.cy = self.width / 2, self.height / 2

    def box(self) -> tuple[float, float, float, float]:
        base_w = min(self.width, self.height * self.aspect)
        w = base_w / self.zoom
        h = w / self.aspect
        self.cx = min(max(self.cx, w / 2), self.width - w / 2)
        self.cy = min(max(self.cy, h / 2), self.height - h / 2)
        left, top = max(0.0, self.cx - w / 2), max(0.0, self.cy - h / 2)
        return left, top, min(self.width, left + w), min(self.height, top + h)

    def set_box(self, box: tuple[int, int, int, int]) -> None:
        """Show an earlier choice again."""
        left, top, right, bottom = box
        self.set_zoom(min(self.width, self.height * self.aspect) / max(1, right - left))
        self.cx, self.cy = (left + right) / 2, (top + bottom) / 2
        self.box()

    def set_zoom(self, zoom: float) -> None:
        self.zoom = min(MAX_ZOOM, max(1.0, zoom))

    def drag(self, dx: float, dy: float, view_width: int) -> None:
        """The picture follows the mouse; dx, dy are screen pixels of the preview."""
        left, _top, right, _bottom = self.box()
        per_pixel = (right - left) / view_width
        self.cx -= dx * per_pixel
        self.cy -= dy * per_pixel
        self.box()


def _overlay(size: tuple[int, int], kind: str) -> Image.Image:
    """Rough outline of what the game draws on top, to see what stays readable."""
    w, h = size
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    if kind == "scoreboard":
        row = h / 12.6
        y = row * 0.6
        for team in range(2):
            for _player in range(5):
                d.rectangle((0, y, w, y + row - 3), fill=(17, 25, 32, 150))
                d.rectangle((w * 0.11, y + row * 0.18, w * 0.23, y + row * 0.76), fill=(255, 255, 255, 60))
                d.rectangle((w * 0.25, y + row * 0.30, w * 0.40, y + row * 0.44), fill=(255, 255, 255, 120))
                for x in (0.56, 0.67, 0.74, 0.81):
                    d.rectangle((w * x, y + row * 0.38, w * x + w * 0.025, y + row * 0.55), fill=(255, 255, 255, 120))
                y += row
            y += row * 0.8
    else:
        d.rectangle((0, 0, w, h * 0.085), fill=(0, 0, 0, 150))
        for i in range(5):
            x = w * (0.2 + i * 0.09)
            d.rectangle((x, h * 0.032, x + w * 0.06, h * 0.053), fill=(255, 255, 255, 110))
        d.rectangle((w * 0.75, h * 0.085, w, h), fill=(0, 0, 0, 120))
        d.rectangle((w * 0.77, h * 0.89, w * 0.98, h * 0.96), fill=(60, 110, 70, 220))
    return layer


def _backdrop(size: tuple[int, int]) -> Image.Image:
    """Stand-in for the map that shows through a transparent scoreboard."""
    w, h = size
    img = Image.new("RGB", size, (74, 92, 66))
    d = ImageDraw.Draw(img)
    for i in range(-h, w, max(24, w // 8)):
        d.line((i, h, i + h, 0), fill=(120, 128, 104), width=max(8, w // 24))
    return img


class CropEditor:
    def __init__(
        self,
        root: tk.Misc,
        source: Path,
        title: str,
        size: tuple[int, int],
        look: dict[str, int],
        overlay: str,
        on_done: Callable[[tuple[int, int, int, int]], None],
        scale: float = 1.0,
        font: str = "Segoe UI",
        box: tuple[int, int, int, int] | None = None,
    ) -> None:
        """size is the in-game picture size; on_done gets the chosen box in source pixels.

        look is {"dim": %, "clear": %}; the chosen values are left in self.look. Transparency is
        offered for the scoreboard only: there is nothing but black behind the menu background.
        """
        with Image.open(source) as img:
            picture = ImageOps.exif_transpose(img).convert("RGB")
        self._picture = picture
        self.look = dict(look)
        self._see_through = overlay == "scoreboard"
        self._on_done = on_done
        self._view = CropView(picture.size, size[0] / size[1])
        if box:
            self._view.set_box(box)
        fit = min(640 / size[0], 440 / size[1]) * scale
        self._w, self._h = round(size[0] * fit), round(size[1] * fit)
        self._layer = _overlay((self._w, self._h), overlay)
        self._show_overlay = tk.BooleanVar(root, True)
        self._drag_from: tuple[int, int] | None = None

        def px(value: float) -> int:
            return round(value * scale)

        win = self.window = tk.Toplevel(root, bg=_BG)
        win.title(title)
        win.resizable(False, False)
        win.attributes("-topmost", True)

        self._canvas = tk.Canvas(win, width=self._w, height=self._h, bg="black", highlightthickness=0, cursor="fleur")
        self._canvas.pack(padx=px(16), pady=(px(16), px(8)))
        self._item = self._canvas.create_image(0, 0, anchor="nw")
        tk.Label(win, text="Двигай картинку мышью, приближай колесом", bg=_BG, fg=_MUTED, font=(font, 9)).pack()

        self._slider = tk.Scale(
            win, from_=1.0, to=MAX_ZOOM, resolution=0.01, orient="horizontal", showvalue=False,
            command=self._slide, bg=_ACCENT, troughcolor=theme.BUTTON, activebackground=theme.ACCENT_FILL_HOVER,
            highlightthickness=0, bd=0, sliderrelief="flat", width=px(8), sliderlength=px(22), length=px(260),
        )
        self._slider.pack(pady=px(8))
        self._slider.set(self._view.zoom)

        sliders = [("Затемнение", "dim", 90)]
        if self._see_through:
            sliders.append(("Прозрачность", "clear", 90))
        panel = tk.Frame(win, bg=_BG)
        panel.pack(pady=(0, px(10)))
        for line, (text, key, top) in enumerate(sliders):
            tk.Label(panel, text=text, bg=_BG, fg=_TEXT, font=(font, 9), anchor="w").grid(row=line, column=0, sticky="w")
            value = tk.Label(panel, bg=_BG, fg=_MUTED, font=(font, 9), width=5, anchor="e")
            value.grid(row=line, column=2)

            def change(raw, key=key, value=value) -> None:
                self.look[key] = int(float(raw))
                value.configure(text=f"{self.look[key]}%")
                self._render()

            slider = tk.Scale(
                panel, from_=0, to=top, orient="horizontal", showvalue=False, bg=_ACCENT, troughcolor=theme.BUTTON,
                activebackground=theme.ACCENT_FILL_HOVER, highlightthickness=0, bd=0, sliderrelief="flat", width=px(8),
                sliderlength=px(22), length=px(220),
            )
            slider.set(self.look[key])
            slider.configure(command=change)
            slider.grid(row=line, column=1, padx=px(10), pady=px(3))
            value.configure(text=f"{self.look[key]}%")
            setattr(self, f"_{key}_slider", slider)

        row = tk.Frame(win, bg=_BG)
        row.pack(fill="x", padx=px(16), pady=(0, px(16)))
        tk.Checkbutton(
            row, text="Как в игре", variable=self._show_overlay, command=self._render, bg=_BG, fg=_MUTED,
            selectcolor=_BG, activebackground=_BG, activeforeground=_TEXT, font=(font, 9), bd=0,
        ).pack(side="left")
        for text, command, fill, color in (
            ("Применить", self._apply, _ACCENT, theme.ACCENT_INK),
            ("Отмена", win.destroy, theme.BUTTON, _TEXT),
        ):
            tk.Button(
                row, text=text, command=command, bg=fill, fg=color, activebackground=fill, activeforeground=color,
                font=(font, 9, "bold"), relief="flat", bd=0, padx=px(16), pady=px(5), cursor="hand2",
            ).pack(side="right", padx=(px(8), 0))

        self._canvas.bind("<ButtonPress-1>", lambda e: setattr(self, "_drag_from", (e.x, e.y)))
        self._canvas.bind("<B1-Motion>", self._move)
        win.bind("<MouseWheel>", lambda e: self._slider.set(self._view.zoom * (1.12 if e.delta > 0 else 1 / 1.12)))
        win.bind("<Return>", lambda _e: self._apply())
        win.bind("<Escape>", lambda _e: win.destroy())
        self._render()

        win.update_idletasks()
        x = max(0, (win.winfo_screenwidth() - win.winfo_reqwidth()) // 2)
        y = max(0, (win.winfo_screenheight() - win.winfo_reqheight()) // 2)
        win.geometry(f"+{x}+{y}")
        win.focus_force()
        win.grab_set()

    def _slide(self, value: str) -> None:
        self._view.set_zoom(float(value))
        self._render()

    def _move(self, event) -> None:
        if self._drag_from:
            self._view.drag(event.x - self._drag_from[0], event.y - self._drag_from[1], self._w)
            self._drag_from = (event.x, event.y)
            self._render()

    def _render(self) -> None:
        shot = self._picture.resize((self._w, self._h), Image.Resampling.BILINEAR, box=self._view.box())
        shot = ImageEnhance.Brightness(shot).enhance(1 - self.look["dim"] / 100)
        if self._see_through and self.look["clear"]:
            shot = Image.blend(shot, _backdrop(shot.size), self.look["clear"] / 100)
        shot = shot.convert("RGBA")
        if self._show_overlay.get():
            shot.alpha_composite(self._layer)
        self._photo = ImageTk.PhotoImage(shot.convert("RGB"), master=self.window)
        self._canvas.itemconfigure(self._item, image=self._photo)

    def _apply(self) -> None:
        box = tuple(round(v) for v in self._view.box())
        self.window.destroy()
        self._on_done(box)
