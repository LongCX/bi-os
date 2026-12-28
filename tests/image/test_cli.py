"""The newer tools give the same answers as the old ones, asked in the old way."""
import os
import subprocess

import pytest

HERE = f"/tmp/cli-{os.getpid()}"   # the tests may run side by side
FILES = r"""
rm -rf CLI && mkdir -p CLI/sub/.git CLI/.hidden && cd CLI
printf 'alpha beta\nAlpha(1)\na|b\nx{2}\nthe end\n10.5 euro\n[box]\nfoo.bar\na+b\nback\\slash\n' > one.txt
printf 'beta\nalphabet\nfoo_bar\n' > two.py; printf 'alpha\n' > sub/three.txt; printf 'alpha\n' > sub/.git/four; printf 'alpha\n' > .hidden/five.py
printf '%5000d\n' 7 > big; : > empty; touch -d '2001-01-01' one.txt; touch -d '2010-01-01' two.py; touch 'with space.txt' '{odd}.txt'; ln -s sub link; printf '*.py\n' > .gitignore
""".replace("CLI", HERE)


@pytest.fixture(scope="module")
def here(rootfs):
    def run(command, **kw):
        inside = 'mount -t proc proc "$1/proc"; mount --rbind /dev "$1/dev"; exec chroot "$1" env -i HOME="$3" PATH=/usr/local/bin:/usr/bin LC_ALL=C.UTF-8 TERM=xterm-256color BASH_ENV= bash -c "$2"'
        return subprocess.run(["unshare", "--mount", "--pid", "--fork", "sh", "-c", inside, "sh", rootfs, command, HERE], capture_output=True, text=True, timeout=20, stdin=subprocess.DEVNULL, **kw)
    made = run(FILES)
    assert made.returncode == 0, made.stderr
    yield lambda command: run(f"cd {HERE}; " + command)
    run(f"rm -rf {HERE}")


SAME = {
    "grep": [r"alpha one.txt", r"-i alpha one.txt two.py", r"-n alpha one.txt", r"-rn alpha .", r"-r alpha sub", r"-rl alpha .", r"-c alpha one.txt two.py big", r"-v alpha one.txt",
             r"-w alpha one.txt two.py", r"-o 'al[a-z]*' two.py", r"'a|b' one.txt", r"-E 'a\|b' one.txt", r"-E 'end|euro' one.txt", r"'end\|euro' one.txt", r"'Alpha(1)' one.txt",
             r"'x{2}' one.txt", r"'\(al\)pha' one.txt", r"'10\.5' one.txt", r"-F 'foo.bar' one.txt two.py", r"'foo.bar' one.txt two.py", r"'[[]box' one.txt", r"'a+b' one.txt",
             r"-E 'a\+b' one.txt", r"'[\]slash' one.txt", r"'k\\s' one.txt", r"-e alpha -e euro one.txt", r"-h alpha one.txt two.py", r"-L alpha one.txt big", r"-A1 euro one.txt",
             r"-m1 -i alpha one.txt", r"-r --include='*.py' alpha .", r"-r --exclude-dir=.git alpha .", r"-r --exclude='*.txt' alpha .", r"nothing one.txt", r"alpha missing.txt",
             r"-q alpha one.txt", r"-x beta two.py", r"-P 'a(?=lph)' two.py", r"'\<foo' two.py", r"-s alpha missing.txt", r"'^the.*d$' one.txt", r"-3 'x{2}' one.txt"],
    "find": [". -mindepth 1", ". -name '*.py'", ". -iname 'ONE*'", ". -type d -mindepth 1", ". -type f", ". -maxdepth 1 -name '*.txt'", "sub -name three.txt", ". -name '{odd}*'",
             ". -name '.*' -mindepth 1", "-name five.py", ". -type l", ". -type f -empty", ". -name '*.py' -o -name big", ". -name 'w*' -print", "sub .hidden -type f"],
    "ls": ["-1", "-1A", "-1 sub", "-1t one.txt two.py big", "-1tr one.txt two.py big", "-1S one.txt two.py big", "-1Sr one.txt two.py big", "-d sub", "-1 '{odd}.txt'"],
    "cat": ["one.txt", "one.txt two.py", "empty", "-- one.txt", "-A one.txt", "missing.txt", "-n empty"],
}


@pytest.mark.parametrize("tool, args", [(tool, args) for tool, many in SAME.items() for args in many])
def test_same_answer(here, tool, args):
    old, new = here(f"command {tool} {args}"), here(f"/usr/lib/bi-os/bi-cli {tool} {args}")

    def lines(done):
        # eza puts names with a space in quotes, as ls does on a screen.
        found = [line.removesuffix("/").strip("'" if tool == "ls" else "") for line in done.stdout.splitlines()]
        # The order in which a folder is read is nobody's promise.
        return sorted(found) if tool == "find" or tool == "grep" and "-r" in args else found
    assert lines(new) == lines(old), here(f"python3 -IS -c \"import sys; sys.path.insert(0,'/usr/lib/bi-os'); from bi_cli import translate; print(translate.{tool}(sys.argv[1:]))\" {args}").stdout
    assert (new.returncode == 0) == (old.returncode == 0)


def typed(here, command):
    """What somebody at a terminal gets."""
    code = ("import os, pty, sys; os.environ['PS1'] = ''; out = []; "
            "pty.spawn(['bash', '-ic', sys.argv[1]], lambda fd: (out.append(os.read(fd, 9999)), out[-1])[1])")
    return here(f"cp /etc/skel/.bashrc /etc/skel/.bash_aliases {HERE}/; python3 -c \"{code}\" 'eval \"$1\"' </dev/null".replace("'eval \"$1\"'", repr(command))).stdout


def test_at_a_terminal_the_new_tools_answer(here):
    assert "\x1b[" in typed(here, "echo 'if True: pass' > x.py; cat x.py")
    assert "_bi_cli ls" in typed(here, "type ls")
    assert "zoxide" in typed(here, "type cd")
    assert "In short" in typed(here, "man tar")


def test_in_a_pipe_the_originals_do(here):
    out = typed(here, "ls -l one.txt | wc -w; cat -A two.py | head -1; echo $(grep -c alpha one.txt)")
    assert out.replace("\r", "").split() == ["9", "beta$", "1"]


def test_cd_goes_to_folders_as_before_and_remembers_them(here):
    # It takes note of a folder whenever the prompt appears; here there is none.
    out = typed(here, f"cd sub; pwd; cd ..; pwd; cd {HERE}/.hidden; eval \"$PROMPT_COMMAND\"; cd /; cd hidd; pwd; cd -; pwd")
    assert [line.strip() for line in out.splitlines() if line.startswith("/")][:3] == [f"{HERE}/sub", HERE, f"{HERE}/.hidden"]
