"""Frameless dark window for Largo Auto Config (Largo CRM design language)."""

from __future__ import annotations

import sys
import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog, messagebox
from collections.abc import Callable
from pathlib import Path

import windnd
from PIL import Image, ImageDraw, ImageEnhance, ImageOps, ImageTk

import background_library as library
import grid_manager
import menu_background
import tab_background
import crop_editor
import version
from win_shell import add_click_catcher, enable_dpi_awareness, enable_glass, screen_scale, hide_from_taskbar, set_taskbar_progress, window_handle, window_origin

# Design tokens (Largo CRM)
BG = "#010101"  # colour key: Tk paints it, Windows makes it see-through glass (see win_shell.enable_glass)
BG_RAISED = "#1c1c1c"
BG_CARD = "#181819"
BAR_BG = "#0d0d0d"  # title bar stays solid: click-through glass pixels could not be grabbed to drag the window
BG_INPUT = "#262626"
TEXT_MUTED = "#71717a"
LINE = "#27272a"
TEXT = "#f4f4f5"
TEXT_SECONDARY = "#d4d4d8"
TEXT_DIM = "#a1a1aa"
TEXT_MUTED_SM = "#9a9aa2"
ACCENT = "#a58cf8"
DANGER = "#ff6b6b"
LAMP_ONLINE = "#5b9ee6"
LAMP_OFF = "#3a3a3a"
SWITCH_OFF = "#2a2a2a"
PRIMARY = "#b9b9bc"  # rgba(228,228,231,.8) on BG
PRIMARY_HOVER = "#d4d4d8"
PRIMARY_TEXT = "#18181b"
CLOSE_HOVER = "#c42b1c"

WIDTH = 420
HEIGHT = 520
PAD = 16
RADIUS = 18
RADIUS_SM = 14

ASSETS = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "assets"
LOGO_ON = ASSETS / "brand_icon.png"
LOGO_OFF = ASSETS / "brand_off.png"
LOGO_SIZE = 30

# Layout numbers in this file are for 100% screen scale; px() turns them into real pixels.
SCALE = 1.0


def px(value: float) -> int:
    return round(value * SCALE)


def _grid_picture(name: str) -> Image.Image | None:
    path = grid_manager.preview_path(name)
    return Image.open(path).convert("RGB") if path else None


def _background_picture(kind: str, key: str) -> Image.Image | None:
    """How the saved background looks: cropped, darkened and with the game's panels drawn over."""
    item = library.get(kind, key)
    if not item or item.file.suffix.lower() not in menu_background.IMAGE_TYPES:
        return None
    module = menu_background if kind == "menu" else tab_background
    size = (960, 540) if kind == "menu" else (413, 453)
    with Image.open(item.file) as img:
        picture = ImageOps.exif_transpose(img).convert("RGB")
    if item.box:
        picture = picture.crop(item.box)
    picture = ImageOps.fit(picture, size, Image.Resampling.LANCZOS)
    look = item.look or module.look()
    picture = ImageEnhance.Brightness(picture).enhance(1 - look["dim"] / 100)
    if kind == "menu":
        return picture
    picture = picture.convert("RGBA")
    picture.alpha_composite(crop_editor._overlay(size, "scoreboard"))
    return picture.convert("RGB")


class _Canvas(tk.Canvas):
    """Canvas that takes sizes and coordinates in 100%-scale units."""

    def __init__(self, parent, **kw) -> None:
        for key in ("width", "height"):
            if key in kw:
                kw[key] = px(kw[key])
        super().__init__(parent, **kw)

    def _create(self, itemType, args, kw):
        if len(args) == 1 and isinstance(args[0], (tuple, list)):
            args = args[0]
        args = tuple(v * SCALE for v in args)
        if itemType == "window":
            for key in ("width", "height"):
                if key in kw:
                    kw[key] = px(kw[key])
        return super()._create(itemType, args, kw)


def _rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _blend(fg: str, bg: str, alpha: float) -> tuple[int, int, int]:
    f, b = _rgb(fg), _rgb(bg)
    return tuple(round(f[i] * alpha + b[i] * (1 - alpha)) for i in range(3))  # type: ignore[return-value]


def _finish(img: Image.Image, size: tuple[int, int]) -> ImageTk.PhotoImage:
    return ImageTk.PhotoImage(img.resize((px(size[0]), px(size[1])), Image.Resampling.LANCZOS).convert("RGB"))


def _rounded(w: int, h: int, r: int, fill: str, outline: str | None = None, bg: str = BG) -> ImageTk.PhotoImage:
    """Anti-aliased rounded rectangle (supersampled) — Tk canvas can't do smooth corners."""
    s = 4
    img = Image.new("RGB", (w * s, h * s), bg)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, w * s - 1, h * s - 1), radius=r * s, fill=outline or fill)
    if outline:
        d.rounded_rectangle((s, s, w * s - 1 - s, h * s - 1 - s), radius=(r - 1) * s, fill=fill)
    return _finish(img, (w, h))


def _switch(on: bool, bg: str) -> ImageTk.PhotoImage:
    w, h, s = 34, 16, 6
    img = Image.new("RGB", (w * s, h * s), bg)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, w * s - 1, h * s - 1), radius=h * s // 2, fill=ACCENT if on else SWITCH_OFF)
    k, m = 12 * s, 2 * s
    x = (w * s - m - k) if on else m
    d.ellipse((x, m, x + k, m + k), fill="#ffffff" if on else "#c8c8c8")
    return _finish(img, (w, h))


def _lamp(color: str, bg: str) -> ImageTk.PhotoImage:
    size, s = 15, 6
    img = Image.new("RGB", (size * s, size * s), bg)
    d = ImageDraw.Draw(img)
    c = size * s / 2
    d.ellipse((c - 7 * s, c - 7 * s, c + 7 * s, c + 7 * s), fill=_blend(color, bg, 0.16))
    d.ellipse((c - 4.5 * s, c - 4.5 * s, c + 4.5 * s, c + 4.5 * s), fill=color)
    return _finish(img, (size, size))


def _logo(path: Path) -> ImageTk.PhotoImage | None:
    if not path.is_file():
        return None
    img = Image.open(path).convert("RGBA").resize((px(LOGO_SIZE), px(LOGO_SIZE)), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", img.size, BAR_BG)
    canvas.alpha_composite(img)
    return ImageTk.PhotoImage(canvas.convert("RGB"))


class HoverTip:
    """Small delayed tooltip on hover."""

    def __init__(self, widget: tk.Widget, text: str, delay_ms: int = 280) -> None:
        self._widget = widget
        self._text = text
        self._delay = delay_ms
        self._job: str | None = None
        self._tip: tk.Toplevel | None = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, _event=None) -> None:
        self._hide()
        self._job = self._widget.after(self._delay, self._show)

    def _show(self) -> None:
        if self._tip is not None:
            return
        x = self._widget.winfo_rootx() + 8
        y = self._widget.winfo_rooty() + self._widget.winfo_height() + 6
        tip = tk.Toplevel(self._widget)
        tip.wm_overrideredirect(True)
        tip.wm_geometry(f"+{x}+{y}")
        try:
            tip.attributes("-topmost", True)
        except tk.TclError:
            pass
        frame = tk.Frame(tip, bg=LINE, padx=px(1), pady=px(1))
        frame.pack()
        tk.Label(
            frame,
            text=self._text,
            justify="left",
            bg="#151516",
            fg=TEXT_DIM,
            font=("Segoe UI", 8),
            padx=px(8),
            pady=px(6),
            wraplength=px(280),
        ).pack()
        self._tip = tip

    def _hide(self, _event=None) -> None:
        if self._job is not None:
            try:
                self._widget.after_cancel(self._job)
            except Exception:
                pass
            self._job = None
        if self._tip is not None:
            try:
                self._tip.destroy()
            except tk.TclError:
                pass
            self._tip = None


class _Card(_Canvas):
    """Labelled value card: UPPERCASE mono caption, value, status lamp."""

    def __init__(self, parent: tk.Widget, width: int, label: str, mono: str) -> None:
        super().__init__(parent, width=width, height=56, bg=BG, highlightthickness=0, bd=0)
        self._bg_img = _rounded(width, 56, RADIUS, BG_CARD)
        self._lamps = {c: _lamp(c, BG_CARD) for c in (LAMP_ONLINE, ACCENT, LAMP_OFF)}
        self.create_image(0, 0, image=self._bg_img, anchor="nw")
        self.create_text(14, 17, text=label.upper(), anchor="w", fill=TEXT_MUTED_SM, font=(mono, 8))
        self._lamp_item = self.create_image(14, 38, image=self._lamps[LAMP_OFF], anchor="w")
        self._value = self.create_text(34, 38, text="—", anchor="w", fill=TEXT, font=(mono, 11))

    def set(self, value: str, lamp: str) -> None:
        self.itemconfigure(self._value, text=value)
        self.itemconfigure(self._lamp_item, image=self._lamps[lamp])


class _Button(_Canvas):
    """Rounded button: 'primary' (light) or outlined ghost."""

    def __init__(self, parent: tk.Widget, text: str, command: Callable[[], None], font: tuple, primary: bool, bg: str = BG) -> None:
        w, h = tkfont.Font(font=font).measure(text) + 28, 28
        super().__init__(parent, width=w, height=h, bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        if primary:
            idle = _rounded(w, h, RADIUS_SM, PRIMARY, bg=bg)
            hover = _rounded(w, h, RADIUS_SM, PRIMARY_HOVER, bg=bg)
            self._fg = (PRIMARY_TEXT, PRIMARY_TEXT)
        else:
            idle = _rounded(w, h, RADIUS_SM, BG_CARD, bg=bg)
            hover = _rounded(w, h, RADIUS_SM, "#262628", bg=bg)
            self._fg = (TEXT_DIM, TEXT)
        self._imgs = (idle, hover)
        self._bg_item = self.create_image(0, 0, image=idle, anchor="nw")
        self._label = self.create_text(w // 2, h // 2, text=text, fill=self._fg[0], font=font)
        self.bind("<Enter>", lambda _e: self._paint(1))
        self.bind("<Leave>", lambda _e: self._paint(0))
        self.bind("<Button-1>", lambda _e: command())

    def _paint(self, state: int) -> None:
        self.itemconfigure(self._bg_item, image=self._imgs[state])
        self.itemconfigure(self._label, fill=self._fg[state])


class _ToggleCard(_Canvas):
    """Card with a caption on the left and a pill switch on the right."""

    def __init__(self, parent: tk.Widget, width: int, label: str, command: Callable[[], None], sans: str) -> None:
        super().__init__(parent, width=width, height=44, bg=BG, highlightthickness=0, bd=0, cursor="hand2")
        self._bg_img = _rounded(width, 44, RADIUS, BG_CARD)
        self._on = _switch(True, BG_CARD)
        self._off = _switch(False, BG_CARD)
        self.create_image(0, 0, image=self._bg_img, anchor="nw")
        self.create_text(14, 22, text=label, anchor="w", fill=TEXT_SECONDARY, font=(sans, 10))
        self._sw = self.create_image(width - 14, 22, image=self._on, anchor="e")
        self.bind("<Button-1>", lambda _e: command())

    def set(self, enabled: bool) -> None:
        self.itemconfigure(self._sw, image=self._on if enabled else self._off)


class _FileCard(_Canvas):
    """Card that shows a chosen file name (or a hint); click picks, right click clears."""

    def __init__(
        self,
        parent: tk.Widget,
        width: int,
        label: str,
        on_click: Callable[[], None],
        on_clear: Callable[[], None],
        sans: str,
        mono: str,
    ) -> None:
        super().__init__(parent, width=width, height=44, bg=BG, highlightthickness=0, bd=0, cursor="hand2")
        self._idle = _rounded(width, 44, RADIUS, BG_CARD)
        self._hover = _rounded(width, 44, RADIUS, "#212123")
        self._bg_item = self.create_image(0, 0, image=self._idle, anchor="nw")
        self.create_text(14, 22, text=label, anchor="w", fill=TEXT_SECONDARY, font=(sans, 10))
        self._value = self.create_text(width - 14, 22, text="", anchor="e", fill=TEXT_MUTED_SM, font=(mono, 9))
        self.set("")
        self.bind("<Enter>", lambda _e: self.itemconfigure(self._bg_item, image=self._hover))
        self.bind("<Leave>", lambda _e: self.itemconfigure(self._bg_item, image=self._idle))
        self.bind("<Button-1>", lambda _e: on_click())
        self.bind("<Button-3>", lambda _e: on_clear())

    def set(self, name: str) -> None:
        if name:
            shown = name if len(name) <= 26 else name[:23] + "…"
            self.itemconfigure(self._value, text=shown, fill=ACCENT)
        else:
            self.itemconfigure(self._value, text="выбрать или перетащить", fill=TEXT_MUTED_SM)


class _Pill(_Canvas):
    """Rounded pill button with its own colours; text can change (selected / not selected)."""

    def __init__(self, parent, text, command, font, width, height=32, fill=BG_CARD, hover="#262628",
                 fg=TEXT_DIM, fg_hover=TEXT, outline=None, bg=BG) -> None:
        super().__init__(parent, width=width, height=height, bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self._w_px, self._h_px = width, height
        self._colors = (fill, hover, fg, fg_hover, outline, bg)
        self._imgs: dict = {}
        self._bg_item = self.create_image(0, 0, anchor="nw")
        self._label = self.create_text(width // 2, height // 2, text=text, font=font)
        self._state = 0
        self.bind("<Enter>", lambda _e: self._paint(1))
        self.bind("<Leave>", lambda _e: self._paint(0))
        self.bind("<Button-1>", lambda _e: command())
        self.style(fill, hover, fg, fg_hover, outline)

    def style(self, fill, hover, fg, fg_hover, outline=None) -> None:
        bg = self._colors[5]
        self._colors = (fill, hover, fg, fg_hover, outline, bg)
        self._imgs = {
            0: _rounded(self._w_px, self._h_px, self._h_px // 2, fill, outline, bg=bg),
            1: _rounded(self._w_px, self._h_px, self._h_px // 2, hover, outline, bg=bg),
        }
        self._paint(self._state)

    def set_text(self, text: str) -> None:
        self.itemconfigure(self._label, text=text)

    def _paint(self, state: int) -> None:
        self._state = state
        self.itemconfigure(self._bg_item, image=self._imgs[state])
        self.itemconfigure(self._label, fill=self._colors[3] if state else self._colors[2])


class _Tabs(_Canvas):
    """Segmented pill with the section names; the active one is tinted with the accent."""

    TRACK = "#0e0e10"
    ACTIVE = "#2b2547"

    def __init__(self, parent, width, names, on_change, font) -> None:
        super().__init__(parent, width=width, height=36, bg=BG, highlightthickness=0, bd=0, cursor="hand2")
        self._names, self._on_change, self._font = names, on_change, font
        self._seg = (width - 8) / len(names)
        self._track = _rounded(width, 36, 18, self.TRACK)
        self._active = _rounded(int(self._seg), 28, 14, self.ACTIVE, bg=self.TRACK)
        self._index = 0
        self.bind("<Button-1>", self._click)
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        self.create_image(0, 0, image=self._track, anchor="nw")
        for i, name in enumerate(self._names):
            x0 = 4 + i * self._seg
            if i == self._index:
                self.create_image(x0, 4, image=self._active, anchor="nw")
            self.create_text(
                x0 + self._seg / 2, 18, text=name, font=self._font,
                fill=ACCENT if i == self._index else TEXT_MUTED_SM,
            )

    def _click(self, event) -> None:
        i = max(0, min(len(self._names) - 1, int((event.x / SCALE - 4) // self._seg)))
        if i != self._index:
            self.select(i)
            self._on_change(i)

    def select(self, index: int) -> None:
        self._index = index
        self._draw()


class _Carousel(_Canvas):
    """Big picture of the grid with ‹ › to flip through the list (mouse wheel works too)."""

    def __init__(self, parent, width, height, on_view, load=_grid_picture, whole=False) -> None:
        super().__init__(parent, width=width, height=height, bg=BG, highlightthickness=0, bd=0)
        self._w_px, self._h_px = width, height
        self._load, self._whole = load, whole
        self._on_view = on_view
        self._names: list[str] = []
        self._selected = ""
        self._index = 0
        self._cache: dict[str, ImageTk.PhotoImage] = {}
        self._placeholder = _rounded(width, height, 16, "#0a0f11")
        self._arrow = {False: _rounded(34, 34, 17, "#0b0b0d"), True: _rounded(34, 34, 17, "#26262b")}
        self.bind("<MouseWheel>", lambda e: self.flip(-1 if e.delta > 0 else 1))

    def _image(self, name: str) -> ImageTk.PhotoImage:
        cached = self._cache.get(name)
        if cached is not None:
            return cached
        w, h = px(self._w_px), px(self._h_px)
        photo = self._placeholder
        try:
            src = self._load(name)
            if src is not None:
                scale = (min if self._whole else max)(w / src.width, h / src.height)
                src = src.resize((max(1, round(src.width * scale)), max(1, round(src.height * scale))), Image.Resampling.LANCZOS)
                crop = Image.new("RGB", (w, h), (10, 10, 12))
                crop.paste(src, ((w - src.width) // 2, (h - src.height) // 2))
                s = 4
                mask = Image.new("L", (w * s, h * s), 0)
                ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * s - 1, h * s - 1), radius=px(16) * s, fill=255)
                mask = mask.resize((w, h), Image.Resampling.LANCZOS)
                canvas = Image.new("RGB", (w, h), _rgb(BG))
                canvas.paste(crop, (0, 0), mask)
                photo = ImageTk.PhotoImage(canvas)
        except Exception:
            photo = self._placeholder
        self._cache[name] = photo
        return photo

    def set(self, names: list[str], selected: str) -> None:
        current = self.current()
        self._names, self._selected = names, selected
        if selected in names and (not current or current not in names):
            self._index = names.index(selected)
        elif current in names:
            self._index = names.index(current)
        else:
            self._index = 0
        self._render()

    def current(self) -> str:
        return self._names[self._index] if self._names else ""

    def flip(self, step: int) -> None:
        if not self._names:
            return
        self._index = (self._index + step) % len(self._names)
        self._render()

    def _render(self) -> None:
        self.delete("all")
        name = self.current()
        if name:
            image = self._image(name)
            self.create_image(0, 0, image=image, anchor="nw")
            if image is self._placeholder:
                self.create_text(self._w_px // 2, self._h_px // 2, text="▶  видео", fill=TEXT_DIM, font=("Segoe UI", 12))
        else:
            self.create_image(0, 0, image=self._placeholder, anchor="nw")
        cy = self._h_px // 2
        for tag, x, glyph, step in (("prev", 10, "‹", -1), ("next", self._w_px - 44, "›", 1)):
            item = self.create_image(x, cy - 17, image=self._arrow[False], anchor="nw", tags=(tag,))
            self.create_text(x + 17, cy - 2, text=glyph, fill=TEXT, font=("Segoe UI", 16), tags=(tag,))
            self.tag_bind(tag, "<Button-1>", lambda _e, st=step: self.flip(st))
            self.tag_bind(tag, "<Enter>", lambda _e, it=item: (self.itemconfigure(it, image=self._arrow[True]), self.configure(cursor="hand2")))
            self.tag_bind(tag, "<Leave>", lambda _e, it=item: (self.itemconfigure(it, image=self._arrow[False]), self.configure(cursor="")))
        self._on_view(name, self._index, len(self._names))


class _EntryCard(_Canvas):
    """Card with a caption and a single-line text field (commits on Enter / focus out)."""

    HINT = "-novid -console +fps_max 144"

    def __init__(
        self, parent: tk.Widget, width: int, label: str, on_commit: Callable[[str], None], mono: str
    ) -> None:
        super().__init__(parent, width=width, height=68, bg=BG, highlightthickness=0, bd=0)
        self._on_commit = on_commit
        self._bg_img = _rounded(width, 68, RADIUS, BG_CARD)
        self._field_img = _rounded(width - 20, 28, RADIUS_SM, BG_INPUT, bg=BG_CARD)
        self.create_image(0, 0, image=self._bg_img, anchor="nw")
        self.create_text(14, 17, text=label.upper(), anchor="w", fill=TEXT_MUTED_SM, font=(mono, 8))
        self.create_image(10, 30, image=self._field_img, anchor="nw")
        self._placeholder = True
        self._entry = tk.Entry(
            self,
            bd=0,
            relief="flat",
            bg=BG_INPUT,
            fg=TEXT_MUTED_SM,
            insertbackground=TEXT,
            selectbackground="#3f3f46",
            selectforeground=TEXT,
            highlightthickness=0,
            font=(mono, 9),
        )
        self.create_window(18, 44, window=self._entry, anchor="w", width=width - 36, height=20)
        self._show_hint()
        self._entry.bind("<FocusIn>", self._focus_in)
        self._entry.bind("<FocusOut>", self._focus_out)
        self._entry.bind("<Return>", lambda _e: self._commit())
        self._entry.bind("<Button-1>", lambda _e: self._entry.focus_force(), add="+")
        self._entry.bind("<Control-KeyPress>", self._shortcut)
        self._menu = tk.Menu(self, tearoff=0)
        for title, event in (("Вырезать", "<<Cut>>"), ("Копировать", "<<Copy>>"), ("Вставить", "<<Paste>>")):
            self._menu.add_command(label=title, command=lambda ev=event: self._entry.event_generate(ev))
        self._entry.bind("<Button-3>", self._show_menu)

    def _shortcut(self, event):
        """Ctrl+C/V/X/A by physical key: Tk only knows them in the English layout."""
        action = {67: "<<Copy>>", 86: "<<Paste>>", 88: "<<Cut>>", 65: "<<SelectAll>>"}.get(event.keycode)
        if action is None:
            return None
        self._entry.event_generate(action)
        return "break"  # or the built-in English-layout binding would paste a second time

    def _show_menu(self, event) -> None:
        self._entry.focus_force()
        self._focus_in()
        self._menu.tk_popup(event.x_root, event.y_root)

    def _show_hint(self) -> None:
        self._placeholder = True
        self._entry.delete(0, "end")
        self._entry.insert(0, self.HINT)
        self._entry.configure(fg=TEXT_MUTED)

    def _focus_in(self, _e=None) -> None:
        if self._placeholder:
            self._placeholder = False
            self._entry.delete(0, "end")
            self._entry.configure(fg=TEXT)

    def _focus_out(self, _e=None) -> None:
        self._commit()
        if not self._entry.get().strip():
            self._show_hint()

    def _commit(self) -> None:
        if not self._placeholder:
            self._on_commit(self._entry.get().strip())

    def set(self, text: str) -> None:
        if text:
            self._placeholder = False
            self._entry.delete(0, "end")
            self._entry.insert(0, text)
            self._entry.configure(fg=TEXT)
        else:
            self._show_hint()


class _Gallery(tk.Frame):
    """A page like the hero grids one: preview of each saved background and buttons under it."""

    def __init__(self, parent, width, kind, sans, mono, on_use, on_add, on_edit, on_delete, hint) -> None:
        super().__init__(parent, bg=BG)
        self.kind = kind
        self.carousel = _Carousel(
            self, width, 214, self._view, load=lambda key: _background_picture(kind, key), whole=kind == "tab"
        )
        self.carousel.pack()
        info = tk.Frame(self, bg=BG)
        info.pack(fill="x", pady=(px(10), 0))
        self._name = tk.Label(info, text="", bg=BG, fg=TEXT, font=(sans, 12, "bold"), anchor="w")
        self._name.pack(side="left")
        self._count = tk.Label(info, text="", bg=BG, fg=TEXT_MUTED, font=(mono, 9))
        self._count.pack(side="right")
        row = tk.Frame(self, bg=BG)
        row.pack(fill="x", pady=(px(10), 0))
        self._use = _Pill(row, "Выбрать", lambda: on_use(self), (sans, 9, "bold"), width=100, height=32)
        self._use.pack(side="left")
        HoverTip(self._use, hint)
        _Pill(row, "+ Добавить", lambda: on_add(), (sans, 9), width=96, height=32).pack(side="left", padx=(px(6), 0))
        self._edit = _Pill(row, "Настроить", lambda: on_edit(self), (sans, 9), width=92, height=32)
        self._delete = _Pill(row, "Убрать", lambda: on_delete(self), (sans, 9), width=74, height=32)

    def refresh(self, installed: bool, show: str = "") -> None:
        keys = library.keys(self.kind)
        chosen = library.selected(self.kind) if installed else ""
        carousel = self.carousel
        carousel._cache.clear()
        carousel._names, carousel._selected = keys, chosen
        wanted = next((k for k in (show, carousel.current(), chosen) if k in keys), keys[-1] if keys else "")
        carousel._index = keys.index(wanted) if wanted else 0
        carousel._render()

    def _view(self, key: str, index: int, total: int) -> None:
        item = library.get(self.kind, key) if key else None
        name = item.name if item else "Фонов пока нет"
        self._name.configure(text=name if len(name) <= 30 else name[:27] + "…")
        self._count.configure(text=f"{index + 1} из {total}" if total else "")
        if item and key == self.carousel._selected:
            self._use.set_text("Стоит  ✓")
            self._use.style("#2b2547", "#352c58", ACCENT, ACCENT)
        else:
            self._use.set_text("Выбрать")
            self._use.style(ACCENT, "#b9a4fa", "#17122b", "#17122b")
        self._edit.pack_forget()
        self._delete.pack_forget()
        if item:
            self._delete.pack(side="right")
            if item.file.suffix.lower() in menu_background.IMAGE_TYPES:
                self._edit.pack(side="left", padx=(px(6), 0))


class AppWindow:
    def __init__(
        self,
        on_toggle_auto: Callable[[bool], None],
        on_toggle_autostart: Callable[[bool], None],
        on_set_master: Callable[[], None],
        on_pick_autoexec: Callable[[str], None],
        on_clear_autoexec: Callable[[], None],
        on_launch_options: Callable[[str], None],
        on_apply: Callable[[], None],
        on_close: Callable[[], None],
        on_minimize: Callable[[], None],
        on_update: Callable[[], None] | None = None,
        on_pick_grid: Callable[[str], None] | None = None,
        on_add_grid: Callable[[str], None] | None = None,
        on_delete_grid: Callable[[str], None] | None = None,
        on_launch_dota: Callable[[], None] | None = None,
        on_pick_tab_bg: Callable[[str], None] | None = None,
        on_clear_tab_bg: Callable[[], None] | None = None,
        on_pick_menu_bg: Callable[[str], None] | None = None,
        on_clear_menu_bg: Callable[[], None] | None = None,
    ) -> None:
        self._on_pick_tab_bg = on_pick_tab_bg or (lambda _p: None)
        self._on_clear_tab_bg = on_clear_tab_bg or (lambda: None)
        self._on_pick_menu_bg = on_pick_menu_bg or (lambda _p: None)
        self._on_clear_menu_bg = on_clear_menu_bg or (lambda: None)
        self._on_launch_dota = on_launch_dota or (lambda: None)
        self._on_pick_grid = on_pick_grid or (lambda _n: None)
        self._on_add_grid = on_add_grid or (lambda _p: None)
        self._on_delete_grid = on_delete_grid or (lambda _n: None)
        self._on_update = on_update
        self._status_text = ""
        self._dragging = False
        self._idle_text = ""
        self._update_btn: tk.Label | None = None
        self._update_pulse = 0
        self._on_toggle_auto = on_toggle_auto
        self._on_toggle_autostart = on_toggle_autostart
        self._on_set_master = on_set_master
        self._on_pick_autoexec = on_pick_autoexec
        self._on_clear_autoexec = on_clear_autoexec
        self._on_launch_options = on_launch_options
        self._on_apply = on_apply
        self._on_close = on_close
        self._on_minimize = on_minimize
        self._auto = True
        self._autostart = False
        self._drag_x = 0
        self._drag_y = 0

        global SCALE
        enable_dpi_awareness()  # must happen before the first window, or Windows stretches it and it goes blurry
        self.root = tk.Tk()
        SCALE = screen_scale(self.root)
        self.root.title("Largo Auto Config")
        self.root.configure(bg=BG)
        self.root.geometry(f"{px(WIDTH)}x{px(HEIGHT)}")
        self.root.resizable(False, False)
        self.root.overrideredirect(True)
        self.root.attributes("-transparentcolor", BG)
        self.root.after(50, lambda: hide_from_taskbar(self.root))
        self.root.after(120, lambda: enable_glass(self.root, 0x0F0F0F, 0x90))
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        families = set(tkfont.families(self.root))
        self._sans = "Inter" if "Inter" in families else "Segoe UI"
        self._mono = "JetBrains Mono" if "JetBrains Mono" in families else "Consolas"

        self._logo_on = _logo(LOGO_ON)
        self._logo_off = _logo(LOGO_OFF) or self._logo_on

        shell = tk.Frame(self.root, bg=BG, highlightthickness=1, highlightbackground=LINE)
        shell.pack(fill="both", expand=True)
        self._build_titlebar(shell)
        self._build_body(shell)
        self.set_auto(True)
        add_click_catcher(self.root)
        try:
            windnd.hook_dropfiles(self.root, func=self._on_drop_files)
        except Exception:
            pass

    # ---- layout -----------------------------------------------------------

    def _build_titlebar(self, parent: tk.Frame) -> None:
        bar = tk.Frame(parent, bg=BAR_BG, height=px(40))
        bar.pack(fill="x")
        bar.pack_propagate(False)

        self._logo_label = tk.Label(bar, bg=BAR_BG, bd=0, image=self._logo_on)
        self._logo_label.pack(side="left", padx=(px(PAD), px(8)))
        title = tk.Label(bar, text="largo auto config", bg=BAR_BG, fg=TEXT_MUTED_SM, font=(self._mono, 9), anchor="w")
        title.pack(side="left")
        ver = tk.Label(bar, text=f"v{version.APP_VERSION}", bg=BAR_BG, fg="#4a4a50", font=(self._mono, 8), anchor="w")
        ver.pack(side="left", padx=(px(8), 0))

        for w in (bar, self._logo_label, title):
            w.bind("<ButtonPress-1>", self._start_drag)
            w.bind("<B1-Motion>", self._on_drag)
            w.bind("<ButtonRelease-1>", self._end_drag)

        controls = tk.Frame(bar, bg=BAR_BG)
        controls.pack(side="right")
        self._mk_win_btn(controls, "—", self._on_minimize).pack(side="left")
        self._mk_win_btn(controls, "×", self._on_close, close=True).pack(side="left")
        # значок обновления: появляется, когда на GitHub вышла новая версия
        self._update_btn = tk.Label(bar, text="↑", bg=BAR_BG, fg=ACCENT, font=("Segoe UI Semibold", 12), cursor="hand2", padx=px(10))
        self._update_btn.bind("<Button-1>", lambda _e: self._on_update and self._on_update())
        self._update_tip = HoverTip(self._update_btn, "Доступно обновление")
        # Тонкая линия под шапкой: она же полоса загрузки обновления
        self._line = _Canvas(parent, height=2, bg=LINE, highlightthickness=0, bd=0)
        self._line.pack(fill="x")

    def set_progress(self, fraction) -> None:
        """Полоса загрузки обновления: линия под шапкой и кнопка в панели задач. None — убрать."""
        line = self._line
        line.delete("all")
        if fraction is not None:
            width = max(1, line.winfo_width() / SCALE)
            line.create_rectangle(0, 0, int(width * max(0.0, min(1.0, fraction))), 2, fill=ACCENT, width=0)
        try:
            set_taskbar_progress(window_handle(self.root), None if fraction is None else int(fraction * 1000), None if fraction is None else 1000)
        except Exception:
            pass

    def _mk_win_btn(self, parent: tk.Frame, text: str, command, close: bool = False) -> tk.Label:
        btn = tk.Label(parent, text=text, bg=BAR_BG, fg=TEXT_DIM, width=4, font=("Segoe UI", 11), cursor="hand2")
        btn.bind("<Enter>", lambda _e: btn.configure(bg=CLOSE_HOVER if close else BG_RAISED, fg="#ffffff"))
        btn.bind("<Leave>", lambda _e: btn.configure(bg=BAR_BG, fg=TEXT_DIM))
        btn.bind("<Button-1>", lambda _e: command())
        return btn

    def _build_body(self, parent: tk.Frame) -> None:
        inner_w = WIDTH - 2 * PAD - 2

        # bottom bar first (side="bottom") so it always keeps its space: status on the left, launch on the right
        bar = tk.Frame(parent, bg=BG)
        bar.pack(side="bottom", fill="x", padx=px(PAD), pady=(0, px(14)))
        launch_btn = _Pill(
            bar, "▶  Запуск Dota", self._on_launch_dota, (self._sans, 10, "bold"), width=150, height=40,
            fill=ACCENT, hover="#b9a4fa", fg="#17122b", fg_hover="#17122b",
        )
        launch_btn.pack(side="right")
        HoverTip(launch_btn, "Сначала применит всё выбранное к текущему аккаунту, потом запустит Dota 2 через Steam.")
        self.status_var = tk.StringVar(value="")
        self._status = tk.Label(
            bar, textvariable=self.status_var, bg=BG, fg=TEXT_MUTED_SM, font=(self._mono, 9),
            anchor="w", justify="left", wraplength=px(inner_w - 170),
        )
        self._status.pack(side="left", fill="x", expand=True)

        self._tabs = _Tabs(parent, inner_w, ["Главное", "Сетки", "Меню", "Таб", "Запуск"], self._show_tab, (self._sans, 9, "bold"))
        self._tabs.pack(padx=px(PAD), pady=(px(12), 0))
        holder = tk.Frame(parent, bg=BG)
        holder.pack(fill="both", expand=True, padx=px(PAD), pady=(px(12), 0))
        self._tab_frames = [tk.Frame(holder, bg=BG) for _ in range(5)]

        # --- Главное
        main = self._tab_frames[0]
        self._account_card = _Card(main, inner_w, "Аккаунт", self._mono)
        self._account_card.pack(pady=(0, px(8)))
        self._master_card = _Card(main, inner_w, "Главный аккаунт", self._mono)
        self._master_card.pack(pady=(0, px(8)))
        self._toggle = _ToggleCard(main, inner_w, "Автозамена", self._toggle_auto, self._sans)
        self._toggle.pack(pady=(0, px(8)))
        self._autostart_toggle = _ToggleCard(main, inner_w, "Автозапуск с Windows", self._toggle_autostart, self._sans)
        self._autostart_toggle.pack(pady=(0, px(12)))
        master_btn = _Button(main, "Сделать главным", self._on_set_master, (self._sans, 9, "bold"), primary=True)
        master_btn.pack(anchor="w")
        HoverTip(
            master_btn,
            "Войди в аккаунт с нужными хоткеями и настройками и нажми сюда. "
            "На остальных аккаунтах они подставятся сами.",
        )

        # --- Сетки героев
        grids = self._tab_frames[1]
        self._carousel = _Carousel(grids, inner_w, 214, self._on_grid_view)
        self._carousel.pack()
        info = tk.Frame(grids, bg=BG)
        info.pack(fill="x", pady=(px(10), 0))
        self._grid_name = tk.Label(info, text="", bg=BG, fg=TEXT, font=(self._sans, 12, "bold"), anchor="w")
        self._grid_name.pack(side="left")
        self._grid_count = tk.Label(info, text="", bg=BG, fg=TEXT_MUTED, font=(self._mono, 9))
        self._grid_count.pack(side="right")
        row = tk.Frame(grids, bg=BG)
        row.pack(fill="x", pady=(px(10), 0))
        self._grid_select = _Pill(row, "Выбрать", self._toggle_grid, (self._sans, 9, "bold"), width=132, height=32)
        self._grid_select.pack(side="left")
        HoverTip(
            self._grid_select,
            "Выбранная сетка подставится на каждый аккаунт, а героев, которых ты в ней расставишь, "
            "приложение запомнит и перенесёт дальше. Нажми ещё раз на выбранную, чтобы снять выбор.",
        )
        _Pill(row, "+ Добавить свою", self._pick_grid_file, (self._sans, 9), width=130, height=32).pack(side="left", padx=(px(8), 0))
        self._grid_remove = _Pill(row, "Убрать", self._remove_grid, (self._sans, 9), width=78, height=32)
        self._grid_remove.pack(side="right")

        # --- Меню и Таб: фоны
        self._galleries = {}
        for index, kind, add, hint in (
            (2, "menu", self._pick_menu_bg,
             "Фон главного меню вместо стандартного: картинка или анимация. Видно только тебе. Это мод файлов игры, "
             "Valve его официально не поддерживает. Нажми на стоящий ещё раз, чтобы вернуть стандартный."),
            (3, "tab", self._pick_tab_bg,
             "Картинка под таблицей игроков (Tab). Видно только тебе. Это мод файлов игры, "
             "Valve его официально не поддерживает. Нажми на стоящий ещё раз, чтобы вернуть стандартный."),
        ):
            gallery = _Gallery(
                self._tab_frames[index], inner_w, kind, self._sans, self._mono,
                self._use_background, add, self._edit_background, self._delete_background, hint,
            )
            gallery.pack(fill="x")
            self._galleries[kind] = gallery
        self._adopt_installed()

        # --- Запуск
        run = self._tab_frames[4]
        self._autoexec_card = _FileCard(
            run, inner_w, "Autoexec CFG", self._pick_autoexec, self._on_clear_autoexec, self._sans, self._mono
        )
        self._autoexec_card.pack(pady=(0, px(8)))
        self._launch_card = _EntryCard(run, inner_w, "Параметры запуска Dota", self._on_launch_options, self._mono)
        self._launch_card.pack(pady=(0, px(12)))
        HoverTip(
            self._launch_card,
            "Параметры запуска Dota 2 из Steam (-novid, -console, +exec ...). "
            "Применяются ко всем аккаунтам на этом ПК. Для текущего аккаунта подставятся "
            "после смены аккаунта или перезапуска Steam. Enter — сохранить.",
        )
        HoverTip(
            self._autoexec_card,
            "Нажми или перетащи сюда свой autoexec .cfg. Он будет записываться в Dota "
            "при каждом запуске приложения и смене аккаунта. Правая кнопка мыши — убрать.",
        )
        _Button(run, "Применить сейчас", self._on_apply, (self._sans, 9), primary=False).pack(anchor="w")

        self._show_tab(0)

    def _show_tab(self, index: int) -> None:
        for i, frame in enumerate(self._tab_frames):
            if i == index:
                frame.pack(fill="both", expand=True)
            else:
                frame.pack_forget()
        self._tabs.select(index)
        self._tab_index = index

    # ---- background pages ----------------------------------------------------

    def _installed(self, kind: str):
        if kind == "menu":
            return menu_background.current()
        return tab_background.IMAGE_PATH if tab_background.has_image() else None

    def _adopt_installed(self) -> None:
        """A background set by an earlier version goes into the library once."""
        for kind, module in (("menu", menu_background), ("tab", tab_background)):
            installed = self._installed(kind)
            if installed and not library.keys(kind):
                file, box = crop_editor.recall(kind, installed)
                look = module.look() if box else {"dim": module.look()["dim"], "clear": 0}
                try:
                    library.select(kind, library.add(kind, file, box, look, name="Текущий фон").key)
                except OSError:
                    pass
            self._galleries[kind].refresh(bool(installed))

    def _install(self, item, kind: str) -> None:
        """Hand a library item to the app; its darkening and transparency go with it."""
        module = menu_background if kind == "menu" else tab_background
        try:
            if item.look:
                tab_background.save_look(module.LOOK_PATH, **item.look)
            library.select(kind, item.key)
        except OSError:
            self.set_status("не удалось сохранить фон", ok=False)
            return
        if kind == "tab":
            self._on_pick_tab_bg(str(item.file), item.box)
        else:
            self._on_pick_menu_bg(str(item.file), item.box)
        self._galleries[kind].refresh(True, item.key)

    def _use_background(self, gallery) -> None:
        kind, key = gallery.kind, gallery.carousel.current()
        item = library.get(kind, key) if key else None
        if not item:
            (self._pick_menu_bg if kind == "menu" else self._pick_tab_bg)()
        elif key == gallery.carousel._selected:
            (self._on_clear_menu_bg if kind == "menu" else self._on_clear_tab_bg)()
        else:
            self._install(item, kind)

    def _edit_background(self, gallery) -> None:
        item = library.get(gallery.kind, gallery.carousel.current())
        if item:
            crop = self._crop_menu_bg if gallery.kind == "menu" else self._crop_tab_bg
            crop(str(item.file), item.box, item)

    def _delete_background(self, gallery) -> None:
        kind, key = gallery.kind, gallery.carousel.current()
        item = library.get(kind, key)
        if not item or not messagebox.askyesno(
            "Убрать фон", f"Убрать «{item.name}» из списка? Твой исходный файл останется.", parent=self.root
        ):
            return
        if key == gallery.carousel._selected:
            (self._on_clear_menu_bg if kind == "menu" else self._on_clear_tab_bg)()
            if self._installed(kind):  # Dota is running: the status line already says to close it
                return
        library.delete(kind, key)
        gallery.refresh(bool(self._installed(kind)))

    # ---- hero grids tab ----------------------------------------------------

    def _on_grid_view(self, name: str, index: int, total: int) -> None:
        """The carousel shows another grid: update name, counter and the buttons."""
        self._grid_name.configure(text=name or "Сеток пока нет")
        self._grid_count.configure(text=f"{index + 1} из {total}" if total else "")
        chosen = bool(name) and name == getattr(self._carousel, "_selected", "")
        if chosen:
            self._grid_select.set_text("Выбрана  ✓")
            self._grid_select.style("#2b2547", "#352c58", ACCENT, ACCENT)
        else:
            self._grid_select.set_text("Выбрать")
            self._grid_select.style(ACCENT, "#b9a4fa", "#17122b", "#17122b")
        if name and grid_manager.is_removable(name):
            self._grid_remove.set_text("Убрать" if not grid_manager.is_bundled(name) else "Сбросить")
            self._grid_remove.pack(side="right")
        else:
            self._grid_remove.pack_forget()

    def _toggle_grid(self) -> None:
        name = self._carousel.current()
        if name:
            self._on_pick_grid("" if name == self._carousel._selected else name)

    def _remove_grid(self) -> None:
        name = self._carousel.current()
        if name:
            self._on_delete_grid(name)

    # ---- drag / actions ----------------------------------------------------

    def _end_drag(self, _event) -> None:
        if self._dragging:
            self._dragging = False
            enable_glass(self.root, 0x0F0F0F, 0x90)

    def _start_drag(self, event) -> None:
        ox, oy = window_origin(self.root)
        self._drag_x = event.x_root - ox
        self._drag_y = event.y_root - oy

    def _on_drag(self, event) -> None:
        if not self._dragging:  # a plain click must not change the look; blur only goes off while moving
            self._dragging = True
            enable_glass(self.root, 0x0F0F0F, 0xC8, blur=False)
        self.root.geometry(f"+{event.x_root - self._drag_x}+{event.y_root - self._drag_y}")

    def _toggle_auto(self) -> None:
        self.set_auto(not self._auto)
        self._on_toggle_auto(self._auto)

    def _pick_autoexec(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.root, title="Выбери autoexec CFG", filetypes=[("Config", "*.cfg"), ("Все файлы", "*.*")]
        )
        if path:
            self._on_pick_autoexec(path)

    def _pick_tab_bg(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.root, title="Картинка под таблицу (Tab)",
            filetypes=[("Картинки", "*.png *.jpg *.jpeg *.webp *.bmp"), ("Все файлы", "*.*")],
        )
        if path:
            self._crop_tab_bg(path)

    def _crop(self, path: str, kind: str, title: str, size, box=None, item=None) -> None:
        """Let the player choose the visible part and the look, keep it in the library and install."""
        module = menu_background if kind == "menu" else tab_background

        def apply(chosen) -> None:
            try:
                saved = library.add(kind, Path(path), chosen, editor.look, name=item.name if item else "")
            except OSError:
                self.set_status("не удалось сохранить фон", ok=False)
                return
            self._install(saved, kind)

        try:
            editor = crop_editor.CropEditor(
                self.root, Path(path), title, size, (item and item.look) or module.look(),
                "menu" if kind == "menu" else "scoreboard", apply, scale=SCALE, font=self._sans, box=box,
            )
        except (OSError, ValueError, Image.DecompressionBombError):
            self.set_status("не удалось открыть картинку", ok=False)

    def _crop_tab_bg(self, path: str, box=None, item=None) -> None:
        self._crop(path, "tab", "Фон таблицы (Tab)", (826, 906), box, item)

    def _crop_menu_bg(self, path: str, box=None, item=None) -> None:
        if Path(path).suffix.lower() in menu_background.IMAGE_TYPES:
            self._crop(path, "menu", "Фон главного меню", menu_background.SIZE, box, item)
            return
        try:  # video: goes in as is, centred
            saved = library.add("menu", Path(path))
        except OSError:
            self.set_status("не удалось прочитать файл", ok=False)
            return
        self._install(saved, "menu")

    def _pick_menu_bg(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.root, title="Фон главного меню",
            filetypes=[("Картинки и видео", "*.png *.jpg *.jpeg *.webp *.bmp *.gif *.mp4 *.webm *.mov *.mkv *.avi"),
                       ("Все файлы", "*.*")],
        )
        if path:
            self._crop_menu_bg(path)

    def _pick_grid_file(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.root, title="Файл сетки героев (hero_grid_config.json)",
            filetypes=[("Сетка героев", "*.json"), ("Все файлы", "*.*")],
        )
        if path:
            self._on_add_grid(path)

    def _on_drop_files(self, files) -> None:
        for raw in files or []:
            if isinstance(raw, bytes):
                for enc in ("utf-8", "mbcs", "cp1251"):
                    try:
                        raw = raw.decode(enc)
                        break
                    except UnicodeDecodeError:
                        continue
                else:
                    continue
            path = Path(str(raw))
            if path.is_file():
                if path.suffix.lower() == ".json":
                    self._on_add_grid(str(path))
                elif path.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
                    crop = self._crop_menu_bg if self._tab_index == 2 else self._crop_tab_bg
                    self.root.after(50, crop, str(path))
                elif path.suffix.lower() in (".gif", ".mp4", ".webm", ".mov", ".mkv", ".avi"):
                    self.root.after(50, self._crop_menu_bg, str(path))
                else:
                    self._on_pick_autoexec(str(path))
                return
        self.set_status("перетащи .cfg, сетку .json или картинку", ok=False)

    def _toggle_autostart(self) -> None:
        self.set_autostart(not self._autostart)
        self._on_toggle_autostart(self._autostart)

    # ---- API used by main --------------------------------------------------

    def set_update(self, latest: str | None) -> None:
        """Show the update arrow (with the new version in its hint) or hide it."""
        btn = self._update_btn
        if btn is None:
            return
        if latest:
            self._update_tip._text = f"Доступно обновление {latest}: нажмите, чтобы установить"
            if not btn.winfo_ismapped():
                btn.pack(side="right")
                self._pulse_update()
        else:
            btn.pack_forget()

    def _pulse_update(self) -> None:
        btn = self._update_btn
        if btn is None or not btn.winfo_ismapped():
            return
        self._update_pulse = (self._update_pulse + 1) % 2
        btn.configure(fg=ACCENT if self._update_pulse else "#6a58b0")
        btn.after(900, self._pulse_update)

    def set_account(self, name: str, account_id: str = "") -> None:
        self._account_card.set(name, LAMP_ONLINE if account_id else LAMP_OFF)

    def set_master(self, name: str = "") -> None:
        self._master_card.set(name or "не выбран", ACCENT if name else LAMP_OFF)

    def set_idle(self, text: str) -> None:
        """What the status line says when nothing else is going on (update check result)."""
        self._idle_text = text
        if not self._status_text:
            self.set_status("")

    def set_status(self, text: str, ok: bool = True) -> None:
        self._status_text = text
        self.status_var.set(text or getattr(self, "_idle_text", ""))
        self._status.configure(fg=TEXT_MUTED_SM if ok else DANGER)

    def set_auto(self, enabled: bool) -> None:
        self._auto = enabled
        self._toggle.set(enabled)
        self._logo_label.configure(image=self._logo_on if enabled else self._logo_off)

    def set_autostart(self, enabled: bool) -> None:
        self._autostart = enabled
        self._autostart_toggle.set(enabled)

    def set_launch_options(self, text: str) -> None:
        self._launch_card.set(text)

    def set_grids(self, names: list[str], selected: str) -> None:
        self._carousel._cache.pop("", None)
        self._carousel.set(names, selected)

    def set_tab_bg(self, name: str) -> None:
        self._galleries["tab"].refresh(bool(name) and tab_background.has_image())

    def set_menu_bg(self, name: str) -> None:
        self._galleries["menu"].refresh(bool(name) and menu_background.current() is not None)

    def set_autoexec(self, name: str) -> None:
        self._autoexec_card.set(name)

    def show(self) -> None:
        self.root.deiconify()
        hide_from_taskbar(self.root)
        self.root.lift()
        self.root.focus_force()
        try:
            self.root.attributes("-topmost", True)
            self.root.after(120, lambda: self.root.attributes("-topmost", False))
        except tk.TclError:
            pass

    def hide(self) -> None:
        self.root.withdraw()

    def run(self) -> None:
        self.root.mainloop()

    def after(self, ms: int, cb: Callable[[], None]) -> None:
        self.root.after(ms, cb)

    def destroy(self) -> None:
        try:
            self.root.destroy()
        except tk.TclError:
            pass
