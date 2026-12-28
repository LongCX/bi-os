"""What GitHub does after each merge into main: tag it with the version in VERSION."""
import re
import subprocess
from pathlib import Path

import pytest

TOP = Path(__file__).resolve().parents[2]


@pytest.fixture
def repo(tmp_path):
    """A clone as the workflow gets it, and where it came from."""
    git(tmp_path, "init", "-q", "--bare", "-b", "main", "origin")
    git(tmp_path, "clone", "-q", "origin", "work")
    commit(tmp_path / "work", "1.0.0\n")
    return tmp_path


def git(folder, *words):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *words], cwd=folder, check=True, capture_output=True, text=True).stdout.strip()


def commit(work, version):
    (work / "VERSION").write_text(version)
    git(work, "add", "VERSION")
    git(work, "commit", "-q", "--allow-empty", "-m", "change")
    git(work, "push", "-q", "origin", "HEAD:main")
    return git(work, "rev-parse", "HEAD")


def tag(repo):
    # As on GitHub, where nobody has told git a name.
    return subprocess.run(["bash", TOP / ".github/tag-version.sh"], cwd=repo / "work", capture_output=True, text=True,
                          env={"PATH": "/usr/bin:/bin", "HOME": str(repo), "GIT_CONFIG_NOSYSTEM": "1"})


def tags(repo):
    return dict(line.split() for line in git(repo / "origin", "for-each-ref", "refs/tags", "--format=%(refname:short) %(*objectname)").splitlines())


def test_a_new_version_is_tagged_once(repo):
    first = git(repo / "work", "rev-parse", "HEAD")
    assert tag(repo).returncode == 0 and tags(repo) == {"v1.0.0": first}
    commit(repo / "work", "1.0.0\n")  # merged without a new version: the tag stays where it is
    done = tag(repo)
    assert done.returncode == 0 and "already" in done.stdout and tags(repo) == {"v1.0.0": first}
    later = commit(repo / "work", "1.1.0\n")
    assert tag(repo).returncode == 0 and tags(repo) == {"v1.0.0": first, "v1.1.0": later}


@pytest.mark.parametrize("version", ["", "1.0", "v1.0.0", "1.0.0 beta", "1.0.0\n2.0.0", "$(id).0.0"])
def test_what_is_no_version_is_refused(repo, version):
    commit(repo / "work", version)
    assert tag(repo).returncode != 0 and tags(repo) == {}


def test_a_server_that_does_not_answer_is_not_taken_for_a_missing_tag(repo):
    git(repo / "work", "remote", "set-url", "origin", str(repo / "nowhere"))
    assert tag(repo).returncode != 0


def test_the_version_of_this_repository_can_be_tagged():
    assert re.fullmatch(r"\d+\.\d+\.\d+\n", (TOP / "VERSION").read_text())


def test_the_workflow_runs_on_main_only_and_may_only_write_code():
    text = (TOP / ".github/workflows/tag.yml").read_text()
    assert "branches: [main]" in text and "pull_request" not in text
    assert re.findall(r"^permissions:\n((?:  .*\n)+)", text, re.M) == ["  contents: write\n"]
    assert ".github/tag-version.sh" in text
