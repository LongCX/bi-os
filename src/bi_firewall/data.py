"""Pack public lists about web sites into one small file, for looking things up offline.

Asking a service on the internet "who owns this?" would tell it where the user goes.
"""
import ipaddress
import shutil
import sqlite3
from collections import Counter
from pathlib import Path

RULES = 2  # of what is trusted, see tighten(). Lists that were sorted by older ones are not used any more.
POPULAR = 100_000  # that many of the most visited sites are worth trusting
DANGEROUS = ("harmful", "mining", "stalkerware")
# Nothing in these categories is trusted, however popular it is.
NOT_TRUSTED = {"harmful", "mining", "stalkerware", "adult", "gambling", "piracy", "proxy", "files", "dynamic", "hacking", "shortener"}
SMALLEST = {"ranking": 900_000, "networks": 300_000, "owners": 10_000, "suffixes": 5_000, "harmful": 50_000}


class BadData(Exception):
    """A list came out far too short; the download went wrong."""


def check_sizes(sizes: dict[str, int]) -> None:
    if short := {name: sizes[name] for name, least in SMALLEST.items() if sizes.get(name, least) < least}:
        raise BadData(f"these lists are far too short: {short}")


def read_suffixes(text: str) -> list[tuple[str, int]]:
    """The public suffix list: (rule, whether anyone can publish under it)."""
    found, private = [], 0
    for line in text.splitlines():
        if "BEGIN PRIVATE" in line:
            private = 1
        line = line.strip()
        if line and not line.startswith("//"):
            try:
                found.append((line.encode("idna").decode() if not line.isascii() and "*" not in line else line, private))
            except UnicodeError:
                pass
    return found


def readable(name: str) -> str:
    """'FPT-AS-AP The Corporation ...' -> 'The Corporation ...'"""
    first, _, rest = name.partition(" ")
    rest = rest.removeprefix("- ").strip()
    return rest if rest and first.upper() == first else name


def build(folder: Path, *, suffixes: str, owners: dict, trackers: set, categories: dict, ranking: list, networks, extra: dict, trust: list, distrust=()) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "sites.db").unlink(missing_ok=True)
    db = sqlite3.connect(folder / "sites.db")
    db.executescript("""
        PRAGMA journal_mode = OFF; PRAGMA page_size = 4096;
        CREATE TABLE suffix (rule TEXT PRIMARY KEY, private INT) WITHOUT ROWID;
        CREATE TABLE site (name TEXT PRIMARY KEY, owner TEXT, category TEXT, danger TEXT, known INT) WITHOUT ROWID;
        CREATE TABLE network (first BLOB PRIMARY KEY, last BLOB, owner INT, country TEXT) WITHOUT ROWID;
        CREATE TABLE holder (id INTEGER PRIMARY KEY, name TEXT UNIQUE);
    """)
    rules = read_suffixes(suffixes)
    db.executemany("INSERT OR IGNORE INTO suffix VALUES (?, ?)", rules)

    popular = {name: rank for rank, name in enumerate(ranking[:POPULAR])}
    sites: dict[str, dict] = {name: {} for name in popular}
    for owner in owners.values():
        for name in owner["properties"]:
            sites.setdefault(name, {})["owner"] = owner["displayName"]
    for category, names in categories.items():
        for name in names:
            sites.setdefault(name, {}).setdefault("category", category)
            if category in DANGEROUS:
                sites[name]["danger"] = category
    for name in trackers:
        sites.setdefault(name, {}).setdefault("danger", "tracker")
    for name, category in extra.items():
        sites.setdefault(name, {})["category"] = category
    for name in trust:
        sites.setdefault(name, {}).pop("danger", None)

    # amazonaws.com itself is Amazon's, but anyone can have a corner below it.
    shared = {rule.removeprefix("*.") for rule, private in rules if private}
    shared |= {parent for rule in shared for parent in _parents(rule)}
    trusted = {name for name in popular
               if name not in shared and "danger" not in sites[name] and sites[name].get("category") not in NOT_TRUSTED} | set(trust)
    db.executemany("INSERT INTO site VALUES (?, ?, ?, ?, ?)", (
        (name, s.get("owner"), s.get("category"), s.get("danger"), int(name in trusted or bool(s.get("owner")) and "danger" not in s))
        for name, s in sites.items()))

    holders: dict[str, int] = {}
    last_row = None
    rows = []
    for first, last, owner, country in networks:
        first, last = ipaddress.ip_address(first), ipaddress.ip_address(last)
        holder = holders.setdefault(readable(owner), len(holders) + 1)
        if last_row and last_row[2:] == [holder, country] and first.version == last_row[1].version and int(last_row[1]) + 1 == int(first):
            last_row[1] = last  # next to each other: one row will do
            continue
        last_row = [first, last, holder, country]
        rows.append(last_row)
    db.executemany("INSERT OR IGNORE INTO network VALUES (?, ?, ?, ?)", ((_key(a), _key(b), o, c) for a, b, o, c in rows))
    db.executemany("INSERT INTO holder VALUES (?, ?)", ((number, name) for name, number in holders.items()))
    db.commit()
    db.execute("VACUUM")
    db.close()

    shutil.rmtree(folder / "trusted", ignore_errors=True)
    (folder / "trusted").mkdir()
    _write_trusted(folder, trusted)
    return {"sites": len(sites), "trusted": tighten(folder, extra=extra, trust=trust, distrust=distrust), "networks": len(rows)}


def _write_trusted(folder: Path, names: set) -> None:
    (folder / "trusted/domains.txt").write_text(
        "# Sites that installed programs may reach in the normal mode of the firewall, subdomains included.\n"
        + "".join(f"0.0.0.0 {name}\n" for name in sorted(names)))


def tighten(folder: Path, *, extra: dict, trust: list, distrust=()) -> int:
    """Take away the trust in places from which trouble comes. Returns how many sites are left.

    A trusted name stands for everything below it. So a free web host, however popular, would let
    every trap through that somebody sets up there. Also corrects lists that were made earlier."""
    trusted = {line.split()[1] for line in (folder / "trusted/domains.txt").read_text().splitlines() if line.startswith("0.0.0.0 ")}
    db = sqlite3.connect(folder / "sites.db")
    db.executemany("INSERT INTO site (name, category, known) VALUES (?, ?, 0) ON CONFLICT (name) DO UPDATE SET category = excluded.category", extra.items())
    dangerous, doubtful = Counter(), Counter()
    for name, danger, category in db.execute("SELECT name, danger, category FROM site WHERE danger IS NOT NULL OR category IS NOT NULL"):
        if danger in DANGEROUS:
            dangerous.update(_parents(name))
        elif category in NOT_TRUSTED:
            doubtful.update(_parents(name))
    hosts = {name for name in trusted if dangerous[name] or doubtful[name] >= 10} - set(trust)
    unwanted = {name for name, in db.execute(f"SELECT name FROM site WHERE category IN ({','.join('?' * len(NOT_TRUSTED))})", sorted(NOT_TRUSTED))}
    # One bad corner may be an accident, several mean that anyone can have one there.
    db.executemany("INSERT OR IGNORE INTO suffix VALUES (?, 1)", [(name,) for name in sorted(hosts) if dangerous[name] + doubtful[name] >= 3])
    db.commit()
    db.close()
    trusted = trusted - hosts - unwanted - set(distrust) | set(trust)
    _write_trusted(folder, trusted)
    (folder / "rules").write_text(str(RULES))
    return len(trusted)


def _parents(name: str) -> list[str]:
    """github.io -> []; s3.amazonaws.com -> [amazonaws.com]"""
    labels = name.split(".")
    return [".".join(labels[i:]) for i in range(1, len(labels) - 1)]


def _key(address) -> bytes:
    """Sorts every IPv4 address before every IPv6 one."""
    return bytes([address.version]) + address.packed
