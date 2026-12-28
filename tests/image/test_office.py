import shutil
import subprocess
from pathlib import Path

import pytest

NEEDED = ("Xvfb", "xdotool", "xclip")


@pytest.mark.skipif(not all(map(shutil.which, NEEDED)), reason=f"needs {', '.join(NEEDED)}")
def test_vietnamese_typing_in_onlyoffice(rootfs, tmp_path):
    keys = "Tieengs Vieetj raats ddepj, nguwowif Vieetj Nam. Dduwowngf xas Haf Nooij."
    done = subprocess.run(["unshare", "--mount", "--pid", "--fork", "--kill-child",
                           str(Path(__file__).with_name("office_typing.sh")), str(rootfs), str(tmp_path / "work"), keys],
                          capture_output=True, text=True, timeout=170)
    assert done.stdout.strip() == "Tiếng Việt rất đẹp, người Việt Nam. Đường xá Hà Nội.", done.stderr
