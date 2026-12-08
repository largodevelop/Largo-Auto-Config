"""Own picture behind the in-game scoreboard (Tab).

The backdrop is one uncompressed texture inside game/dota/pak01. We take that file from the
player's install, swap its pixels and put it into a small VPK of our own in the language folder
(game/dota_russian etc.), which Dota loads over the base files. Original game files stay untouched.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import struct
import zlib
from pathlib import Path

from PIL import Image, ImageEnhance, ImageOps

from paths import PROFILES_DIR

IMAGE_PATH = PROFILES_DIR / "tab_background.png"
TEXTURE_DIR = "panorama/images/hud/reborn"
TEXTURE_NAME = "bg_scoreboard_psd"
TEXTURE_EXT = "vtex_c"
MARKER_NAME = "largo_tab_background"  # tells our VPK apart from other mods
VPK_NAME = "pak77_dir.vpk"
BRIGHTNESS = 0.6  # the picture is dimmed so nicknames and numbers stay readable

_SIGNATURE = 0x55AA1234
_IN_DIR = 0x7FFF
_BGRA8888 = 28


def _cstr(buf: bytes, pos: int) -> tuple[str, int]:
    end = buf.index(b"\0", pos)
    return buf[pos:end].decode("utf-8", "replace"), end + 1


def read_from_vpk(dir_vpk: Path, folder: str, name: str, ext: str) -> bytes:
    with open(dir_vpk, "rb") as f:
        signature, version, tree_size = struct.unpack("<III", f.read(12))
        if signature != _SIGNATURE or version not in (1, 2):
            raise ValueError("неизвестный формат архива игры")
        header = 12 if version == 1 else 28
        f.seek(header)
        tree = f.read(tree_size)
        pos = 0
        while True:
            cur_ext, pos = _cstr(tree, pos)
            if not cur_ext:
                break
            while True:
                cur_folder, pos = _cstr(tree, pos)
                if not cur_folder:
                    break
                while True:
                    cur_name, pos = _cstr(tree, pos)
                    if not cur_name:
                        break
                    _crc, preload, archive, offset, length, _end = struct.unpack_from("<IHHIIH", tree, pos)
                    pos += 18
                    head = tree[pos : pos + preload]
                    pos += preload
                    if (cur_ext, cur_folder, cur_name) != (ext, folder, name):
                        continue
                    if archive == _IN_DIR:
                        f.seek(header + tree_size + offset)
                        return head + f.read(length)
                    part = dir_vpk.with_name(dir_vpk.name.replace("_dir.vpk", f"_{archive:03d}.vpk"))
                    with open(part, "rb") as a:
                        a.seek(offset)
                        return head + a.read(length)
    raise ValueError("в файлах Dota не найдена подложка таблицы")


def _texture_layout(data: bytes) -> tuple[int, int, int]:
    """(header size, width, height) of an uncompressed BGRA .vtex_c."""
    header_size, _hv, _ver, block_offset, blocks = struct.unpack_from("<IHHII", data, 0)
    for i in range(blocks):
        entry = 8 + block_offset + i * 12
        if data[entry : entry + 4] != b"DATA":
            continue
        start = entry + 4 + struct.unpack_from("<I", data, entry + 4)[0]
        width, height, _depth, fmt, mips = struct.unpack_from("<HHHBB", data, start + 20)
        if fmt != _BGRA8888 or mips != 1 or len(data) != header_size + width * height * 4:
            break
        return header_size, width, height
    raise ValueError("Valve изменили формат подложки, нужно обновить приложение")


# Darkening and transparency chosen by the player, in percent.
LOOK_PATH = PROFILES_DIR / "tab_look.json"


def load_look(path: Path, dim: int) -> dict[str, int]:
    look = {"dim": dim, "clear": 0}
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        for key in look:
            look[key] = min(100, max(0, int(saved.get(key, look[key]))))
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return look


def save_look(path: Path, dim: int, clear: int = 0) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"dim": dim, "clear": clear}), encoding="utf-8")


def look() -> dict[str, int]:
    return load_look(LOOK_PATH, round((1 - BRIGHTNESS) * 100))


def build_texture(original: bytes, picture: Image.Image, dim: int = 40, clear: int = 0) -> bytes:
    """Original texture with our pixels; its transparency is kept, `clear` adds more."""
    header_size, width, height = _texture_layout(original)
    stock = Image.frombytes("RGBA", (width, height), original[header_size:], "raw", "BGRA")
    art = ImageOps.fit(picture.convert("RGB"), (width, height), Image.Resampling.LANCZOS)
    art = ImageEnhance.Brightness(art).enhance(1 - dim / 100).convert("RGBA")
    art.putalpha(stock.getchannel("A").point(lambda a: round(a * (100 - clear) / 100)))
    return original[:header_size] + art.tobytes("raw", "BGRA")


def build_vpk(files: list[tuple[str, str, str, bytes]]) -> bytes:
    """VPK v1 with all data inside the _dir file. files: (folder, name, ext, data)."""
    grouped: dict[str, dict[str, list[tuple[str, bytes]]]] = {}
    for folder, name, ext, data in files:
        grouped.setdefault(ext, {}).setdefault(folder, []).append((name, data))
    tree = bytearray()
    body = bytearray()
    for ext, folders in grouped.items():  # each extension and folder is listed once
        tree += f"{ext}\0".encode()
        for folder, entries in folders.items():
            tree += f"{folder}\0".encode()
            for name, data in entries:
                tree += f"{name}\0".encode()
                tree += struct.pack("<IHHIIH", zlib.crc32(data), 0, _IN_DIR, len(body), len(data), 0xFFFF)
                body += data
            tree += b"\0"  # end of names
        tree += b"\0"  # end of folders
    tree += b"\0"
    return struct.pack("<III", _SIGNATURE, 1, len(tree)) + bytes(tree) + bytes(body)


def _is_ours(path: Path, marker: str = MARKER_NAME) -> bool:
    try:
        with open(path, "rb") as f:
            return marker.encode() in f.read(512)
    except OSError:
        return False


# Dota mounts a mod folder only for these voice-over languages (there is none for English).
MOD_LANGUAGES = ("russian", "schinese", "koreana")
_NAMES = {"russian": "русскую", "schinese": "китайскую", "koreana": "корейскую"}


def _find(path: Path, pattern: str) -> str:
    try:
        found = re.search(pattern, path.read_text(encoding="utf-8", errors="ignore"))
    except OSError:
        return ""
    return found.group(1).lower() if found else ""


def voice_language(dota_root: Path, launch_options: str = "") -> str:
    """Language whose folder Dota will mount: -language, else the voice-over chosen in the game."""
    forced = re.search(r"(?:^|\s)-language\s+(\w+)", launch_options)
    if forced:
        return forced.group(1).lower()
    return _find(dota_root / "game" / "dota" / "cfg" / "boot.vcfg", r'"AudioLanguage"\s+"(\w+)"')


def installed_language(dota_root: Path) -> str:
    """A language folder that exists: the one to prepare while the voice-over is still English."""
    steam_choice = _find(dota_root.parents[1] / "appmanifest_570.acf", r'"language"\s+"(\w+)"')
    for language in (steam_choice, *MOD_LANGUAGES):
        if language in MOD_LANGUAGES and (dota_root / "game" / f"dota_{language}").is_dir():
            return language
    return ""


def store_image(source: Path, box: tuple[int, int, int, int] | None = None) -> None:
    with Image.open(source) as img:
        picture = ImageOps.exif_transpose(img).convert("RGB")
    if box:
        picture = picture.crop(box)
    picture.thumbnail((2048, 2048), Image.Resampling.LANCZOS)
    IMAGE_PATH.parent.mkdir(parents=True, exist_ok=True)
    picture.save(IMAGE_PATH)


def has_image() -> bool:
    return IMAGE_PATH.is_file()


def mod_folder(dota_root: Path, launch_options: str, what: str) -> tuple[Path, str]:
    """Language folder for our VPK, plus what to switch in Dota if it will not be loaded yet."""
    voice = voice_language(dota_root, launch_options)
    language = voice if voice in MOD_LANGUAGES else installed_language(dota_root)
    folder = dota_root / "game" / f"dota_{language}"
    if not language or not folder.is_dir():
        raise ValueError("нужна русская озвучка: выбери русский язык Dota в свойствах игры в Steam")
    warning = ""
    if language != voice:
        warning = f"{what} появится, если включить в Dota {_NAMES[language]} озвучку и перезапустить игру"
    return folder, warning


def write_package(target: Path, marker: str, package: bytes) -> bool:
    """Put our VPK in place, never over another mod's file. True if it changed."""
    if target.exists() and not _is_ours(target, marker):
        raise ValueError(f"{target.name} занят другим модом")
    if target.exists() and hashlib.sha1(target.read_bytes()).digest() == hashlib.sha1(package).digest():
        return False
    tmp = target.with_suffix(".largo-tmp")
    tmp.write_bytes(package)
    os.replace(tmp, target)
    return True


def remove_packages(dota_root: Path | None, name: str, marker: str) -> None:
    if dota_root:
        for target in (dota_root / "game").glob(f"dota_*/{name}"):
            if _is_ours(target, marker):
                target.unlink()


def apply(dota_root: Path, launch_options: str = "") -> tuple[bool, str]:
    """Write the VPK for the chosen picture. Returns (changed, warning)."""
    folder, warning = mod_folder(dota_root, launch_options, "фон таблицы")
    original = read_from_vpk(dota_root / "game" / "dota" / "pak01_dir.vpk", TEXTURE_DIR, TEXTURE_NAME, TEXTURE_EXT)
    with Image.open(IMAGE_PATH) as picture:
        texture = build_texture(original, picture, **look())
    package = build_vpk(
        [
            (" ", MARKER_NAME, "txt", b"Largo Auto Config"),
            (TEXTURE_DIR, TEXTURE_NAME, TEXTURE_EXT, texture),
        ]
    )
    return write_package(folder / VPK_NAME, MARKER_NAME, package), warning


def remove(dota_root: Path | None) -> None:
    """Forget the picture and delete our VPK from every language folder."""
    remove_packages(dota_root, VPK_NAME, MARKER_NAME)
    IMAGE_PATH.unlink(missing_ok=True)
