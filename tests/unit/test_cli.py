"""The old commands' language, spoken to the new tools."""
import pytest

from bi_cli.translate import cat, find, grep, ls, man, pattern

GREP = ["rg", "--no-config"]


@pytest.mark.parametrize("given, made", [
    ("", ["eza", "--", "."]),
    ("-l", ["eza", "-l", "-g", "-B", "--", "."]),
    ("-lh", ["eza", "-l", "-g", "--", "."]),
    ("-alF", ["eza", "-a", "-a", "-l", "-g", "-F", "-B", "--", "."]),
    ("-A dir", ["eza", "-a", "--", "dir"]),
    # Newest first, as ls does; eza's own order is the other way round.
    ("-lt", ["eza", "-l", "-g", "-B", "--sort=modified", "--reverse", "--", "."]),
    ("-ltr", ["eza", "-l", "-g", "-B", "--sort=modified", "--", "."]),
    ("-S", ["eza", "--sort=size", "--reverse", "--", "."]),
    ("-r", ["eza", "--reverse", "--", "."]),
    ("-R -a", ["eza", "-a", "-R", "--", "."]),
    ("--tree --level=2 src", ["eza", "--tree", "--level=2", "--", "src"]),
    ("-- -odd", ["eza", "--", "-odd"]),
])
def test_ls(given, made):
    assert ls(given.split()) == made


@pytest.mark.parametrize("given", ["-lu", "-Z", "--help", "-I x", "--time-style=full-iso", "-w 80", "--block-size=1M"])
def test_ls_goes_to_the_original_when_eza_has_no_such_thing(given):
    assert ls(given.split()) is None


@pytest.mark.parametrize("given, made", [
    (["a.txt"], ["batcat", "--paging=never", "--style=plain", "--", "a.txt"]),
    (["-n", "a.txt"], ["batcat", "--paging=never", "--style=numbers", "--", "a.txt"]),
    (["-A", "a.txt"], None), (["-b", "a.txt"], None), ([], None), (["-"], None), (["--help"], None),
])
def test_cat(given, made):
    assert cat(given) == made


@pytest.mark.parametrize("basic, extended, made", [
    ("foo", False, "foo"), (r"a\|b", False, "a|b"), ("a|b", False, r"a\|b"), ("a|b", True, "a|b"),
    ("f(x)", False, r"f\(x\)"), (r"\(ab\)\{2\}", False, "(ab){2}"), ("x{", False, r"x\{"), ("a+b?", False, r"a\+b\?"), (r"a\+", False, "a+"),
    ("*x", False, r"\*x"), ("a*", False, "a*"), ("a^b", False, r"a\^b"), ("a$b", False, r"a\$b"), ("^a$", False, "^a$"),
    (r"[\n]", False, r"[\\n]"), ("[]a]", False, r"[\]a]"), ("[^]a]", False, r"[^\]a]"), ("[[:digit:]x]", False, "[[:digit:]x]"), ("[a[b]", False, r"[a\[b]"),
    (r"\.", False, r"\."), (r"\<w\>", False, r"\<w\>"), (r"\/", False, "/"), ("a-b", False, "a-b"),
    (r"\(a\)\1", False, None), (r"(a)\1", True, None), ("a{,3}", True, None), ("x{", True, None), ("[a", False, None),
])
def test_patterns(basic, extended, made):
    assert pattern(basic, extended) == made


@pytest.mark.parametrize("given, made", [
    (["foo", "f"], [*GREP, "-j1", "-N", "-e", "foo", "--", "f"]),
    # -r means "replace" to ripgrep, -E "encoding", -h "help", -s "case sensitive", -L "follow links".
    (["-rn", "foo", "."], [*GREP, "-uu", "-n", "-e", "foo", "--", "."]),
    (["-E", "a|b", "f"], [*GREP, "-j1", "-N", "-e", "a|b", "--", "f"]),
    (["-hs", "x", "f", "g"], [*GREP, "--no-filename", "--no-messages", "-j1", "-N", "-e", "x", "--", "f", "g"]),
    (["-L", "x", "f"], [*GREP, "--files-without-match", "-j1", "-N", "-e", "x", "--", "f"]),
    (["-R", "x", "d"], [*GREP, "-uu", "--follow", "-e", "x", "--", "d"]),
    (["-c", "x", "f"], [*GREP, "--count", "--include-zero", "-j1", "-N", "-e", "x", "--", "f"]),
    (["-i", "-A2", "-B", "1", "x", "f"], [*GREP, "-i", "-A", "2", "-B", "1", "-j1", "-N", "-e", "x", "--", "f"]),
    (["-3", "x", "f"], [*GREP, "-C", "3", "-j1", "-N", "-e", "x", "--", "f"]),
    (["x", "f", "-i"], [*GREP, "-i", "-j1", "-N", "-e", "x", "--", "f"]),
    (["-F", "a.b(", "f"], [*GREP, "-F", "-j1", "-N", "-e", "a.b(", "--", "f"]),
    (["-e", "a", "-e", "b", "f"], [*GREP, "-j1", "-N", "-e", "a", "-e", "b", "--", "f"]),
    (["-r", "--include=*.py", "--exclude-dir=.git", "--exclude", "*.pyc", "x"],
     [*GREP, "-uu", "--glob=*.py", "--glob=!**/.git/", "--glob=!*.pyc", "-e", "x"]),
    (["--color=always", "x", "f"], [*GREP, "--color=always", "-j1", "-N", "-e", "x", "--", "f"]),
    (["x"], [*GREP, "-j1", "-N", "-e", "x", "--", "-"]),
    (["--", "-x", "f"], [*GREP, "-j1", "-N", "-e", "-x", "--", "f"]),
])
def test_grep(given, made):
    assert grep(given) == made


@pytest.mark.parametrize("given", [["-z", "x", "f"], ["--help"], ["-V"], [], ["-e"], ["-f"], [r"\(a\)\1", "f"], ["x", "/tmp"], ["--binary-files=text", "x", "f"]])
def test_grep_goes_to_the_original_when_in_doubt(given):
    assert grep(given) is None


FD = ["fdfind", "-u"]


@pytest.mark.parametrize("given, made", [
    (["."], [*FD, "--search-path=."]),
    ([".", "-name", "*.py"], [*FD, "-s", "--glob", "--search-path=.", "--", "*.py"]),
    (["-name", "x"], [*FD, "-s", "--glob", "--search-path=.", "--", "x"]),
    (["/tmp", "/etc", "-type", "f", "-iname", "a*"], [*FD, "--type=f", "-i", "--glob", "--search-path=/tmp", "--search-path=/etc", "--", "a*"]),
    ([".", "-maxdepth", "2", "-type", "d"], [*FD, "--max-depth=2", "--type=d", "--search-path=."]),
    ([".", "-name", "{a}"], [*FD, "-s", "--glob", "--search-path=.", "--", "[{]a[}]"]),
    (["-L", ".", "-empty", "-print"], [*FD, "-L", "--type=empty", "--search-path=."]),
])
def test_find(given, made):
    assert find(given, exists=lambda path: True) == made


@pytest.mark.parametrize("given", [[".", "-name", "x", "-delete"], [".", "-exec", "rm", "{}", ";"], [".", "!", "-name", "x"], [".", "-name", "a", "-o", "-name", "b"],
                                   [".", "-mtime", "-7"], [".", "-size", "+1M"], [".", "-name"], [".", "-maxdepth", "0"], ["--help"], [".", "-type", "f,d"]])
def test_find_leaves_everything_else_alone(given):
    assert find(given, exists=lambda path: True) is None


def test_find_with_just_a_word_that_is_no_folder_looks_for_that_word():
    assert find(["notes"], exists=lambda path: False) == ["fdfind", "-u", "--", "notes"]


def test_man():
    assert man(["tar"], page=lambda name: True) == ["tldr", "tar"]
    assert man(["tar"], page=lambda name: False) is None
    for full in (["5", "fstab"], ["-k", "disk"], [], ["./x.1"]):
        assert man(full, page=lambda name: True) is None
