"""Say in plain words who wants what."""
from dataclasses import dataclass

from bi_firewall.wording import plain, program as known

from .permissions import REMOTE, Program

WANTS = {
    "clipboard": "read what you copied",
    "camera": "use the camera",
    "microphone": "listen to the microphone",
    "sound": "record what this computer plays",
    "screen": "see the screen you are sharing",
}
WANTED = {"clipboard": "read what you had copied", "camera": "use the camera", "microphone": "listen to the microphone", "sound": "record what this computer plays", "screen": "see the screen you were sharing"}
CLOSED = {
    "once": "It can ask again in a minute.",
    "run": "To be asked again, close it and open it once more.",
    "session": "To take that back, open Your answers at the eye in the status bar.",
    "always": "To take that back, open Your answers at the eye in the status bar.",
}
UNTIL = {"once": "now", "run": "until it closes", "session": "until you restart", "always": "from now on"}
HINTS = {
    "clipboard": "You did not press paste. Allow this if you chose Paste from a menu, and paste again if nothing appears. Otherwise block it: what you copied may be a password.",
    "camera": "If you did not just start a call or a recording, block it.",
    "microphone": "If you did not just start a call or a recording, block it.",
    "screen": "You did not share it with this app. Block it, unless you know why it asks.",
    "sound": "That includes calls and videos. If you did not just start a recording, block it.",
}
REMOTE_HINT = "The computer that is connected to this desktop is about to paste it. If you are not the one who is connected, block it."
NAMES = {"clipboard": "Clipboard", "camera": "Camera", "microphone": "Microphone", "sound": "Sound of this computer", "screen": "Shared screen"}


@dataclass(frozen=True)
class Question:
    title: str
    hint: str
    level: str
    source: str


def name_of(program: Program, menu: dict[str, tuple[str, str]]) -> str:
    """menu: path of a program -> name and icon in the start menu"""
    if not program.is_known:
        return plain(program.command[0].rsplit("/", 1)[-1], 40) if program.command and program.command[0] else "An unknown app"
    if program.is_script and program.command:
        script = next((word for word in program.command[1:] if not word.startswith("-")), program.command[0])
        return plain(script.rsplit("/", 1)[-1], 40)
    found = known(program.path) or menu.get(program.path)
    return plain(found[0] if found else program.path.rsplit("/", 1)[-1], 40)


def icon_of(program: Program, menu: dict[str, tuple[str, str]]) -> str:
    found = None if program.is_script else known(program.path) or menu.get(program.path)
    return found[1] if found else "utilities-terminal"


def question(program: Program, name: str, kind: str) -> Question:
    return Question(title=f"{name} wants to {WANTS[kind]}", hint=REMOTE_HINT if (program.path, kind) == (REMOTE, "clipboard") else HINTS[kind], level="careful", source=plain(" ".join(program.command) if program.is_script or not program.is_known else program.path))


def scopes(program: Program, kind: str) -> list[tuple[str, str]]:
    now = ("once", "this one time") if kind == "clipboard" else ("run", "until it closes")
    if not program.is_known:
        return [("once", "this one time")]
    if program.is_script:
        return [now]
    return [now, ("session", "until I restart"), ("always", "always")]
