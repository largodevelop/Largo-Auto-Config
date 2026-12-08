"""Every background the player has added, so they can be swapped without looking for files again.

profiles/backgrounds/<kind>/<id>/ holds a copy of the file and item.json (name, crop box,
darkening, transparency); kind is "tab" or "menu".
"""

from __future__ import annotations

import json
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

from paths import PROFILES_DIR

ROOT = PROFILES_DIR / "backgrounds"


@dataclass
class Item:
    key: str
    name: str
    file: Path
    box: tuple[int, int, int, int] | None
    look: dict[str, int] | None


def get(kind: str, key: str) -> Item | None:
    folder = ROOT / kind / key
    try:
        data = json.loads((folder / "item.json").read_text(encoding="utf-8"))
        file = folder / data["file"]
        box = tuple(data["box"]) if data.get("box") else None
        return Item(key, str(data["name"]), file, box, data.get("look")) if file.is_file() else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def keys(kind: str) -> list[str]:
    """Oldest first."""
    folder = ROOT / kind
    found = sorted(p.name for p in folder.iterdir() if p.is_dir()) if folder.is_dir() else []
    return [k for k in found if get(kind, k)]


def _write(kind: str, item: Item) -> None:
    data = {"name": item.name, "file": item.file.name, "box": item.box, "look": item.look}
    (ROOT / kind / item.key / "item.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def add(kind: str, source: Path, box=None, look=None, name: str = "") -> Item:
    """Add a file; a file that is already in the library only gets the new settings."""
    content = source.read_bytes()
    for key in keys(kind):
        item = get(kind, key)
        if item.file.stat().st_size == len(content) and item.file.read_bytes() == content:
            item.box, item.look = box, look
            _write(kind, item)
            return item
    key = f"{time.time_ns():020d}"
    folder = ROOT / kind / key
    folder.mkdir(parents=True)
    file = folder / f"source{source.suffix.lower()}"
    file.write_bytes(content)
    item = Item(key, name or source.stem, file, box, look)
    _write(kind, item)
    return item


def delete(kind: str, key: str) -> None:
    shutil.rmtree(ROOT / kind / key, ignore_errors=True)


def selected(kind: str) -> str:
    try:
        return (ROOT / kind / "selected.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def select(kind: str, key: str) -> None:
    (ROOT / kind).mkdir(parents=True, exist_ok=True)
    (ROOT / kind / "selected.txt").write_text(key, encoding="utf-8")
