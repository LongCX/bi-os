"""Boot the ISO in QEMU and talk to it.

Nothing in the image knows about testing. A small command agent is handed to the
guest as a systemd credential through SMBIOS, which systemd turns into a unit.
"""
import base64
import json
import mmap
import os
import re
import shlex
import shutil
import socket
import subprocess
import tempfile
import time
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ISO = Path(os.environ.get("BI_ISO", ROOT / "out/bi-os.iso"))
OVMF = Path("/usr/share/OVMF")
# Without KVM, QEMU emulates AVX2 gather instructions wrongly and the software
# renderer crashes in the code it generates, so AVX is switched off there.
SPEED = 1 if os.access("/dev/kvm", os.W_OK) else 6  # how much longer to wait without KVM

AGENT = r'''
import json, os, subprocess, time
p = "/dev/virtio-ports/org.bi.test"
while not os.path.exists(p): time.sleep(.2)
f = os.open(p, os.O_RDWR)
buf = b""
while True:
    try: got = os.read(f, 65536)
    except OSError: got = b""
    if not got:
        time.sleep(.2); continue
    buf += got
    while b"\n" in buf:
        line, buf = buf.split(b"\n", 1)
        q = json.loads(line)
        try:
            r = subprocess.run(["/bin/bash", "-c", q["cmd"]], input=q.get("input"), capture_output=True, text=True,
                               timeout=q["timeout"], errors="replace", env={**os.environ, "HOME": "/root",
                               "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"})
            a = {"id": q["id"], "rc": r.returncode, "out": r.stdout, "err": r.stderr}
        except subprocess.TimeoutExpired: a = {"id": q["id"], "rc": 124, "out": "", "err": "timeout"}
        data = (json.dumps(a) + "\n").encode()
        while data: data = data[os.write(f, data):]
'''


class GuestError(AssertionError):
    pass


def _credential(name: str, text: str) -> list[str]:
    value = base64.b64encode(text.encode()).decode()
    return ["-smbios", f"type=11,value=io.systemd.credential.binary:{name}={value}"]


class VM:
    def __init__(self, *, usb: Path | None, disks=(), ram_mb=7424, entry="ram", secure_boot=True, cpus=4, net=()):
        self.dir = Path(tempfile.mkdtemp(prefix="bi-vm-", dir=os.environ.get("BI_VM_TMP")))
        ram_mb = min(ram_mb, int(os.environ.get("BI_VM_RAM", ram_mb)))  # to run two at a time
        self.usb, self.disks, self.ram_mb, self.entry = usb, list(disks), ram_mb, entry
        self.secure_boot, self.cpus, self.net = secure_boot, cpus, list(net)
        self.proc = self.agent = self.qmp_sock = None
        self._id = 0

    def __enter__(self):
        code, variables = ("OVMF_CODE_4M.ms.fd", "OVMF_VARS_4M.ms.fd") if self.secure_boot else ("OVMF_CODE_4M.fd", "OVMF_VARS_4M.fd")
        shutil.copy(OVMF / variables, self.dir / "vars.fd")
        blob = base64.b64encode(zlib.compress(AGENT.encode(), 9)).decode()
        unit = ("[Unit]\nDefaultDependencies=no\nAfter=systemd-remount-fs.service\n[Service]\nRestart=on-failure\nOOMScoreAdjust=-1000\n"
                f"ExecStart=/usr/bin/python3 -Ic \"import base64,zlib;exec(zlib.decompress(base64.b64decode('{blob}')))\"\n")
        args = ["qemu-system-x86_64", "-nodefaults", "-no-user-config", "-machine", "q35,smm=on",
                "-global", "driver=cfi.pflash01,property=secure,value=on",
                "-smp", str(self.cpus), "-m", str(self.ram_mb), "-display", "none",
                "-drive", f"if=pflash,unit=0,format=raw,readonly=on,file={OVMF / code}",
                "-drive", f"if=pflash,unit=1,format=raw,file={self.dir}/vars.fd",
                "-device", "virtio-vga,xres=1600,yres=900", "-device", "virtio-rng-pci",
                "-device", "qemu-xhci,id=xhci", "-device", "usb-kbd", "-device", "usb-tablet",
                "-device", "virtio-serial-pci", "-chardev", f"socket,id=agent,path={self.dir}/agent,server=on,wait=off",
                "-device", "virtserialport,chardev=agent,name=org.bi.test",
                "-qmp", f"unix:{self.dir}/qmp,server=on,wait=off",
                # Without KVM: QEMU 8 gets iretq of a program wrong while SMAP is on, and Linux then ends the program. Wine uses it.
                *(["-accel", "kvm", "-cpu", "host"] if SPEED == 1 else ["-accel", "tcg,thread=multi,tb-size=1024", "-cpu", "max,avx=off,avx2=off,f16c=off,fma=off,smap=off"]),
                *_credential("systemd.extra-unit.bi-agent.service", unit),
                *_credential("systemd.unit-dropin.sysinit.target", "[Unit]\nWants=bi-agent.service\n"),
                *(self.net or ["-nic", "none"])]
        if self.usb:
            args += ["-drive", f"if=none,id=usb,format=raw,cache=unsafe,file={self.usb}",
                     "-device", "usb-storage,id=stick,bus=xhci.0,drive=usb,removable=on,bootindex=1"]
        for n, disk in enumerate(self.disks):
            args += ["-drive", f"if=none,id=disk{n},format=raw,cache=unsafe,file={disk}",
                     "-device", f"ide-hd,drive=disk{n},bus=ide.{n},bootindex={n + 2}"]
        self.log = open(self.dir / "qemu.log", "w")
        self.proc = subprocess.Popen(args, stdout=self.log, stderr=self.log)
        self.qmp_sock = self._connect("qmp").makefile("rw")
        json.loads(self.qmp_sock.readline())
        self.qmp("qmp_capabilities")
        if self.usb:
            self._choose(self.entry)
        return self

    def __exit__(self, *exc):
        if exc[0]:
            try:
                self.screenshot(Path(tempfile.gettempdir()) / "bi-vm-failure.png")
                if words := self.last_words():
                    (self.dir.parent / f"bi-last-words-{int(time.time())}.txt").write_text(words)
                    print(words[-6000:])
            except Exception:
                pass
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.wait()
        self.log.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def _connect(self, name):
        deadline = time.time() + 20
        while True:
            s = socket.socket(socket.AF_UNIX)
            try:
                s.connect(str(self.dir / name))
                return s
            except OSError:
                if time.time() > deadline or self.proc.poll() is not None:
                    raise GuestError((self.dir / "qemu.log").read_text())
                time.sleep(0.1)

    def last_words(self) -> str:
        """The end of the kernel's log, read from the memory of a machine whose kernel gave up."""
        self.qmp("stop")
        low, best = min(self.ram_mb, 2048), ""
        for start, megabytes in ((0, low), (4 * 2**30, self.ram_mb - low)):
            if megabytes <= 0:
                continue
            path = self.dir / "memory"
            self.qmp("pmemsave", val=start, size=megabytes * 2**20, filename=str(path))
            with open(path, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as memory:
                at = memory.find(b"Kernel panic - not syncing")
                while at >= 0:
                    text = b"\n".join(re.findall(rb"[ -~]{6,}", memory[max(0, at - 48 * 1024):at + 4096])).decode()
                    # The words are in the kernel itself, too: the log is where a trace leads up to them.
                    if ("Call Trace" in text or "RIP:" in text) and len(text) > len(best):
                        best = text
                    at = memory.find(b"Kernel panic - not syncing", at + 1)
            path.unlink()
        return best

    # --- the machine ---------------------------------------------------------
    def qmp(self, command, **arguments):
        self.qmp_sock.write(json.dumps({"execute": command, "arguments": arguments}) + "\n")
        self.qmp_sock.flush()
        while True:
            reply = json.loads(self.qmp_sock.readline())
            if "return" in reply:
                return reply["return"]
            if "error" in reply:
                raise GuestError(reply["error"]["desc"])

    def _press(self, *keys):
        """Hold the first keys, tap the last one, let go: in that order, as a person does."""
        def send(key, down):
            self.qmp("input-send-event", events=[{"type": "key", "data": {"down": down, "key": {"type": "qcode", "data": key}}}])
            time.sleep(0.03 * SPEED)
        for key in keys:
            send(key, True)
        for key in reversed(keys):
            send(key, False)

    def keys(self, *chords, delay=0.15):
        """Press keys, each given as "a", "ctrl-shift" or "ret"."""
        for chord in chords:
            self._press(*chord.split("-"))
            time.sleep(delay)

    def type(self, text, delay=0.1 if SPEED == 1 else 0.5):
        """Type at a pace the machine can follow; without KVM that is slow."""
        names = {" ": "spc", ".": "dot", "-": "minus", "/": "slash", "\n": "ret", ",": "comma", "=": "equal", "'": "apostrophe"}
        shifted = {":": "semicolon", "_": "minus", "?": "slash", "~": "grave_accent", "!": "1", ">": "dot", "|": "backslash", "*": "8"}
        for c in text:
            if c in shifted or c.isupper():
                self._press("shift", shifted.get(c, c.lower()))
            else:
                self._press(names.get(c, c))
            time.sleep(delay)

    def _choose(self, entry):
        """Pick a line in the GRUB menu, which waits five seconds."""
        moves = {"ram": 0, "usb": 1, "install": 2}[entry]
        if not moves:
            return
        # Any key stops the countdown, so keep nudging the first line until GRUB is up.
        deadline = time.time() + 60 * SPEED
        while not self._in_menu():
            if time.time() > deadline:
                raise GuestError("GRUB did not appear")
            time.sleep(0.5)
        self.keys(*["down"] * moves, "ret", delay=0.4)

    def _in_menu(self):
        """GRUB's highlighted line is the only large magenta area early in boot."""
        shot = self.dir / "menu.ppm"
        self.qmp("screendump", filename=str(shot))
        data = shot.read_bytes()
        pixels = data[-(len(data) // 3) * 3:]
        marked = sum(1 for i in range(0, len(pixels) - 2, 3 * 61)
                   if pixels[i + 2] > 120 and pixels[i] > 120 and pixels[i + 1] < 60)
        return marked > 30

    def screenshot(self, path):
        self.qmp("screendump", filename=str(path), format="png")
        return path

    def colours(self) -> int:
        """How many colours are on the screen: few while it is black or only shows text."""
        data = self.screenshot_ppm()
        return len({data[i:i + 3] for i in range(0, len(data) - 2, 3)})

    def screenshot_ppm(self) -> bytes:
        shot = self.dir / "screen.ppm"
        self.qmp("screendump", filename=str(shot))
        data = shot.read_bytes()
        return data[-(len(data) // 3) * 3:]

    def writes(self) -> dict[str, int]:
        """Write operations each drive has seen since power-on."""
        return {b["device"]: b["stats"]["wr_operations"] for b in self.qmp("query-blockstats")
                if b.get("device", "").startswith(("usb", "disk"))}

    def poweroff(self, timeout=60):
        try:
            self.run("systemctl --no-block poweroff", timeout=10)
        except GuestError:
            pass
        self.proc.wait(timeout * SPEED)

    # --- the guest -----------------------------------------------------------
    def wait_up(self, timeout=120):
        """Wait until the guest's agent answers."""
        self.agent = self._connect("agent")
        self.agent.settimeout(3)
        self._buf = b""
        deadline = time.time() + timeout * SPEED
        while time.time() < deadline:
            if self.proc.poll() is not None:
                raise GuestError("the machine stopped: " + (self.dir / "qemu.log").read_text())
            try:
                if self._ask("true", None, 5)["rc"] == 0:
                    return self
            except TimeoutError:
                pass
        # The logo hides the reason. Escape shows the messages behind it.
        pictures = [self.dir.parent / f"bi-not-up-{int(time.time())}-{name}.png" for name in ("logo", "text")]
        self.screenshot(pictures[0])
        self.keys("esc", delay=5)
        self.screenshot(pictures[1])
        raise GuestError(f"the guest did not come up, see {pictures[1]}")

    def _ask(self, cmd, stdin, timeout):
        self._id += 1
        self.agent.sendall((json.dumps({"id": self._id, "cmd": cmd, "input": stdin, "timeout": timeout}) + "\n").encode())
        while True:
            while b"\n" not in self._buf:
                got = self.agent.recv(65536)
                if not got:
                    raise GuestError("the guest went away")
                self._buf += got
            line, self._buf = self._buf.split(b"\n", 1)
            answer = json.loads(line)
            if answer["id"] == self._id:
                return answer

    def run(self, cmd, stdin=None, timeout=30, check=True) -> str:
        timeout *= SPEED
        self.agent.settimeout(timeout + 15)
        try:
            a = self._ask(cmd, stdin, timeout)
        except TimeoutError:
            raise GuestError(f"no answer to: {cmd}") from None
        if check and a["rc"]:
            raise GuestError(f"{cmd!r} exited {a['rc']}: {a['out'][-2000:]}{a['err'][-2000:]}")
        return a["out"].strip()

    def ok(self, cmd, **kw) -> bool:
        return self.run(f"{{ {cmd}; }} >/dev/null 2>&1 && echo yes || echo no", check=False, **kw) == "yes"

    def user(self, cmd, **kw) -> str:
        """Run something inside the desktop user's session, as if started from the menu."""
        return self.run("uid=$(id -u bi); exec runuser -u bi -- env XDG_RUNTIME_DIR=/run/user/$uid "
                        "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$uid/bus "
                        "systemd-run --user --quiet --collect --pipe --wait --working-directory=/home/bi "
                        f"bash -c {shlex.quote(cmd)}", **kw)

    def until(self, cmd, timeout=60, what=None):
        deadline = time.time() + timeout * SPEED
        while time.time() < deadline:
            if self.ok(cmd):
                return
            time.sleep(1)
        seen = self.screenshot(self.dir.parent / f"bi-not-{int(time.time())}.png")
        raise GuestError(f"never became true: {what or cmd}, see {seen}\n" + self.run("systemctl --failed --no-legend; journalctl -b -p err --no-pager | tail -20", check=False))

    def wait_desktop(self, timeout=180):
        self.until("pgrep -u bi -x plasmashell && systemctl is-active graphical.target", timeout, "the desktop")


    def steady(self):
        """Keep a slow machine from repeating held keys, and from locking or darkening the screen."""
        for args in ("kcminputrc --group Keyboard --key KeyRepeat nothing",
                     "kscreenlockerrc --group Daemon --key Autolock false",
                     "powerdevilrc --group AC --group Display --key TurnOffDisplayWhenIdle false",
                     "powerdevilrc --group AC --group SuspendAndShutdown --key AutoSuspendAction 0"):
            self.user(f"kwriteconfig6 --notify --file {args}")
        # The part that locks the screen does not hear of it by itself. On a slow computer five
        # minutes may be over already, and behind a locked screen the desktop is not drawn.
        self.user("qdbus6 org.freedesktop.ScreenSaver /ScreenSaver org.kde.screensaver.configure; loginctl unlock-session")
        self._whole_desktop()

    def _whole_desktop(self):
        """Twice in some thirty starts the status bar came up without half its icons; keep the evidence of a third."""
        bus = "runuser -u bi -- env XDG_RUNTIME_DIR=/run/user/1000 busctl --user --no-legend list | grep -q org.kde.klipper"
        try:
            self.until(bus, 60)
        except GuestError:
            kept = self.dir.parent / f"bi-half-{int(time.time())}"
            files = "/home/bi/.config/plasma-org.kde.plasma.desktop-appletsrc /home/bi/.config/plasmashellrc"
            kept.with_suffix(".txt").write_text(self.run(f"ls -la --time-style=full-iso /home/bi/.config; cat {files}; journalctl -b --no-pager -o short-monotonic", check=False))
            self.screenshot(kept.with_suffix(".png"))
            raise GuestError(f"the status bar is not whole: see {kept}.txt")

    def wait_active(self, program, timeout=60):
        """Wait until a window of this program is in front, and give it time to take keys."""
        if not self._ask_kwin('if (workspace.activeWindow && String(workspace.activeWindow.resourceClass).includes("%s")) print("bi-window", 0, 0, 0, 0)' % program, timeout):
            raise GuestError(f"{program} did not come to the front")
        time.sleep(3 * SPEED)

    def window(self, caption, timeout=30) -> tuple[int, int, int, int] | None:
        """Where the window with this caption is, as KWin sees it: x, y, width, height."""
        return self._ask_kwin('for (const w of workspace.windowList()) if (w.caption == "%s" && !w.minimized) print("bi-window", ...'
                              '[w.frameGeometry.x, w.frameGeometry.y, w.frameGeometry.width, w.frameGeometry.height].map(Math.round))' % caption, timeout)

    def _ask_kwin(self, script, timeout) -> tuple[int, int, int, int] | None:
        self.run("cat > /tmp/find-window.js", stdin=script)
        deadline = time.time() + timeout * SPEED
        while time.time() < deadline:
            self.run("journalctl --rotate -q; journalctl --vacuum-time=1s -q", check=False)
            self.user("n=$(qdbus6 org.kde.KWin /Scripting org.kde.kwin.Scripting.loadScript /tmp/find-window.js find$RANDOM); "
                      "qdbus6 org.kde.KWin /Scripting/Script$n org.kde.kwin.Script.run; qdbus6 org.kde.KWin /Scripting/Script$n org.kde.kwin.Script.stop",
                      check=False)
            found = self.run("sleep 1; journalctl -b --no-pager -o cat | grep -oE 'bi-window( -?[0-9]+){4}' | tail -1", check=False)
            if found:
                return tuple(map(int, found.split()[1:]))
        return None

    def click(self, x, y):
        """Click at a point of the 1600x900 screen."""
        def send(*events):
            self.qmp("input-send-event", events=list(events))
            time.sleep(0.05 * SPEED)
        send({"type": "abs", "data": {"axis": "x", "value": x * 32767 // 1600}},
             {"type": "abs", "data": {"axis": "y", "value": y * 32767 // 900}})
        for down in (True, False):
            send({"type": "btn", "data": {"down": down, "button": "left"}})


def make_stick(path: Path, size=16 * 1000**3, iso: Path = None) -> Path:
    """A 16 GB USB stick with the ISO written to it."""
    subprocess.run(["cp", "--reflink=auto", str(iso or ISO), str(path)], check=True)
    os.truncate(path, size)
    return path
