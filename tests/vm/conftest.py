import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from harness import ISO, make_stick  # noqa: E402


@pytest.fixture(scope="session")
def scratch(tmp_path_factory):
    assert ISO.exists(), "no ISO; run ./build.sh all"
    return tmp_path_factory.mktemp("vm")


@pytest.fixture(scope="module")
def stick(scratch, request):
    path = make_stick(scratch / f"{request.module.__name__}.img")
    yield path
    path.unlink()
