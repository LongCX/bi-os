"""Which items the user has switched on. Stored inside the vault itself."""
import json
import os
from pathlib import Path

from .items import Item

FILE = "enabled.json"


class StateError(Exception):
    """The saved choices cannot be read."""


def _read(vault: Path) -> dict[str, bool]:
    try:
        data = json.loads((vault / FILE).read_text())
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as error:
        raise StateError(f"the list of saved items is damaged: {error}") from error
    if not isinstance(data, dict) or not all(isinstance(v, bool) for v in data.values()):
        raise StateError("the list of saved items is damaged")
    return data


def load_enabled(vault: Path, items: list[Item]) -> dict[str, bool]:
    saved = _read(vault)
    return {item.id: saved.get(item.id, item.default) for item in items}


def save_enabled(vault: Path, enabled: dict[str, bool]) -> None:
    # Keep choices about items that only a newer image knows.
    merged = {**_read(vault), **enabled}
    temp = vault / f".{FILE}.tmp"
    with open(temp, "w") as f:
        json.dump(merged, f, indent=2, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.rename(temp, vault / FILE)
