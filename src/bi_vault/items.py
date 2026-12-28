"""What the vault can keep: a list of items, each made of one or more folders."""
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath


class ItemsError(Exception):
    """The items file is unusable."""


@dataclass(frozen=True)
class Item:
    id: str
    label: str
    default: bool
    paths: tuple[str, ...]
    # File name patterns, inside those folders, that the image keeps up to date.
    presets: tuple[str, ...] = ()
    # Commands that make running programs notice that the folders were swapped.
    reload: tuple[str, ...] = ()


def _check_path(path: str) -> None:
    in_home = path.startswith("~/")
    parts = PurePosixPath(path[2:] if in_home else path).parts
    if not (in_home or path.startswith("/")) or ".." in parts or len(parts) < (1 if in_home else 2):
        raise ItemsError(f"unsafe path in items file: {path!r}")


def _overlaps(a: str, b: str) -> bool:
    return PurePosixPath(a).is_relative_to(b) or PurePosixPath(b).is_relative_to(a)


def load_items(path: Path) -> list[Item]:
    try:
        raw = tomllib.loads(path.read_text())["item"]
        items = [Item(r["id"], r["label"], bool(r["default"]), tuple(r["paths"]), tuple(r.get("presets", ())),
                      tuple(r.get("reload", ())))
                 for r in raw]
    except (OSError, tomllib.TOMLDecodeError, KeyError, TypeError) as error:
        raise ItemsError(f"cannot read {path}: {error}") from error

    seen_ids: set[str] = set()
    seen_paths: list[str] = []
    for item in items:
        if not re.fullmatch(r"[a-z][a-z0-9-]*", item.id):
            raise ItemsError(f"bad item id: {item.id!r}")
        if item.id in seen_ids:
            raise ItemsError(f"duplicate item id: {item.id!r}")
        seen_ids.add(item.id)
        for p in item.paths:
            _check_path(p)
            for other in seen_paths:
                if _overlaps(p, other):
                    raise ItemsError(f"two items claim the same folder: {other} and {p}")
            seen_paths.append(p)
    return items
