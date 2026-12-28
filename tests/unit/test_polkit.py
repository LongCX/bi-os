"""Whatever asks for the password says why, in words."""
import re
import xml.etree.ElementTree as xml
from pathlib import Path

TOP = Path(__file__).resolve().parents[2]
POLICIES = TOP / "overlay/usr/share/polkit-1/actions"


def test_every_question_for_the_password_says_what_it_is_for():
    """Without a policy it shows the bare command: "Authentication is needed to run /usr/lib/…"."""
    told = {}
    for file in POLICIES.glob("org.bi.*.policy"):
        for action in xml.parse(file).getroot().iter("action"):
            told[action.find("annotate[@key='org.freedesktop.policykit.exec.path']").text] = action.find("message").text
    asked = set()
    for file in [*(TOP / "src").rglob("*.py"), *(TOP / "src").glob("*.sh"), *(TOP / "overlay/usr").glob("*/bi-*"), *(TOP / "overlay/usr/lib/bi-os").iterdir()]:
        text = file.read_text(errors="ignore") if file.is_file() else ""
        if "pkexec" in text:
            asked |= set(re.findall(r'"(/usr/(?:lib/bi-os/bi-[a-z]+-(?:root|update)|bin/bi-vault))"', text)) | set(re.findall(r"pkexec (/usr/bin/[a-z-]+)", text))
            asked |= {"/usr/bin/tailscale"} if "pkexec tailscale" in text else set()
    assert len(asked) >= 8 and asked <= told.keys(), asked - told.keys()
    assert all(" needs " in message and "/" not in message for message in told.values())
