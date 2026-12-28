"""The apps that are an icon until someone clicks it."""
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

SOURCE = re.compile(r"deb \[(arch=amd64 )?signed-by=/usr/share/keyrings/bi-[a-z]+\.gpg\] https://\S+( [\w.-]+)+")


class CatalogError(Exception):
    """The list of apps is unusable."""


@dataclass(frozen=True)
class App:
    id: str
    name: str
    entry: str                      # its menu entry, for the icon of our own windows about it
    about: str
    megabytes: int                  # to download
    installed: str                  # the file that shows it is there
    run: tuple[str, ...]
    packages: tuple[str, ...]
    note: str = ""                  # what the user should know before saying yes
    source: str = ""                # the maker's package repository
    ubuntu: bool = False            # needs packages from Ubuntu too
    github: str = ""                # or: the maker's GitHub project ...
    asset: str = ""                 # ... and how the name of the right file ends
    extension: str = ""             # browser extension that belongs to it
    groups: tuple[str, ...] = ()
    sockets: tuple[str, ...] = ()   # usable at once, without logging in again
    ram_folders: tuple[str, ...] = ()  # need a file system of their own on the live system
    after: tuple[tuple[str, ...], ...] = ()


def _tuples(value):
    return tuple(_tuples(v) for v in value) if isinstance(value, list) else value


def _check(app: App) -> None:
    problems = {
        "id": not re.fullmatch(r"[a-z][a-z0-9-]*", app.id),
        "packages": not app.packages or not all(re.fullmatch(r"[a-z0-9][a-z0-9.+-]+", p) for p in app.packages),
        "source": app.source and not SOURCE.fullmatch(app.source),
        "github": bool(app.github) != bool(app.asset) or app.github and not re.fullmatch(r"[\w-]+/[\w.-]+", app.github),
        "extension": app.extension and not re.fullmatch(r"[a-p]{32}", app.extension),
    }
    if wrong := [name for name, bad in problems.items() if bad]:
        raise CatalogError(f"{app.id!r}: bad {', '.join(wrong)}")


def load(path: Path) -> dict[str, App]:
    try:
        apps = [App(**{key: _tuples(value) for key, value in raw.items()}) for raw in tomllib.loads(path.read_text())["app"]]
    except (OSError, tomllib.TOMLDecodeError, KeyError, TypeError) as error:
        raise CatalogError(f"cannot read {path}: {error}") from error
    for app in apps:
        _check(app)
    return {app.id: app for app in apps}
