"""The documents point at things that exist."""
import re
from pathlib import Path

import pytest

TOP = Path(__file__).resolve().parents[2]
GUIDES = sorted((TOP / "docs").glob("*.md"))
ENGLISH = sorted((TOP / "docs/en").glob("*.md"))
DOCS = [TOP / "README.md", TOP / "README.en.md", *GUIDES, *ENGLISH, TOP / "packages/README.md", TOP / "fonts/README.md"]


def prose(file):
    return re.sub(r"^```.*?^```", "", file.read_text(), flags=re.S | re.M)


def anchors(file):
    """As GitHub makes them from the headings."""
    return {re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-") for title in re.findall(r"^#+ (.+)$", prose(file), re.M)}


@pytest.mark.parametrize("file", DOCS, ids=lambda file: str(file.relative_to(TOP)))
def test_links_lead_somewhere(file):
    for link in re.findall(r"\]\((?!https?:)([^)]+)\)", prose(file)):
        path, _, anchor = link.partition("#")
        target = (file.parent / path).resolve() if path else file
        assert target.is_file(), link
        assert not anchor or anchor in anchors(target), link


def test_every_document_is_in_the_overview_of_its_language():
    front, english = (TOP / "README.md").read_text(), (TOP / "README.en.md").read_text()
    assert not [file.name for file in GUIDES if f"docs/{file.name}" not in front]
    assert not [file.name for file in ENGLISH if f"docs/en/{file.name}" not in english]
    assert [file.name for file in GUIDES] == [file.name for file in ENGLISH]


def test_commands_and_files_that_are_named_exist():
    text = "\n".join(file.read_text() for file in DOCS)
    commands = set(re.findall(r"`(?:sudo )?(bi-(?!os\b)[a-z]+)\b(?! )?[^`.]*`", text)) - {"bi-gate"}  # a service
    assert commands and not [name for name in commands if not (TOP / "overlay/usr/bin" / name).exists()]
    paths = set(re.findall(r"`((?:build|src|design|overlay|tests)/[\w./-]+)`", text))
    assert paths and not [path for path in paths if not (TOP / path).exists()]
