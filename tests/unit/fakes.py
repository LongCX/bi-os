"""A stand-in for the programs that need root and real devices."""
import json

from bi_vault.device import CommandError


class FakeRunner:
    """Records every command, and plays a USB stick with one or more vaults."""

    def __init__(self, vaults=("/dev/sdb3",), password="right"):
        self.calls: list[tuple[list[str], str | None]] = []
        self.vaults, self.password = list(vaults), password
        self.fail_on: dict[str, int] = {}  # text in a command -> exit status
        self.mounted: list[str] = []
        self.formatted = True  # the vault partitions hold a LUKS header

    def run(self, argv, input=None, files=None, ok=(0,)):
        argv = [str(a) for a in argv]
        self.calls.append((argv, input))
        self.files = files
        line = " ".join(argv)
        for text, status in self.fail_on.items():
            if text in line and status not in ok:
                raise CommandError(argv[0], status, "it broke")
        if argv[0] == "lsblk":
            return json.dumps({"blockdevices": [{"path": "/dev/sda1", "partlabel": None}] +
                               [{"path": v, "partlabel": "bi-vault"} for v in self.vaults]})
        if argv[:2] == ["cryptsetup", "isLuks"] and not self.formatted and 1 not in ok:
            raise CommandError("cryptsetup", 1, "")
        if argv[:2] == ["cryptsetup", "luksFormat"]:
            self.formatted = True
        if argv[:2] == ["cryptsetup", "open"] and input != self.password:
            raise CommandError("cryptsetup", 2, "No key available with this passphrase.")
        if argv[0] == "mount":
            self.mounted.append(argv[-1])
        if argv[0] == "umount":
            self.mounted.remove(argv[-1])
        if argv[0] == "findmnt":
            return "/dev/mapper/bi-vault\n" if argv[-1] in self.mounted else ""
        return ""

    def named(self, program):
        return [argv for argv, _ in self.calls if argv[0] == program]
