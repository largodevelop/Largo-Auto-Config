"""Own background of the Dota main menu: a still picture or a looping video.

Both ways override the "background manager" of the dashboard in our own VPK (see tab_background):
its stylesheet hides the stock 3D scenes and, for a picture, draws our texture; for a video its
layout also gets a Movie panel that plays our .webm.
"""

from __future__ import annotations

import os
import re
import shutil
import struct
import subprocess
import zlib
from pathlib import Path

from PIL import Image, ImageEnhance, ImageOps

import tab_background as vpk
from paths import PROFILES_DIR

IMAGE_PATH = PROFILES_DIR / "menu_background.png"
VIDEO_PATH = PROFILES_DIR / "menu_background.webm"
VPK_NAME = "pak78_dir.vpk"
MARKER_NAME = "largo_menu_background"

IMAGE_TYPES = (".png", ".jpg", ".jpeg", ".bmp", ".webp")
VIDEO_TYPES = (".webm", ".mp4", ".gif", ".mov", ".mkv", ".avi")
MAX_VIDEO_BYTES = 19 * 1024 * 1024  # bigger videos are reported to give a black menu
SIZE = (1920, 1080)
BRIGHTNESS = 0.75

_LAYOUT = ("panorama/layout", "dashboard_background_manager", "vxml_c")
_STYLE = ("panorama/styles", "dashboard_background_manager", "vcss_c")
_TEXTURE = ("panorama/images/largo", "menu_bg_png", "vtex_c")
_VIDEO = ("panorama/videos", "largo_menu", "webm")


# ---- picked file ---------------------------------------------------------


def current() -> Path | None:
    return next((p for p in (VIDEO_PATH, IMAGE_PATH) if p.is_file()), None)


def _convert(source: Path, target: Path) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise ValueError("без ffmpeg на этом ПК анимацию можно ставить только файлом .webm")
    width, height = SIZE
    for bitrate, seconds in (("4M", 30), ("2M", 30), ("2M", 15)):
        subprocess.run(
            [
                ffmpeg, "-y", "-i", str(source), "-t", str(seconds), "-an",
                "-vf", f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},fps=30",
                "-c:v", "libvpx-vp9", "-pix_fmt", "yuv420p", "-b:v", bitrate,
                "-deadline", "good", "-cpu-used", "4", "-row-mt", "1", str(target),
            ],
            check=True,
            capture_output=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if target.stat().st_size <= MAX_VIDEO_BYTES:
            return
    raise ValueError("видео слишком тяжёлое, возьми покороче")


def store(source: Path, box: tuple[int, int, int, int] | None = None) -> None:
    """Keep our own copy of the picked picture or video (converting the video if needed)."""
    kind = source.suffix.lower()
    PROFILES_DIR.mkdir(parents=True, exist_ok=True)
    if kind in IMAGE_TYPES:
        with Image.open(source) as img:
            picture = ImageOps.exif_transpose(img).convert("RGB")
        if box:
            picture = picture.crop(box)
        picture = ImageOps.fit(picture, SIZE, Image.Resampling.LANCZOS)
        picture.save(IMAGE_PATH)
        VIDEO_PATH.unlink(missing_ok=True)
        return
    if kind not in VIDEO_TYPES:
        raise ValueError("нужна картинка или видео (png, jpg, gif, mp4, webm)")
    tmp = VIDEO_PATH.with_name("menu_background.tmp.webm")
    try:
        if kind == ".webm" and source.stat().st_size <= MAX_VIDEO_BYTES:
            shutil.copyfile(source, tmp)
        else:
            _convert(source, tmp)
        os.replace(tmp, VIDEO_PATH)
    finally:
        tmp.unlink(missing_ok=True)
    IMAGE_PATH.unlink(missing_ok=True)


# ---- compiled resources --------------------------------------------------


def _blocks(data: bytes) -> list[tuple[bytes, int, int]]:
    _size, _hv, _ver, first, count = struct.unpack_from("<IHHII", data, 0)
    found = []
    for i in range(count):
        entry = 8 + first + i * 12
        offset, length = struct.unpack_from("<II", data, entry + 4)
        found.append((data[entry : entry + 4], entry + 4 + offset, length))
    return found


def _resource(original: bytes, blocks: list[tuple[bytes, bytes]]) -> bytes:
    """Compiled resource with the same header version and the given blocks."""
    out = bytearray(16 + 12 * len(blocks))
    entries = []
    for tag, body in blocks:
        out += b"\0" * (-len(out) % 16)
        entries.append((tag, len(out), len(body)))
        out += body
    _size, header_version, version = struct.unpack_from("<IHH", original, 0)
    struct.pack_into("<IHHII", out, 0, len(out), header_version, version, 8, len(blocks))
    for i, (tag, offset, length) in enumerate(entries):
        entry = 16 + i * 12
        struct.pack_into("<4sII", out, entry, tag, offset - (entry + 4), length)
    return bytes(out)


def _same_crc(body: bytes, wanted: int) -> bytes:
    """body + a CSS comment chosen so that the CRC32 equals `wanted` (the file header stores it)."""
    text = bytearray(body + b"/*" + b"@" * 48 + b"*/")
    start = len(body) + 2
    base = zlib.crc32(text)
    basis: dict[int, tuple[int, int]] = {}  # highest bit -> (crc change, positions to flip)
    for i in range(48):
        text[start + i] ^= 1  # "@" <-> "A"
        change, used = zlib.crc32(text) ^ base, 1 << i
        text[start + i] ^= 1
        while change:
            top = change.bit_length() - 1
            if top not in basis:
                basis[top] = (change, used)
                break
            change ^= basis[top][0]
            used ^= basis[top][1]
    need, flips = base ^ wanted, 0
    while need:
        change, used = basis[need.bit_length() - 1]
        need ^= change
        flips ^= used
    for i in range(48):
        if flips >> i & 1:
            text[start + i] ^= 1
    return bytes(text)


def build_style(original: bytes, picture: bool) -> bytes:
    """Stock stylesheet with our rules, same length and checksum, so nothing else has to move."""
    data_offset, length = next((o, n) for tag, o, n in _blocks(original) if tag == b"DATA")
    old = original[data_offset : data_offset + length]
    names = struct.unpack_from("<H", old, 4)[0]
    if names:
        raise ValueError("Valve изменили меню, нужно обновить приложение")
    image = f'background-image: url("s2r://{_TEXTURE[0]}/{_TEXTURE[1]}.vtex");' if picture else ""
    css = (
        "DOTADashboardBackgroundManager{width: 100%;height: 100%;background-color: black;"
        f"{image}background-size: cover;background-position: 50% 50%;}}"
        ".DashboardBackground{width: 100%;height: 100%;visibility: collapse;}"
        "#LargoMenuMovie{width: 100%;height: 100%;}"
        "DOTADashboard.PlayTabVisible DOTADashboardBackgroundManager,"
        "DOTADashboard.PopupBackgroundBlur DOTADashboardBackgroundManager{blur: gaussian( 5 );saturation: 0.25;}"
    ).encode()
    room = length - 6 - 52  # 52 = the checksum comment
    if len(css) > room:
        raise ValueError("Valve изменили меню, нужно обновить приложение")
    body = _same_crc(css.ljust(room), zlib.crc32(old[6:]))
    return original[: data_offset + 6] + body + original[data_offset + length :]


# Tabs that paint their own backdrop over the menu background: (stylesheet, rule to switch off).
_PAGE_BACKDROPS = (
    ("panorama/styles", "dashboard_page_profile", "#UserProfileBackground,#UserProfileBackgroundFrosted"),
    ("panorama/styles", "dashboard_page_profile_battle_stats", "#GenericBackground"),
    # the profile showcase has its own backdrop, also put behind the history and stats pages
    ("panorama/styles", "dashboard_page_profile_stats_shared", "#ShowcaseBackgroundContainer"),
    ("panorama/styles/showcase", "showcase_contents", "DOTAShowcaseContents #ShowcaseBackground"),
)


def hide_rule(original: bytes, selector: str) -> bytes | None:
    """Stylesheet with one rule collapsing its panel. None if the game's rule is gone.

    Only that rule (with the rules for the same panel right after it, useless once it is collapsed)
    is rewritten, keeping length and CRC32, so neither the checksum of the file nor the resource
    names listed before the CSS are affected.
    """
    panel = re.escape(selector.split()[-1].encode())
    following = rb"(?:[^{}]*" + panel + rb"[^{}]*\{[^{}]*\})*"
    found = re.search(rb"(?<![^};])" + re.escape(selector.encode()) + rb"\{[^{}]*\}" + following, original)
    if not found:
        return None
    rule = selector.encode() + b"{visibility: collapse;}"
    room = len(found[0]) - 52  # the checksum comment
    if len(rule) > room:
        return None
    return original[: found.start()] + _same_crc(rule.ljust(room), zlib.crc32(found[0])) + original[found.end() :]


def _node(kind: str, name: str | None = None, child: dict | None = None, children: list | None = None) -> dict:
    node: dict = {"eType": kind}
    if name is not None:
        node["name"] = name
    if child is not None:
        node["child"] = child
    if children is not None:
        node["vecChildren"] = children
    return node


def kv3(value: dict) -> bytes:
    """Binary KeyValues3, the old uncompressed "VKV\\x03" form (strings, arrays and objects only)."""
    strings: dict[str, int] = {}
    tree = bytearray()

    def index(text: str) -> int:
        return strings.setdefault(text, len(strings))

    def write(item) -> None:
        if isinstance(item, str):
            tree.extend(struct.pack("<Bi", 6, index(item)))
        elif isinstance(item, list):
            tree.extend(struct.pack("<Bi", 8, len(item)))
            for part in item:
                write(part)
        else:
            tree.extend(struct.pack("<Bi", 9, len(item)))
            for key, part in item.items():
                tree.extend(struct.pack("<i", index(key)))
                write(part)

    write(value)
    out = bytearray(b"VKV\x03")
    out += bytes.fromhex("0005861bd8f7c140ad8275a48267e714")  # encoding: uncompressed
    out += bytes.fromhex("7c161274e9069846aff2e63eb59037e7")  # format: generic
    out += struct.pack("<i", len(strings))
    for text in strings:
        out += text.encode() + b"\0"
    return bytes(out + tree + b"\xff\xff\xff\xff")


def build_layout(original: bytes) -> bytes:
    """The background manager with a looping video inside."""

    def include(path: str) -> dict:
        return _node("INCLUDE", child=_node("REFERENCE_COMPILED", path))

    attributes = {
        "id": "LargoMenuMovie",
        "src": f"s2r://{_VIDEO[0]}/{_VIDEO[1]}.{_VIDEO[2]}",
        "autoplay": "onload",
        "repeat": "true",
        "controls": "none",
        "hittest": "false",
    }
    movie = _node(
        "PANEL",
        "Movie",
        children=[
            _node("PANEL_ATTRIBUTE", key, child=_node("PANEL_ATTRIBUTE_VALUE", value))
            for key, value in attributes.items()
        ],
    )
    root = _node(
        "ROOT",
        children=[
            _node(
                "STYLES",
                children=[
                    include("panorama/styles/dotastyles.vcss"),
                    include("panorama/styles/dashboard_background_manager.vcss"),
                ],
            ),
            _node("PANEL", "DOTADashboardBackgroundManager", children=[movie]),
        ],
    )
    blocks = [
        (tag, kv3({"m_AST": {"m_pRoot": root}}) if tag == b"LaCo" else original[offset : offset + length])
        for tag, offset, length in _blocks(original)
    ]
    if not any(tag == b"LaCo" for tag, _ in blocks):
        raise ValueError("Valve изменили меню, нужно обновить приложение")
    return _resource(original, blocks)


LOOK_PATH = PROFILES_DIR / "menu_look.json"


def look() -> dict[str, int]:
    return vpk.load_look(LOOK_PATH, round((1 - BRIGHTNESS) * 100))


def build_texture(template: bytes, picture: Image.Image, dim: int = 25) -> bytes:
    """Uncompressed texture of our size, using the header of the scoreboard one."""
    header_size = vpk._texture_layout(template)[0]
    data_offset = next(o for tag, o, _n in _blocks(template) if tag == b"DATA")
    header = bytearray(template[:header_size])
    struct.pack_into("<HH", header, data_offset + 20, *SIZE)
    art = ImageOps.fit(picture.convert("RGB"), SIZE, Image.Resampling.LANCZOS)
    art = ImageEnhance.Brightness(art).enhance(1 - dim / 100).convert("RGBA")
    return bytes(header) + art.tobytes("raw", "BGRA")


# ---- install -------------------------------------------------------------


def build_package(dota_root: Path) -> bytes:
    pak = dota_root / "game" / "dota" / "pak01_dir.vpk"
    source = current()
    picture = source == IMAGE_PATH
    files = [
        (" ", MARKER_NAME, "txt", b"Largo Auto Config"),
        (*_STYLE, build_style(vpk.read_from_vpk(pak, *_STYLE), picture)),
    ]
    if picture:
        template = vpk.read_from_vpk(pak, vpk.TEXTURE_DIR, vpk.TEXTURE_NAME, vpk.TEXTURE_EXT)
        with Image.open(source) as img:
            files.append((*_TEXTURE, build_texture(template, img, look()["dim"])))
    else:
        files.append((*_LAYOUT, build_layout(vpk.read_from_vpk(pak, *_LAYOUT))))
        files.append((*_VIDEO, source.read_bytes()))
    for folder, name, selector in _PAGE_BACKDROPS:
        try:
            style = hide_rule(vpk.read_from_vpk(pak, folder, name, _STYLE[2]), selector)
        except ValueError:
            style = None
        if style:  # a patch may rename a page: the main background must still be installed
            files.append((folder, name, _STYLE[2], style))
    return vpk.build_vpk(files)


def apply(dota_root: Path, launch_options: str = "") -> tuple[bool, str]:
    """Returns (changed, warning), like tab_background.apply."""
    folder, warning = vpk.mod_folder(dota_root, launch_options, "фон меню")
    changed = vpk.write_package(folder / VPK_NAME, MARKER_NAME, build_package(dota_root))
    return changed, warning


def remove(dota_root: Path | None) -> None:
    vpk.remove_packages(dota_root, VPK_NAME, MARKER_NAME)
    IMAGE_PATH.unlink(missing_ok=True)
    VIDEO_PATH.unlink(missing_ok=True)
