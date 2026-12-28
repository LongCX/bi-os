"""Say in plain words who wants to talk to whom."""
import contextlib
import json
import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from .rules import is_script, is_windows

CATEGORIES = {
    "search": "Search", "video": "Video", "music": "Music", "social": "Social network", "chat": "Chat and calls", "news": "News", "shopping": "Shopping",
    "bank": "Bank", "finance": "Finance", "games": "Games", "mail": "E-mail", "forum": "Forum", "blog": "Blog", "sports": "Sports", "jobs": "Jobs",
    "translation": "Translation", "ai": "AI service", "updates": "Software updates", "downloads": "Downloads", "crypto": "Cryptocurrency",
    "dating": "Dating", "cooking": "Cooking", "hosting": "Web hosting", "developer": "Developer tools", "work": "Office and work", "maps": "Maps and travel",
    "browser": "Browser services", "learning": "Learning", "government": "Government", "delivery": "Delivery of other sites' content",
    "adult": "Adult", "gambling": "Gambling", "piracy": "Illegal downloads", "proxy": "Proxy or VPN", "dynamic": "Home computers with a changing address",
    "hacking": "Hacking", "files": "File sharing", "shortener": "Link shortener", "harmful": "Harmful", "mining": "Crypto mining",
    "stalkerware": "Spying software",
}
# Programs whose file has another name than the program. The icons are the ones in the menu.
PROGRAMS = {
    "/opt/brave.com/brave/chrome_crashpad_handler": ("Brave's crash reporter", "brave-browser"),
    "/opt/brave.com/brave/": ("Brave", "brave-browser"),
    "/opt/onlyoffice/": ("OnlyOffice", "onlyoffice-desktopeditors"),
    "/opt/google/chrome/": ("Google Chrome", "bi-app-chrome"),
    "/usr/share/code/": ("Visual Studio Code", "bi-app-vscode"),
    "/opt/fluxdown/": ("FluxDown", "bi-app-fluxdown"),
    "/usr/bin/claude": ("Claude Code", "bi-app-claude"),
    "/usr/bin/syncthing": ("Syncthing", "bi-app-syncthing"),
    "/usr/bin/dockerd": ("Docker", "bi-app-docker"),
    "/usr/libexec/docker/": ("Docker", "bi-app-docker"),
    "/usr/bin/containerd": ("Docker", "bi-app-docker"),
    "/usr/bin/docker": ("Docker", "bi-app-docker"),
    "/usr/bin/soia": ("Soia", "soia"),
    "/usr/bin/tailscale": ("Tailscale", "bi-app-tailscale"),
    "/usr/bin/lamco-rdp-server": ("Remote desktop", "krfb"),
    "/usr/bin/wine-gui": ("Wine GUI", "io.github.LongCX.WineGui"),
    "/usr/lib/wine-gui/": ("Wine GUI", "io.github.LongCX.WineGui"),
}
DATA = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
PROC = Path("/proc")
DANGERS = {
    "harmful": "This address is on a list of harmful sites, which steal passwords or spread harmful software. Block it.",
    "mining": "This address is on a list of sites that use other people's computers to mine cryptocurrency. Block it.",
    "stalkerware": "This address belongs to software for spying on people. Block it.",
}


@dataclass(frozen=True)
class Question:
    title: str
    about: str    # owner and category
    hint: str     # what to make of it
    level: str    # fine, careful or danger
    source: str   # where the program was started from
    details: str  # for those who want the numbers


def program(path: str) -> tuple[str, str] | None:
    return next((known for start, known in PROGRAMS.items() if path == start or start.endswith("/") and path.startswith(start)), None)


def _in_wine_gui(folder: str) -> tuple[str, str] | None:
    """Name and icon of the app that Wine GUI keeps in this environment."""
    app = re.fullmatch(re.escape(f"{DATA}/wine-gui/apps/") + "([A-Za-z0-9_-]+)/prefix/?", folder)
    if not app:
        return None
    with contextlib.suppress(OSError):
        lines = (DATA / f"applications/wine-gui-{app[1]}.desktop").read_text(errors="replace").splitlines()
        entry = dict(line.split("=", 1) for line in lines if "=" in line)
        if entry.get("Name"):
            return entry["Name"], entry.get("Icon") or "wine"
    with contextlib.suppress(OSError, ValueError, KeyError, TypeError):  # not in the menu, or still being installed
        return str(json.loads((DATA / f"wine-gui/apps/{app[1]}/app.json").read_text())["name"]), "wine"
    return None


def _environment(con) -> str:
    """The folder that a Windows program lives in, "" if that is not known."""
    home = con.process_env.get("HOME", "")
    folder = con.process_env.get("WINEPREFIX", "") or home and f"{home}/.wine"
    return f"~{folder.removeprefix(home)}" if home and folder.startswith(f"{home}/") else folder


def _behind(con) -> tuple[str, str] | None:
    """The program that runs this command. Only one that the administrator has started is believed:
    whatever runs as the user can give itself any name."""
    number = con.process_id
    for _ in range(8):
        try:
            status = dict(line.split(":\t", 1) for line in (PROC / str(number) / "status").read_text().splitlines() if ":\t" in line)
            words = (PROC / str(number) / "cmdline").read_bytes().decode(errors="replace").split("\0")
        except (OSError, ValueError):
            return None
        if status.get("Uid", "").split("\t")[0] != "0":
            return None
        if found := next((known for word in words[:2] if (known := program(word))), None):
            return found
        number = status.get("PPid", "0")
    return None


def asker(con) -> tuple[str, str] | None:
    """Name and icon, where the file of the program does not tell: it only runs what others wrote."""
    if is_windows(con):
        folder = plain(_environment(con), 300)
        folder = folder if len(folder) < 50 else f"…{folder[-48:]}"  # the end says more
        return _in_wine_gui(con.process_env.get("WINEPREFIX", "")) or (f"A Windows program in {folder}" if folder else "A Windows program", "wine")
    if not is_script(con):
        return program(con.process_path)
    options = [word for word in con.process_args[1:] if word.startswith("-")]
    script = next((word for word in con.process_args[1:] if not word.startswith("-")), "")
    if "-c" not in options:
        return program(script)
    language = os.path.basename(con.process_path).rstrip("0123456789.")
    return _behind(con) or (f"A command of {language.capitalize()}", "utilities-terminal")


def plain(text: str, longest: int = 120) -> str:
    """Text that came from a program: one line, nothing invisible, no mark-up."""
    text = "".join(" " if c.isspace() else c for c in text if c.isspace() or unicodedata.category(c)[0] != "C")
    text = " ".join(text.replace("<", "‹").replace(">", "›").split())
    return text if len(text) <= longest else text[:longest - 1] + "…"


def _countries() -> dict[str, str]:
    try:
        lines = Path("/usr/share/zoneinfo/iso3166.tab").read_text().splitlines()
    except OSError:
        return {}
    return dict(line.split("\t")[:2] for line in lines if line and line[0] != "#")


COUNTRIES = {**_countries(), "US": "the United States", "GB": "the United Kingdom", "NL": "the Netherlands", "KR": "South Korea"}


def _named(con) -> bool:
    return bool(con.dst_host) and con.dst_host != con.dst_ip


def _who(con, app: str) -> str:
    if (is_script(con) or is_windows(con)) and (known := asker(con)):
        return plain(known[0], 70)
    if is_script(con):
        script = next((a for a in con.process_args[1:] if not a.startswith("-")), "")
        if script:
            return f"The script {plain(os.path.basename(script), 40)}"
    return plain(app, 40) or "A program"


def question(con, app: str, sites) -> Question:
    who = _who(con, app)
    if _named(con):
        site = sites.host(con.dst_host)
        where = plain(site.name, 60)
    else:
        site = sites.address(con.dst_ip)
        where = ("a device on your own network" if site.local else
                 f"a computer in {COUNTRIES[site.country]}" if site.country in COUNTRIES else f"the address {con.dst_ip}")
    about = " · ".join(part for part in (
        site.owner and plain(site.owner, 60), CATEGORIES.get(site.category or ""), site.danger == "tracker" and "Advertising and tracking",
        site.shared_by and f"Hosted at {site.shared_by}") if part)

    level, hints = "fine", []
    if site.danger in DANGERS:
        level, hints = "danger", [DANGERS[site.danger]]
    elif site.danger == "tracker":
        level, hints = "careful", ["This company follows people around the web. Things usually work without it."]
    elif site.shared_by:
        level, hints = "careful", ["Anyone can publish something at this address, so its well-known name says nothing about who is behind it."]
    elif site.local:
        hints = ["This stays inside your home or office."]
    elif not _named(con):
        level, hints = "careful", ["It gave only a number, not a name. That is normal for calls, games and file sharing, and unusual for anything else."]
    elif not site.known:
        level, hints = "careful", ["bi-os does not know this site. If you did not just open it yourself, block it."]
    if con.dst_port == 80 and con.protocol.startswith("tcp") and not site.local:
        hints.append("The connection is not encrypted: others on the way can read it.")

    command = plain(" ".join(con.process_args), 200)
    source = f"{command}\nstarted in {plain(con.process_cwd, 60)}" if con.process_path.startswith(("/usr/bin/", "/bin/")) or is_script(con) or is_windows(con) \
        or not con.process_path.startswith(("/usr/", "/opt/")) else ""
    if is_windows(con) and "wineserver" in con.process_path:
        source = ""  # Wine's own server, which says nothing about the program
    details = "\n".join(plain(line, 300) for line in (
        f"Address: {con.dst_ip}, port {con.dst_port} ({con.protocol.upper()})", f"Full name: {con.dst_host or 'none'}",
        f"Program: {con.process_path} (process {con.process_id})",
        *([f"Windows folder: {_environment(con) or 'unknown'}. Your answer is for every program in it."] if is_windows(con) else []), *([] if source else [f"Command: {' '.join(con.process_args)}"])))
    return Question(f"{who} wants to connect to {where}", about, " ".join(hints), level, source, details)


def scopes(con, app: str, sites) -> list[tuple[str, str]]:
    """What a yes or no can be about, narrowest first."""
    offer = [("site", f"Only {plain(sites.host(con.dst_host).name, 60)}" if _named(con) else f"Only this address ({con.dst_ip})")]
    if _named(con):
        site = sites.host(con.dst_host)
        if site.owner and not site.danger and not site.shared_by and len(sites.owned_by(site.owner)) > 1:
            offer.append(("owner", f"Everything of {plain(site.owner, 40)}"))
    who = _who(con, app)
    if who.startswith("A Windows program in "):
        return [*offer, ("app", f"Every{who[1:]}")]
    offer.append(("app", f"Everything {who[0].lower() + who[1:] if who.startswith(('The script', 'A ')) else who} asks for"))
    return offer
