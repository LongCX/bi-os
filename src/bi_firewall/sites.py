"""Look up who is behind a name or an address, without asking anyone."""
import ipaddress
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from .data import _key

DATABASE = Path("/run/bi-firewall/sites.db")


@dataclass(frozen=True)
class Site:
    name: str
    owner: str | None = None
    category: str | None = None
    danger: str | None = None     # harmful, mining, stalkerware, tracker
    known: bool = False           # well known, or of a known owner
    shared_by: str | None = None  # anyone can publish below this name
    country: str | None = None
    local: bool = False


class Sites:
    def __init__(self, database: Path = DATABASE):
        self.db = sqlite3.connect(f"file:{database}?mode=ro&immutable=1", uri=True, check_same_thread=False)

    def _suffix(self, labels: list[str]) -> tuple[int, str | None]:
        """How many labels at the end belong to a registry, by the rules of publicsuffix.org,
        and the name that everyone shares when that registry is somebody's service."""
        best, shared = 1, None
        for count in range(1, len(labels) + 1):
            name = ".".join(labels[-count:])
            wild = ".".join(["*", *labels[-count + 1:]]) if count > 1 else ""
            if self.db.execute("SELECT 1 FROM suffix WHERE rule = ?", ("!" + name,)).fetchone():
                return count - 1, None
            for rule, private in self.db.execute("SELECT rule, private FROM suffix WHERE rule IN (?, ?)", (name, wild)):
                best, shared = count, rule.removeprefix("*.") if private else None
        return best, shared

    def host(self, host: str) -> Site:
        labels = host.lower().rstrip(".").split(".")
        count, shared = self._suffix(labels)
        name = ".".join(labels[-count - 1:])
        found: dict = {}
        # The most precise entry wins, field by field: evil.example.com before example.com.
        for start in range(len(labels) - 1):
            entry = ".".join(labels[start:])
            row = self.db.execute("SELECT owner, category, danger, known FROM site WHERE name = ?", (entry,)).fetchone()
            for field, value in zip(("owner", "category", "danger", "known"), row or ()):
                if value and not (shared and len(labels) - start <= count and field == "known"):
                    found.setdefault(field, value)
        return Site(name, found.get("owner"), found.get("category"), found.get("danger"), bool(found.get("known")) and not found.get("danger"),
                    shared)

    def address(self, address: str) -> Site:
        ip = ipaddress.ip_address(address)
        if ip.is_private or ip.is_link_local or ip.is_loopback or ip.is_multicast:
            return Site(address, local=True)
        row = self.db.execute("SELECT last, name, country FROM network JOIN holder ON holder.id = owner WHERE first <= ? "
                              "ORDER BY first DESC LIMIT 1", (_key(ip),)).fetchone()
        if row and _key(ip) <= row[0]:
            return Site(address, owner=row[1], country=row[2])
        return Site(address)

    def owned_by(self, owner: str) -> list[str]:
        return [row[0] for row in self.db.execute("SELECT name FROM site WHERE owner = ? ORDER BY name", (owner,))]
