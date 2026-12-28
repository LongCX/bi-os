"""Fetch the public lists and keep the newest ones in use.

Whole lists are fetched, the same for everyone, so nobody learns which sites the
user looks at. New lists take over only when they look like the old ones; whatever
goes wrong, the firewall keeps what it had.
"""
import csv
import gzip
import io
import json
import os
import shutil
import sys
import tarfile
import time
import urllib.error
import urllib.request
import zipfile
from datetime import date
from pathlib import Path

from . import data, mode

IMAGE = Path("/usr/share/bi-os/firewall")
KEPT = Path("/var/lib/bi-firewall")
LINK = Path("/run/bi-firewall")
WEEK = 7
LARGEST = 300 * 1024**2
RADAR = "https://raw.githubusercontent.com/duckduckgo/tracker-radar/main/build-data/generated/entity_map.json"
SOURCES = {
    "suffixes": "https://publicsuffix.org/list/public_suffix_list.dat",
    "ranking": "https://tranco-list.eu/top-1m.csv.zip",
    "networks": "https://iptoasn.com/data/ip2asn-combined.tsv.gz",
    "categories": "https://dsi.ut-capitole.fr/blacklists/download/blacklists.tar.gz",
    "owners": RADAR,
    "trackers": "https://staticcdn.duckduckgo.com/trackerblocking/v6/current/extension-tds.json",
}
# The names of the categories in the list of the Université Toulouse Capitole -> ours.
CATEGORIES = {
    "phishing": "harmful", "malware": "harmful", "cryptojacking": "mining", "stalkerware": "stalkerware", "adult": "adult", "gambling": "gambling",
    "warez": "piracy", "redirector": "proxy", "vpn": "proxy", "residential-proxies": "proxy", "dynamic-dns": "dynamic", "hacking": "hacking",
    "filehosting": "files", "shortener": "shortener", "press": "news", "shopping": "shopping", "bank": "bank", "financial": "finance",
    "games": "games", "audio-video": "video", "radio": "music", "social_networks": "social", "chat": "chat", "webmail": "mail", "forums": "forum",
    "blog": "blog", "sports": "sports", "jobsearch": "jobs", "translation": "translation", "ai": "ai", "update": "updates", "download": "downloads",
    "bitcoin": "crypto", "dating": "dating", "cooking": "cooking", "webhosting": "hosting",
}


def fetch(url: str, pause: float = 10) -> bytes:
    """Some of these come from far away, slowly. Go on where a broken line has left off, as long as anything arrives."""
    got, fruitless = b"", 0
    while True:
        before = len(got)
        ask = {"User-Agent": "bi-os", **({"Range": f"bytes={before}-"} if before else {})}
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=ask), timeout=120) as answer:
                if before and answer.status != 206:
                    got, before = b"", 0  # it sends all of it again
                size = before + int(answer.headers["Content-Length"]) if answer.headers["Content-Length"] else None
                while part := answer.read1(1024**2):
                    got += part
                    if len(got) > LARGEST:
                        raise ValueError(f"{url} is far larger than it should be")
            if size is None or len(got) >= size:
                return got
            error: OSError = ConnectionError(f"{url} broke off after {len(got)} of {size} bytes")
        except OSError as problem:  # urllib's errors are of this kind too
            if isinstance(problem, urllib.error.HTTPError) and problem.code < 500:
                raise
            error = problem
        fruitless = 0 if len(got) > before else fruitless + 1
        if fruitless == 4:
            raise error
        time.sleep(pause)


def _categories(archive: bytes, visited: set[str]) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:  # read in memory; nothing is unpacked to disk
        for member in tar:
            parts = member.name.split("/")
            if parts[-1] == "domains" and member.isfile() and (ours := CATEGORIES.get(parts[-2])):
                names = (line.decode("ascii", "ignore").strip() for line in tar.extractfile(member))
                # There are millions of adult sites; the ones that nobody visits can go.
                found.setdefault(ours, []).extend(n for n in names if n and (ours != "adult" or n in visited))
    return found


def make(into: Path, get=fetch, own: Path = IMAGE / "own.json") -> None:
    ours = json.loads(own.read_text())
    ranking = [row[1] for row in csv.reader(io.TextIOWrapper(zipfile.ZipFile(io.BytesIO(get(SOURCES["ranking"]))).open("top-1m.csv"), "ascii"))]
    rows = (line.split("\t") for line in gzip.decompress(get(SOURCES["networks"])).decode().splitlines())
    networks = [(first, last, name, country) for first, last, number, country, name in rows if number != "0"]
    owners = json.loads(get(SOURCES["owners"]))
    trackers = {name for name, t in json.loads(get(SOURCES["trackers"]))["trackers"].items() if t.get("default") == "block"}
    categories = _categories(get(SOURCES["categories"]), set(ranking))
    suffixes = get(SOURCES["suffixes"]).decode()
    data.check_sizes({"ranking": len(ranking), "networks": len(networks), "owners": len(owners), "suffixes": len(suffixes.splitlines()),
                      "harmful": len(categories.get("harmful", ()))})
    data.build(into, suffixes=suffixes, owners=owners, trackers=trackers, categories=categories, ranking=ranking, networks=networks,
               extra=ours["categories"], trust=ours["trusted"], distrust=ours["not_trusted"])
    (into / "built").write_text(date.today().isoformat())


def _built(folder: Path) -> str:
    try:
        if (folder / "rules").read_text().strip() != str(data.RULES):
            return ""  # kept by the vault from an older image, which trusted more
        return (folder / "built").read_text().strip() if (folder / "sites.db").exists() else ""
    except OSError:
        return ""


def _newest(image: Path, kept: Path) -> Path:
    return max([*(kept.iterdir() if kept.is_dir() else ()), kept, image], key=_built)  # of equals, the first


def select(image: Path = IMAGE, kept: Path = KEPT, link: Path = LINK) -> Path:
    newest = _newest(image, kept)
    link.parent.mkdir(parents=True, exist_ok=True)
    part = link.with_name(link.name + ".part")
    part.unlink(missing_ok=True)
    part.symlink_to(newest)
    part.rename(link)
    return newest


def _trusted(folder: Path) -> int:
    return (folder / "trusted/domains.txt").read_text().count("\n0.0.0.0 ") + 1


def refresh(image: Path = IMAGE, kept: Path = KEPT, link: Path = LINK, *, make=make, today: str = "", keeps: bool = True, force: bool = False) -> str:
    now = select(image, kept, link)
    today = today or date.today().isoformat()
    if not force:
        if not keeps:
            return "not kept"  # a session that forgets would fetch 55 MB each time
        if (date.fromisoformat(today) - date.fromisoformat(_built(now))).days < WEEK:
            return "fresh"
    part = kept / ".part"
    shutil.rmtree(part, ignore_errors=True)
    try:
        make(part)
        if not _trusted(now) / 2 < _trusted(part) < _trusted(now) * 2:
            raise data.BadData("the list of trusted sites changed beyond belief")
    except Exception as error:  # whatever it is: yesterday's lists are better than none
        print(f"keeping the lists of {_built(now)}: {error}", file=sys.stderr)
        shutil.rmtree(part, ignore_errors=True)
        return "failed"
    new = kept / _built(part)
    shutil.rmtree(new, ignore_errors=True)
    part.rename(new)
    select(image, kept, link)
    for old in kept.iterdir():
        if old != new:
            shutil.rmtree(old, ignore_errors=True)
    return "updated"


def main() -> int:
    if sys.argv[1:] == ["select"]:
        select()
        mode.renew()
        return 0
    if sys.argv[1:] not in ([], ["now"]):
        print("usage: bi-firewall-update [select|now]", file=sys.stderr)
        return 2
    live = "boot=casper" in Path("/proc/cmdline").read_text().split()
    KEPT.mkdir(parents=True, exist_ok=True)
    result = refresh(keeps=not live or os.path.ismount(KEPT), force=sys.argv[1:] == ["now"])
    print(result)
    return 1 if result == "failed" else 0
