"""Work out which vault folder appears where."""
from dataclasses import dataclass
from pathlib import Path

from .items import Item


@dataclass(frozen=True)
class Mount:
    item: str
    source: Path
    target: Path
    user_owned: bool


def plan_mounts(items: list[Item], enabled: dict[str, bool], vault: Path, home: Path) -> list[Mount]:
    return [
        Mount(
            item.id,
            vault / "items" / item.id / str(index),
            home / path[2:] if path.startswith("~/") else Path(path),
            user_owned=path.startswith("~/"),
        )
        for item in items if enabled.get(item.id)
        for index, path in enumerate(item.paths)
    ]
