"""Open the image's Brave as a brand-new user would, without a network, and report what it does.

Usage: unshare --mount --pid --fork --kill-child python3 brave_session.py ROOTFS WORKDIR
Prints one JSON object. Shares its way of talking to Brave with build/brave_profile.py.
"""
import asyncio
import http.server
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "build"))
import brave_profile as brave  # noqa: E402

PAGE = b"""<!doctype html><script>
const found = {};
const script = url => new Promise(done => {
    const s = document.createElement('script');
    s.src = url; s.onload = () => done('loaded'); s.onerror = () => done('failed'); document.head.append(s);
});
(async () => {
    const pc = new RTCPeerConnection({iceServers: [{urls: 'stun:stun.example.com'}]});
    found.webrtc = [];
    pc.onicecandidate = e => e.candidate && found.webrtc.push(e.candidate.candidate);
    pc.createDataChannel('x');
    await pc.setLocalDescription(await pc.createOffer());
    await script('https://media1.admicro.vn/core/admcore.js');
    await script('https://ad.doubleclick.net/ddm/trackclk/x.js');
    await new Promise(r => setTimeout(r, 3000));
    const canvas = document.createElement('canvas');
    canvas.getContext('2d').fillText('bi-os', 5, 10);
    Object.assign(found, {canvas: canvas.toDataURL(), privacySignal: navigator.globalPrivacyControl,
                          wallet: typeof window.ethereum, finished: true});
})();
</script>"""


class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *_):
        pass


def prepare(rootfs, work):
    def run(*args):
        subprocess.run([str(a) for a in args], check=True)
    root = work / "root"
    for name in ("root", "up", "tmp"):
        (work / name).mkdir(parents=True)
    run("mount", "--make-rprivate", "/")
    run("mount", "-t", "overlay", "overlay", "-o", f"lowerdir={rootfs},upperdir={work}/up,workdir={work}/tmp", root)
    run("mount", "-t", "proc", "proc", root / "proc")
    run("mount", "--rbind", "/dev", root / "dev")
    for folder in ("dev/shm", "tmp", "run"):
        run("mount", "-t", "tmpfs", "-o", "mode=1777", "tmpfs", root / folder)
    Path("/tmp/.X11-unix").mkdir(exist_ok=True)
    run("mount", "-t", "tmpfs", "-o", "mode=1777", "tmpfs", "/tmp/.X11-unix")
    (root / "tmp/.X11-unix").mkdir()
    run("mount", "--bind", "/tmp/.X11-unix", root / "tmp/.X11-unix")
    run("chroot", root, "useradd", "--create-home", "--uid", "1000", "bi")
    Path("/tmp/.X98-lock").unlink(missing_ok=True)
    os.environ["DISPLAY"] = ":98"
    subprocess.Popen(["Xvfb", ":98", "-screen", "0", "1400x900x24", "-nolisten", "tcp"], stderr=subprocess.DEVNULL)
    time.sleep(1.5)
    subprocess.Popen(["chroot", "--userspec=1000:1000", str(root), "/usr/bin/env", "-i", "PATH=/usr/bin", "HOME=/home/bi",
                      "DISPLAY=:98", "LANG=en_US.UTF-8", "/opt/brave.com/brave/brave", "--no-sandbox", "--disable-gpu",
                      "--password-store=basic", "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost",
                      f"--remote-debugging-port={brave.PORT}", "--remote-allow-origins=*"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


async def search(words):
    subprocess.run(["xdotool", "key", "ctrl+l"])
    await asyncio.sleep(1)
    subprocess.run(["xdotool", "type", "--delay", "40", words])
    subprocess.run(["xdotool", "key", "Return"])
    await brave.until(lambda: asyncio.to_thread(lambda: any(words.replace(" ", "+") in t["url"] for t in brave.targets())),
                      30, f"searching for {words}")


async def look():
    report = {}
    await brave.until(lambda: asyncio.to_thread(brave.alive), 40, "starting")
    await brave.until(lambda: asyncio.to_thread(lambda: any(brave.UBLOCK in t["url"] for t in brave.targets())), 30, "loading uBlock Origin")
    async with brave.Tab(kind=lambda t: brave.UBLOCK in t["url"] and t["type"] == "background_page") as page:
        await brave.until(lambda: page.js("return !!globalThis.µBlock?.readyToFilter;"), 30, "uBlock Origin getting ready")
        report["ublock"] = await page.js("return {ready: µBlock.readyToFilter, rules: Object.fromEntries("
                                         "µBlock.selectedFilterLists.map(k => [k, µBlock.availableFilterLists[k]?.entryCount ?? 0]))};")
    async with brave.Tab("about:blank") as tab:
        blocked = []
        await tab.call("Network.enable")
        await tab.call("Page.navigate", url="http://localhost:8098/")
        await brave.until(lambda: tab.js("return typeof found !== 'undefined' && !!found.finished;"), 40, "the test page")
        report["page"] = await tab.js("return found;")
        blocked += [e["params"]["errorText"] for e in tab.events if e.get("method") == "Network.loadingFailed"]
        report["blocked"] = blocked
    await search("words in a normal window")
    subprocess.run(["xdotool", "key", "ctrl+shift+n"])
    await asyncio.sleep(4)
    await search("words in a private window")
    everything = brave.targets()
    report["searches"] = sorted(t["url"] for t in everything if "words" in t["url"])
    report["ublock_pages"] = sum(brave.UBLOCK in t["url"] for t in everything)
    return report


if __name__ == "__main__":
    brave.no_proxy()
    prepare(Path(sys.argv[1]), Path(sys.argv[2]))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 8098), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(json.dumps(asyncio.run(look())))
