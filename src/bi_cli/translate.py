"""Read the arguments of ls, cat, grep, find and man, and say the same to eza, bat,
ripgrep, fd and tldr.

Every function returns the command to run, or None: then the original has to do it.
None is always right, so it is the answer to anything that is not understood exactly.
"""
import os
import re

LS_LONG = {"--all": "a", "--almost-all": "A", "--recursive": "R", "--reverse": "r", "--directory": "d", "--inode": "i", "--human-readable": "h", "--classify": "F",
           "--no-group": "G", "--numeric-uid-gid": "n"}
LS_EZA = re.compile(r"--(tree|level=\d+|icons(=\w+)?|git|git-ignore|git-repos|header|total-size|smart-group|octal-permissions|only-dirs|only-files|links|mounts"
                    r"|color(=\w+)?|group-directories-first|sort=\w+|time=\w+|accessed|created|modified|no-permissions|no-filesize|no-user|no-time)$")


def ls(args: list[str]) -> list[str] | None:
    flags, extra, names, only_names = "", [], [], False
    for arg in args:
        if only_names or not arg.startswith("-") or arg == "-":
            names.append(arg)
        elif arg == "--":
            only_names = True
        elif arg in LS_LONG:
            flags += LS_LONG[arg]
        elif arg.startswith("--"):
            if not LS_EZA.match(arg):
                return None
            extra.append(arg)
        else:
            flags += arg[1:]
    if set(flags) - set("aAlhRrdiFtSX1Ggon"):
        return None
    made = ["eza"]
    if "a" in flags:
        made += ["-a"] if "R" in flags else ["-a", "-a"]  # twice: with . and ..
    elif "A" in flags:
        made.append("-a")
    if set("lgon") & set(flags):
        made.append("-l")
        made += [] if "o" in flags or "G" in flags else ["-g"]
        made += ["--no-user"] if "g" in flags else []
        made += ["-n"] if "n" in flags else []
    made += [f"-{flag}" for flag in "RdiF" if flag in flags]
    if "1" in flags and "-l" not in made:
        made += ["-G", "--width=1"]  # its own -1 also tells where links go
    if "-l" in made and "h" not in flags:
        made.append("-B")
    order = next((name for flag, name in (("t", "modified"), ("S", "size"), ("X", "extension")) if flag in flags), None)
    # eza puts the oldest and the smallest first, ls the newest and the biggest.
    backwards = (order in ("modified", "size")) != ("r" in flags)
    made += ([f"--sort={order}"] if order else []) + (["--reverse"] if backwards else []) + extra
    # Without a name eza would read names from its input, if that is not a terminal.
    return [*made, "--", *(names or ["."])]


def cat(args: list[str]) -> list[str] | None:
    names = [arg for arg in args if arg != "-n" and arg != "--"]
    if not names or any(name.startswith("-") for name in names):
        return None
    return ["batcat", "--paging=never", f"--style={'numbers' if '-n' in args else 'plain'}", "--", *names]


# --- grep ----------------------------------------------------------------------------------
def _bracket(text: str, at: int) -> tuple[str, int] | None:
    """[...] from position at. In there a backslash is a backslash, and [ is just that."""
    made, i = "[", at + 1
    if text[i:i + 1] == "^":
        made, i = "[^", i + 1
    first = True
    while i < len(text):
        c = text[i]
        if c == "]" and not first:
            return made + "]", i + 1
        if c == "[" and text[i + 1:i + 2] == ":" and (end := text.find(":]", i + 2)) > 0:
            made, i = made + text[i:end + 2], end + 2
        elif c == "[" and text[i + 1:i + 2] in (".", "="):
            return None
        else:
            made, i = made + ("\\" + c if c in "\\[]&~" else c), i + 1
        first = False
    return None


def pattern(text: str, extended: bool) -> str | None:
    """A pattern of grep, in the language of ripgrep."""
    made, i, start = "", 0, True
    while i < len(text):
        c, following = text[i], text[i + 1:i + 2]
        if c == "\\":
            if not following or following.isdigit() or following in "`'":
                return None  # "the same as before" does not exist in ripgrep
            if following in "(){}|+?" and not extended:
                made += following
                start = following in "(|"
            elif following in "wWsSbB<>" or following in ".*[]^$\\+?(){}|-":
                made += c + following
                start = False
            else:
                made += re.escape(following)
                start = False
            i += 2
            continue
        if c == "[":
            found = _bracket(text, i)
            if found is None:
                return None
            made += found[0]
            i, start = found[1], False
            continue
        if extended:
            if c == "{" and not re.match(r"\{\d+(,\d*)?\}", text[i:]):
                return None
            made += c
        elif c in "(){}|+?" or c == "*" and start or c == "^" and not start or c == "$" and text[i + 1:] and not text[i + 1:].startswith(("\\)", "\\|")):
            made += "\\" + c
        else:
            made += c
        start = c in "^(|" if extended else c == "^"
        i += 1
    return made


GREP_FLAGS = {"i": ["-i"], "y": ["-i"], "v": ["-v"], "w": ["-w"], "x": ["-x"], "c": ["--count", "--include-zero"], "l": ["-l"], "L": ["--files-without-match"], "o": ["-o"],
              "q": ["-q"], "s": ["--no-messages"], "H": ["-H"], "h": ["--no-filename"], "b": ["-b"], "a": ["-a"], "F": ["-F"], "P": ["-P"], "E": [], "G": [], "I": [],
              "r": ["-uu"], "R": ["-uu", "--follow"], "n": ["-n"]}
GREP_LONG = {"--ignore-case": "i", "--invert-match": "v", "--word-regexp": "w", "--line-regexp": "x", "--count": "c", "--files-with-matches": "l", "--files-without-match": "L",
             "--only-matching": "o", "--quiet": "q", "--silent": "q", "--no-messages": "s", "--with-filename": "H", "--no-filename": "h", "--byte-offset": "b", "--text": "a",
             "--fixed-strings": "F", "--perl-regexp": "P", "--extended-regexp": "E", "--basic-regexp": "G", "--recursive": "r", "--dereference-recursive": "R",
             "--line-number": "n"}
GREP_VALUES = {"--regexp": "e", "--file": "f", "--max-count": "m", "--after-context": "A", "--before-context": "B", "--context": "C",
               "--include": "include", "--exclude": "exclude", "--exclude-dir": "exclude-dir", "--color": "color", "--colour": "color"}


def grep(args: list[str]) -> list[str] | None:
    made, flags, patterns, names, rest = ["rg", "--no-config"], set(), [], [], list(args)

    def value(kind: str, text: str) -> None:
        if kind == "e":
            patterns.append(text)
        elif kind == "include":
            made.append(f"--glob={text}")
        elif kind == "exclude":
            made.append(f"--glob=!{text}")
        elif kind == "exclude-dir":
            made.append(f"--glob=!**/{text.rstrip('/')}/")
        elif kind == "color":
            made.append(f"--color={text}")
        else:
            made.extend([f"-{kind}", text])

    while rest:
        arg = rest.pop(0)
        if arg == "--":
            names += rest
            break
        if arg == "-" or not arg.startswith("-"):
            names.append(arg)
        elif arg in GREP_LONG:
            flags.add(GREP_LONG[arg])
            made += GREP_FLAGS[GREP_LONG[arg]]
        elif arg.startswith("--"):
            name, found, text = arg.partition("=")
            if name in ("--color", "--colour") and not found:
                continue
            if name not in GREP_VALUES or not found and not rest:
                return None
            value(GREP_VALUES[name], text if found else rest.pop(0))
        elif arg[1:].isdigit():
            value("C", arg[1:])
        else:
            for i, flag in enumerate(arg[1:], 1):
                if flag in "efmABC":
                    text = arg[i + 1:] or (rest.pop(0) if rest else None)
                    if text is None:
                        return None
                    value(flag, text)
                    break
                if flag not in GREP_FLAGS:
                    return None
                flags.add(flag)
                made += GREP_FLAGS[flag]
    if not patterns and "-f" not in made:
        if not names:
            return None
        patterns.append(names.pop(0))
    recursive = bool(flags & {"r", "R"})
    if not recursive and any(os.path.isdir(name) for name in names):
        return None  # ripgrep would go in, grep says that this is a folder
    if "F" not in flags and "P" not in flags:
        if "-f" in made:
            return None
        patterns = [pattern(line, "E" in flags) for each in patterns for line in each.split("\n")]
        if None in patterns:
            return None
    if not recursive:
        made += ["-j1"] if "n" in flags else ["-j1", "-N"]  # one after the other, in the order given
    for each in patterns:
        made += ["-e", each]
    if not names and not recursive:
        names = ["-"]
    return made + (["--", *names] if names else [])


# --- find ----------------------------------------------------------------------------------
def find(args: list[str], exists=os.path.exists) -> list[str] | None:
    made, places, wanted, rest = ["fdfind", "-u"], [], [], list(args)
    while rest and rest[0] in ("-H", "-L", "-P"):
        if (follow := rest.pop(0)) == "-L":
            made.append("-L")
    while rest and not rest[0].startswith("-") and rest[0] not in ("!", "(", ")"):
        places.append(rest.pop(0))
    if len(places) == 1 and not rest and not exists(places[0]):
        return [*made, "--", places[0]]
    while rest:
        test = rest.pop(0)
        if test == "-print":
            continue
        if test == "-empty":
            made.append("--type=empty")
            continue
        if test in ("-xdev", "-mount"):
            made.append("--one-file-system")
            continue
        if test not in ("-name", "-iname", "-type", "-maxdepth", "-mindepth") or not rest:
            return None
        value = rest.pop(0)
        if test in ("-name", "-iname"):
            wanted.append((test, value))
        elif test == "-type":
            if value not in "fdlspbc" or len(value) != 1 or any(word.startswith("--type=") for word in made):
                return None
            made.append(f"--type={value}")
        elif not value.isdigit() or int(value) < 1:
            return None
        else:
            made.append(f"--{'max' if test == '-maxdepth' else 'min'}-depth={value}")
    if len(wanted) > 1:
        return None
    if wanted:
        made += ["-s" if wanted[0][0] == "-name" else "-i", "--glob"]
    made += [f"--search-path={place}" for place in places or ["."]]
    if wanted:
        # Braces mean nothing to find.
        made += ["--", re.sub(r"[{}]", lambda brace: f"[{brace[0]}]", wanted[0][1])]
    return made


def man(args: list[str], page) -> list[str] | None:
    """page: tells whether there is a short page about something"""
    if len(args) != 1 or args[0].startswith("-") or "/" in args[0] or not page(args[0]):
        return None
    return ["tldr", args[0]]
