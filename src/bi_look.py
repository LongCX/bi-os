"""The colours that the user has chosen in KDE's settings, for windows that KDE does not reach.

OpenSnitch and the windows beside it use Qt 5, which has no part of Plasma here.
"""
import configparser
import os
from pathlib import Path

SCHEMES = Path("/usr/share/color-schemes")
START = "BreezeLight"  # what KDE starts with


def _read(file: Path) -> configparser.ConfigParser:
    found = configparser.ConfigParser(interpolation=None, strict=False, default_section="-")
    found.optionxform = str
    try:
        found.read(file, encoding="utf-8")
    except (OSError, ValueError, configparser.Error):
        pass
    return found


class Look:
    def __init__(self, config: Path | None = None, schemes: Path = SCHEMES):
        config = config or Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        # The user's own choice, then what belongs to the look as a whole
        self._files = [_read(config / "kdeglobals"), _read(config / "kdedefaults/kdeglobals")]
        name = self._first("General", "ColorScheme") or START
        scheme = schemes / f"{name}.colors"
        self._files += [_read(scheme if "/" not in name and scheme.is_file() else schemes / f"{START}.colors")]

    def _first(self, group: str, key: str) -> str | None:
        return next((f[group][key] for f in self._files if f.has_option(group, key)), None)

    def colour(self, group: str, key: str) -> tuple[int, int, int]:
        """For instance ("Window", "BackgroundNormal")."""
        try:
            red, green, blue = (int(part) for part in self._first(f"Colors:{group}", key).split(",")[:3])
            return red, green, blue
        except (AttributeError, ValueError):
            return (35, 38, 41) if key.startswith("Foreground") else (239, 240, 241)

    def icons(self) -> str:
        return self._first("Icons", "Theme") or "breeze"
