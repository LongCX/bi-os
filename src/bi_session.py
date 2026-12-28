"""Tell the user, at login, what this session keeps and whether the stick can go."""
import json
import subprocess
import sys
from pathlib import Path

PROC = Path("/proc")
VAULT_STATUS = Path("/run/bi-vault/status.json")


def mode() -> str:
    """How this system is running: "ram", "usb" or "installed"."""
    if "boot=casper" not in (PROC / "cmdline").read_text().split():
        return "installed"
    for line in (PROC / "mounts").read_text().splitlines():
        _, target, fstype, *_ = line.split()
        if target == "/cdrom":
            return "ram" if fstype == "tmpfs" else "usb"
    return "usb"


def vault_status() -> dict | None:
    try:
        return json.loads(VAULT_STATUS.read_text())
    except (OSError, ValueError):
        return None


def message(mode: str, cmdline: str, vault: dict | None) -> tuple[str, str] | None:
    if mode == "installed":
        return None
    short_of_memory = mode == "usb" and "toram" in cmdline.split()
    state = vault["state"] if vault else "none"

    if state == "lost":
        return ("Vault disconnected",
                "Changes are no longer being saved. Save your work somewhere else, then restart.")
    if state == "error":
        return "The vault did not open", f"{vault['error']}\nNothing in this session will be saved."
    if state == "open":
        # The list is long, and a notification shows only its beginning.
        body = "Not enough memory to run from RAM, so bi-os is running from the USB drive.\n" if short_of_memory else ""
        body += "Keep the USB drive plugged in.\nKept between sessions:\n"
        return "Vault open", body + "\n".join(f"  {item}" for item in vault["items"])
    if short_of_memory:
        return ("Not enough memory: running from USB",
                "Do not remove the USB drive. Everything is still forgotten when you shut down.")
    drive = "You can remove the USB drive." if mode == "ram" else "Do not remove the USB drive."
    return "Clean session", f"Everything you do is forgotten when you shut down.\n{drive}"


def show(title: str, body: str, urgent: bool = False) -> None:
    subprocess.run(["notify-send", "--app-name=bi-os", "--icon", "dialog-warning" if urgent else "dialog-information",
                    f"--urgency={'critical' if urgent else 'normal'}", title, body], check=False)


def main() -> int:
    vault = vault_status()
    result = message(mode(), (PROC / "cmdline").read_text(), vault)
    if result:
        urgent = (vault or {}).get("state") in ("error", "lost") or result[0].startswith("Not enough")
        show(*result, urgent=urgent)
    return 0


if __name__ == "__main__":
    sys.exit(main())
