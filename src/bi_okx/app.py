"""OKX Wallet on request: checked before it runs, and kept apart from other browsing.

Nothing is installed until the user opens this. A stolen store account is the
danger that no signature shows: in December 2025 a malicious Trust Wallet update
came from the official store and was found out after two days. So versions younger
than a week are advised against, and no update happens by itself.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import NamedTuple

from . import package
from .package import BadPackage

EXTENSION = "mcohilncbfahbmgdjkbpemcciiolgcge"
STORE = ("https://clients2.google.com/service/update2/crx?response=updatecheck&os=linux&arch=x64&prodversion=149.0.0.0"
         f"&acceptformat=crx3&x=id%3D{EXTENSION}%26uc")
FILES = "https://clients2.googleusercontent.com/"
LARGEST = 200 * 1024**2
QUARANTINE = timedelta(days=7)
TITLE = "OKX Wallet"

INTRO = """OKX Wallet is not installed yet.

It will be downloaded from the Chrome Web Store and checked: that OKX and the store signed it, that nobody changed it, \
and which permissions it wants. It opens in a Brave window of its own, away from your other browsing.

Before you put money in it:
  - Never type your recovery phrase into a web page or a chat. No support worker needs it.
  - For more than pocket money, connect a hardware wallet.
  - These checks cannot prove that OKX itself made no mistake.

Install it now?"""


class NoConnection(Exception):
    pass


class Release(NamedTuple):
    version: str
    url: str
    sha256: str
    size: int
    published: datetime


def _number(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def _wanted(manifest: dict) -> set[str]:
    kinds = ("permissions", "host_permissions", "optional_permissions", "optional_host_permissions")
    return {str(p) for kind in kinds for p in manifest.get(kind) or ()}


@dataclass
class Wallet:
    folder: Path
    known: list[str]  # permissions the extension had when we last looked at it closely
    find: Callable[[], Release | None]
    download: Callable[[Release], bytes]
    verify: Callable[[bytes], package.Opened]
    ask: Callable[[str, str, str], bool]
    tell: Callable[[str], None]
    start: Callable[[Path], None]
    now: Callable[[], datetime]
    kept: Callable[[], bool]

    @property
    def installed(self) -> dict | None:
        try:
            return json.loads((self.folder / "installed.json").read_text())
        except (OSError, ValueError):
            return None

    def _path(self, version: str) -> Path:
        return self.folder / "versions" / version

    def open(self) -> None:
        have = self.installed
        if not (self._update(have) if have else self._first_time()):
            return
        have = self.installed
        if package.fingerprint(self._path(have["version"])) != have["fingerprint"]:
            return self.tell("The wallet's files were changed since they were checked, so it was not opened.\n\n"
                             "Something on this computer may be harmful. Do not type your recovery phrase here. "
                             "Restart from a clean session, then remove and install the wallet again.")
        if not self.kept():
            self.tell("This wallet will be forgotten when you shut down.\n\nTo keep it, encrypted, open Vault and switch on "
                      "OKX Wallet. Otherwise have your recovery phrase written down on paper.")
        self.start(self._path(have["version"]))

    def _first_time(self) -> bool:
        if not self.ask(INTRO, "Install", "Cancel"):
            return False
        try:
            latest = self.find()
        except NoConnection:
            self.tell("The Chrome Web Store could not be reached. Check your connection, then try again.")
            return False
        if latest is None:
            self.tell("OKX Wallet is no longer in the Chrome Web Store. That can mean trouble with it, so nothing was "
                      "installed. Look for news on okx.com.")
            return False
        if self._too_young(latest) and not self.ask(self._young(latest), "Install anyway", "Wait"):
            return False
        return self._install(latest)

    def _update(self, have: dict) -> bool:
        """Offer an update when there is a good one. Returns whether to open the wallet."""
        try:
            latest = self.find()
        except NoConnection:
            return True
        if latest is None:
            return self.ask("OKX Wallet is no longer in the Chrome Web Store. That can mean that something is wrong with it. "
                            "Look for news on okx.com before you use it.\n\nOpen it all the same?", "Open", "Do not open")
        if _number(latest.version) > _number(have["version"]) and not self._too_young(latest):
            if self.ask(f"OKX Wallet {latest.version} is out since {latest.published:%-d %B %Y}. You have {have['version']}.\n\n"
                        "Check it and update now?", "Update", "Not now"):
                self._install(latest)
        return True

    def _too_young(self, latest: Release) -> bool:
        return self.now() - latest.published < QUARANTINE

    def _young(self, latest: Release) -> str:
        return (f"Version {latest.version} came out only {(self.now() - latest.published).days} days ago.\n\n"
                "When criminals slip a harmful update into a wallet, it is usually found out within days. "
                f"It is safer to wait until {latest.published + QUARANTINE:%-d %B}.\n\nWhat do you want to do?")

    def _install(self, latest: Release) -> bool:
        try:
            opened = self.verify(self.download(latest))
            if opened.manifest.get("version") != latest.version:
                raise BadPackage("The file is not the version that the store announced.")
            extra = sorted(_wanted(opened.manifest) - set(self.known))
            if extra and not self.ask(f"Version {latest.version} wants more permissions than bi-os knows of:\n\n  "
                                      + "\n  ".join(extra) + "\n\nIs that expected? If you are not sure, wait.", "Accept", "Stop"):
                return False
            folder = self._path(latest.version)
            folder.parent.mkdir(parents=True, exist_ok=True)
            self.folder.chmod(0o700)
            package.unpack(opened, folder)
        except NoConnection:
            self.tell("The download was cut off. Nothing was changed.")
            return False
        except BadPackage as error:
            self.tell(f"OKX Wallet was not installed.\n\n{error}\n\nDo not install it from anywhere else.")
            return False
        record = self.folder / ".installed.tmp"
        record.write_text(json.dumps({"version": latest.version, "sha256": latest.sha256, "fingerprint": package.fingerprint(folder)}))
        record.rename(self.folder / "installed.json")
        for old in folder.parent.iterdir():
            if old != folder:
                shutil.rmtree(old)
        return True

    def remove(self) -> None:
        if not self.folder.exists():
            return self.tell("OKX Wallet is not installed.")
        if self.ask("This deletes OKX Wallet and the wallets in it from this computer.\n\n"
                    "Without your recovery phrase, the money in them is lost. Do you have it on paper?", "Delete", "Cancel"):
            for child in self.folder.iterdir():
                shutil.rmtree(child) if child.is_dir() else child.unlink()
            try:
                self.folder.rmdir()
            except OSError:
                pass  # kept in the vault: the empty folder is part of it


# --- the real world ------------------------------------------------------------
def parse_store(answer: str) -> tuple[str, str, str, int] | None:
    """What the store offers now; None when it no longer has the extension."""
    try:
        app = next(e for e in ET.fromstring(answer).iter() if e.tag.endswith("}app") and e.get("appid") == EXTENSION)
        if app.get("status") != "ok":
            return None
        check = next(e for e in app if e.tag.endswith("}updatecheck"))
        found = check.get("version"), check.get("codebase"), check.get("hash_sha256").lower(), int(check.get("size"))
    except (ET.ParseError, StopIteration, AttributeError, TypeError, ValueError) as error:
        raise BadPackage("The Chrome Web Store gave an answer that makes no sense.") from error
    if not found[1].startswith(FILES) or not re.fullmatch(r"\d+(\.\d+)*", found[0]):
        raise BadPackage("The Chrome Web Store pointed to an unexpected place.")
    return found


def _get(url: str, method="GET"):
    try:
        return urllib.request.urlopen(urllib.request.Request(url, method=method), timeout=30)
    except (urllib.error.URLError, OSError) as error:
        raise NoConnection(str(error)) from error


def find() -> Release | None:
    with _get(STORE) as answer:
        found = parse_store(answer.read(1024**2).decode())
    if found is None:
        return None
    with _get(found[1], "HEAD") as head:
        return Release(*found, parsedate_to_datetime(head.headers["Last-Modified"]))


def download(latest: Release) -> bytes:
    import hashlib
    if latest.size > LARGEST:
        raise BadPackage("The download is far larger than it should be.")
    try:
        with _get(latest.url) as answer:
            data = answer.read(latest.size + 1)
    except OSError as error:
        raise NoConnection(str(error)) from error
    if len(data) != latest.size or hashlib.sha256(data).hexdigest() != latest.sha256:
        raise BadPackage("The download does not match the store's checksum.")
    return data


def _dialog(*args: str) -> bool:
    return subprocess.run(["/usr/lib/bi-os/bi-dialog", "--desktopfile", "bi-okx", "--title", TITLE, *args]).returncode == 0


def _ask(question: str, yes: str, no: str) -> bool:
    return _dialog("--yes-label", yes, "--no-label", no, "--yesno", question)


def _start(profile: Path, extension: Path) -> None:
    if not profile.exists():
        (profile / "Default").mkdir(parents=True)
        shutil.copy("/usr/share/bi-os/okx-wallet-preferences.json", profile / "Default/Preferences")
        (profile / "First Run").touch()
    os.execvp("brave-browser", [
        "brave-browser", f"--user-data-dir={profile}", "--class=okx-wallet", "--no-first-run",
        f"--load-extension={extension}", f"--disable-extensions-except={extension}",
        "--disable-features=DisableLoadExtensionCommandLineSwitch",
        f"chrome-extension://{EXTENSION}/fullscreen.html"])


def _kept() -> bool:
    if "boot=casper" not in Path("/proc/cmdline").read_text().split():
        return True  # an installed system keeps everything
    done = subprocess.run(["bi-vault", "status", "--json"], capture_output=True, text=True)
    status = json.loads(done.stdout or "{}")
    return status.get("state") == "open" and "OKX Wallet" in status.get("items", ())


def main() -> int:
    folder = Path.home() / ".local/share/okx-wallet"
    known = tomllib.loads(Path("/usr/share/bi-os/okx-wallet.toml").read_text())["permissions"]
    wallet = Wallet(folder, known, find, download, lambda data: package.verify(data, EXTENSION), _ask,
                    lambda text: _dialog("--msgbox", text) and None, lambda extension: _start(folder / "profile", extension),
                    lambda: datetime.now(timezone.utc), _kept)
    try:
        if sys.argv[1:] == ["remove"]:
            wallet.remove()
        elif sys.argv[1:]:
            print("usage: bi-okx [remove]", file=sys.stderr)
            return 2
        else:
            wallet.open()
    except BadPackage as error:  # the store's answer itself
        wallet.tell(str(error))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
