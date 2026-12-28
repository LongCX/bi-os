"""Turn an answer into a rule of the firewall."""
import re

# These run other programs' code, so "this program" has to mean "this command".
INTERPRETERS = re.compile(r"/(python|perl|ruby|node|bash|dash|sh|zsh|fish|java|php|lua)[\d.]*$")


# Wine: the same files for every Windows program. The program itself sends UDP, while TCP connections are
# made by a server of Wine's, whose command names no program. What tells the apps apart is the environment,
# a folder: Wine GUI gives each app its own, and every environment has a server of its own.
WINDOWS = re.compile(r"/wine(server)?(64)?(-preloader)?$")
# Where WineHQ and Wine GUI put them. An answer holds for all of these, or it would be asked twice for one app.
WINE = r"^(/opt/wine-[a-z]+|/home/[^/]+/\.local/share/wine-gui/wine/[0-9a-f]+)/(bin|lib/wine/[^/]+)/wine(server)?(64)?(-preloader)?$"


def is_script(con) -> bool:
    # Even with a single word: a program can overwrite its own command line.
    return bool(INTERPRETERS.search(con.process_path))


def is_windows(con) -> bool:
    return bool(WINDOWS.search(con.process_path))


def _windows_app(con) -> list[tuple[str, str, str]]:
    """The tests for "a program in this environment of Wine"."""
    path = ("regexp", "process.path", WINE) if re.search(WINE, con.process_path) else ("simple", "process.path", con.process_path)
    folder, home = con.process_env.get("WINEPREFIX", ""), con.process_env.get("HOME", "")
    if folder:
        return [path, ("simple", "process.env.WINEPREFIX", folder)]
    if home:  # ~/.wine. An environment that could not be read is empty as well, but has no home.
        return [path, ("regexp", "process.env.WINEPREFIX", "^$"), ("simple", "process.env.HOME", home)]
    return [path, ("simple", "process.id", str(con.process_id))]


def _command(con) -> tuple[str, str]:
    """The test for "this command". What a program is told to do each time may differ: its first words
    say which program it is, or, after "-c", what it does."""
    words = list(con.process_args)
    options = next((i for i, word in enumerate(words) if i and not word.startswith("-")), len(words))
    if "-c" in words[1:options] and options < len(words):
        return "regexp", r"(?s)^" + re.escape(" ".join(words[:options + 1])) + r"(\s.*)?$"
    return "simple", " ".join(words)


def _below(names) -> str:
    return r"^(.*\.)?(" + "|".join(re.escape(name) for name in names) + ")$"


def answer(con, sites, scope: str, action: str, duration: str) -> dict:
    if is_windows(con):
        tests = _windows_app(con)
    elif is_script(con):
        kind, value = _command(con)
        tests = [("simple", "process.path", con.process_path), (kind, "process.command", value)]
    else:
        tests = [("simple", "process.path", con.process_path)]
    if scope != "app":
        if not con.dst_host or con.dst_host == con.dst_ip:
            tests.append(("simple", "dest.ip", con.dst_ip))
        else:
            site = sites.host(con.dst_host)
            names = [site.name]
            if scope == "owner" and site.owner:
                names = sorted({site.name} | {n for n in sites.owned_by(site.owner) if not sites.host(n).danger})
            tests.append(("regexp", "dest.host", _below(names)))
    operators = [{"type": kind, "operand": operand, "data": value, "sensitive": operand.startswith("process.env.")} for kind, operand, value in tests]
    if len(operators) == 1:
        operator = {**operators[0], "list": []}
    else:
        operator = {"type": "list", "operand": "list", "data": "", "sensitive": False, "list": operators}
    return {"action": action, "duration": duration, "operator": operator}


def covers(operator: dict, con) -> bool:
    """Whether an operator made by answer() holds for this connection. The daemon decides the same way."""
    def holds(test: dict) -> bool:
        what, data = test["operand"], test["data"]
        value = {"process.path": con.process_path, "process.command": " ".join(con.process_args), "process.id": str(con.process_id),
                 "dest.host": con.dst_host, "dest.ip": con.dst_ip}.get(what)
        if what.startswith("process.env."):
            value = con.process_env.get(what.removeprefix("process.env."), "")
        if value is None:
            return False
        if not test["sensitive"]:
            value, data = value.lower(), data.lower()
        return bool(re.search(data, value)) if test["type"] == "regexp" else value == data
    return all(holds(test) for test in operator["list"] or [operator])
