"""The bi-vault command."""
import argparse
import getpass
import json
import os
import shlex
import shutil
import sys
from pathlib import Path

import bi_usb

from . import boot, device
from .boot import System
from .device import DeviceError
from .items import Item, ItemsError, load_items
from .mounts import Mount, plan_mounts
from .state import StateError, load_enabled, save_enabled

SHORTEST_PASSWORD = 8


class UserError(Exception):
    """Something the user can act on."""


def _open_paths(process: Path):
    try:
        links = [process / "cwd", *(process / "fd").iterdir()]
    except OSError:
        return  # the program ended
    for link in links:
        try:
            yield os.readlink(link)
        except OSError:
            continue  # this file was closed meanwhile


def users_of(folder: Path) -> list[str]:
    """Names of the programs that have something open inside the folder."""
    names = set()
    for process in Path("/proc").glob("[0-9]*"):
        if any(p == str(folder) or p.startswith(f"{folder}/") for p in _open_paths(process)):
            try:
                names.add((process / "comm").read_text().strip())
            except OSError:
                continue
    return sorted(names)


def read_secret(prompt: str) -> str:
    if sys.stdin.isatty():
        return getpass.getpass(prompt + ": ")
    return sys.stdin.readline().rstrip("\n")


class Vault:
    def __init__(self, system: System, runner, secret, partition, users_of):
        self.system, self.runner, self.secret = system, runner, secret
        self.partition, self.users_of = partition, users_of
        self.items = load_items(system.items)

    # --- helpers -------------------------------------------------------------
    def _item(self, id: str) -> Item:
        for item in self.items:
            if item.id == id:
                return item
        raise UserError(f"There is no item called {id}. Choose from: {', '.join(i.id for i in self.items)}.")

    def _require_open(self) -> dict:
        status = boot.read_status(self.system)
        if status["state"] != "open":
            raise UserError("No vault is open in this session.")
        return status

    def _mounts(self, item: Item) -> list[Mount]:
        return plan_mounts([item], {item.id: True}, self.system.data, self.system.home)

    def _is_mounted(self, mount: Mount) -> bool:
        return bool(self.runner.run(["findmnt", "-nro", "SOURCE", "--mountpoint", mount.target], ok=(0, 1)).strip())

    def _require_idle(self, mounts: list[Mount]) -> None:
        programs = sorted({name for mount in mounts for name in self.users_of(mount.target)})
        if programs:
            raise UserError(f"Close {', '.join(programs)} first, then try again.")

    def _reload(self, items: list[Item]) -> None:
        for item in items:
            for command in item.reload:
                try:
                    self.runner.run(shlex.split(command))
                except DeviceError as error:
                    print(f"Warning: {error}", file=sys.stderr)

    def _save_choice(self, item: Item, on: bool) -> None:
        status = boot.read_status(self.system)
        enabled = {**load_enabled(self.system.data, self.items), item.id: on}
        save_enabled(self.system.data, enabled)
        boot.write_status(self.system, status["state"], status["device"],
                          [i.label for i in self.items if enabled[i.id]])

    def _new_password(self) -> str:
        password = self.secret("New vault password")
        if len(password) < SHORTEST_PASSWORD:
            raise UserError(f"The password must have at least {SHORTEST_PASSWORD} characters.")
        if self.secret("Type it again") != password:
            raise UserError("The two passwords do not match.")
        return password

    # --- commands ------------------------------------------------------------
    def status(self, as_json: bool) -> None:
        status = boot.read_status(self.system)
        if as_json:
            print(json.dumps(status))
            return
        print({"none": "No vault on this USB drive. Make one with: sudo bi-vault create",
               "clean": "The vault is closed. Everything is forgotten when you shut down.",
               "open": f"The vault is open ({status['device']}).",
               "lost": "The vault was disconnected. Changes are no longer being saved.",
               "error": f"The vault did not open: {status['error']}"}[status["state"]])
        if status["state"] == "open":
            for item in self.items:
                print(f"  {'[on] ' if item.label in status['items'] else '[off]'} {item.id:10} {item.label}")

    def create(self, dev: Path, erase: bool = False) -> None:
        if boot.read_status(self.system)["state"] in ("open", "lost"):
            raise UserError("A vault is already open.")
        if erase:
            if self.secret("Everything in the vault will be lost for good. Type ERASE to go on") != "ERASE":
                raise UserError("Nothing was changed.")
        elif existing := [p for p in device.find_vaults(self.runner) if device.is_vault(self.runner, p)]:
            raise UserError(f"{existing[0]} is already a vault. Restart to open it. "
                            "If you forgot its password, start over with: sudo bi-vault create --erase")
        password = self._new_password()
        defaults = {item.id: item.default for item in self.items}
        # Programs that are already in one of these folders would go on writing underneath the vault.
        self._require_idle([m for m in plan_mounts(self.items, defaults, self.system.data, self.system.home) if m.user_owned])
        partition = self.partition(dev, erase)
        print("Encrypting. This takes a minute.", flush=True)
        device.create(self.runner, partition, password)
        boot.open_vault(self.system, self.runner, partition, password)
        enabled = load_enabled(self.system.data, self.items)
        save_enabled(self.system.data, enabled)
        self._reload([i for i in self.items if enabled[i.id]])
        self.runner.run(["systemctl", "restart", "--no-block", "bi-vault-watch.service"])
        # The account has a password now, which is what remote desktop was waiting for.
        self.runner.run(["systemctl", "--user", f"--machine={self.system.user}@.host", "restart", "--no-block", "app-io.lamco.rdp-server.service"], ok=range(256))
        print("The vault is ready and open. Keep the USB drive plugged in.\n"
              + boot.also_unlocks(self.system, "the screen and sudo"))

    def enable(self, id: str) -> None:
        self._require_open()
        item = self._item(id)
        mounts = [m for m in self._mounts(item) if not self._is_mounted(m)]
        self._require_idle(mounts)
        done = []
        try:
            for mount in mounts:
                boot.attach(self.system, self.runner, item, mount)
                done.append(mount)
            self._save_choice(item, True)
        except BaseException:
            boot.detach(self.runner, done)
            raise
        self._reload([item] if done else [])
        print(f"Kept from now on: {item.label}")

    def disable(self, id: str, purge: bool) -> None:
        self._require_open()
        item = self._item(id)
        if not purge:
            self._save_choice(item, False)
            print(f"Not kept from the next start: {item.label}\n"
                  "What is already saved stays in the vault. To delete it too, add --purge.")
            return
        mounts = [m for m in self._mounts(item) if self._is_mounted(m)]
        self._require_idle(mounts)
        boot.detach(self.runner, mounts)
        self._save_choice(item, False)
        folder = self.system.data / "items" / item.id
        if folder.exists():
            shutil.rmtree(folder)
        self._reload([item])
        print(f"Deleted from the vault and no longer kept: {item.label}")

    def passwd(self) -> None:
        status = self._require_open()
        old = self.secret("Current vault password")
        new = self._new_password()
        device.change_password(self.runner, status["device"], old, new)
        boot.set_login_password(self.system, self.runner, new)
        print("The password of the vault has changed." if self.system.password.exists() else "The password has changed, for the vault and for this session.")


def main(argv=None, system=System(), runner=None, secret=read_secret, partition=None, users_of=users_of) -> int:
    parser = argparse.ArgumentParser(prog="bi-vault", description="Keep chosen things between bi-os sessions, encrypted on the USB drive.")
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")
    p = commands.add_parser("status", help="show whether the vault is open and what it keeps")
    p.add_argument("--json", action="store_true")
    p = commands.add_parser("create", help="make a vault on a bi-os USB drive")
    p.add_argument("device", type=Path, metavar="DEV", nargs="?", help="the whole drive, such as /dev/sdb")
    p.add_argument("--erase", action="store_true", help="start over: destroy the vault that is there")
    p = commands.add_parser("enable", help="start keeping an item")
    p.add_argument("item")
    p = commands.add_parser("disable", help="stop keeping an item")
    p.add_argument("item")
    p.add_argument("--purge", action="store_true", help="also delete what is already saved")
    commands.add_parser("passwd", help="change the vault password")
    args = parser.parse_args(argv)

    try:
        vault = Vault(system, runner or device.Runner(), secret, partition or bi_usb.add_vault_partition, users_of)
        if args.command != "status" and os.geteuid() != 0:
            raise UserError(f"This needs administrator rights. Run: sudo bi-vault {args.command}")
        if args.command == "status":
            vault.status(args.json)
        elif args.command == "create":
            vault.create(args.device or bi_usb.find_stick(), args.erase)
        elif args.command == "enable":
            vault.enable(args.item)
        elif args.command == "disable":
            vault.disable(args.item, args.purge)
        else:
            vault.passwd()
    except (UserError, DeviceError, ItemsError, StateError, bi_usb.UsbError, OSError) as error:
        print(error, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0
