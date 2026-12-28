"""Prepare the Brave profile that every new bi-os user starts with.

Brave installs the full uBlock Origin only after a click in its own settings, and
keeps several privacy choices where no policy reaches them. So this opens the
image's Brave once, makes those choices the way a person would, and leaves the
profile behind for build/stages/36-brave.sh to put in /etc/skel.
"""
import asyncio
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import websockets

UBLOCK = "jcokkipkhhgiakinbnnplhkdbjbgcgpe"  # as hosted by Brave
PORT = 9477
# Everything here can be changed again in Brave's settings.
PREFS = {
    # Privacy
    "webrtc.ip_handling_policy": "disable_non_proxied_udp",
    "brave.shields.fb_embed_default": False,
    "brave.shields.twitter_embed_default": False,
    "brave.top_site_suggestions_enabled": False,
    # Brave's own extras. Wallet, Leo, Rewards, News, Talk and VPN are switched off by policy.
    "brave.new_tab_page.show_stats": False,
    "brave.new_tab_page.show_rewards": False,
    "brave.new_tab_page.show_together": False,
    "brave.brave_ads.sponsored.enabled": False,
    "brave.ai_chat.show_toolbar_button": False,
    "brave.ai_chat.autocomplete_provider_enabled": False,
    "brave.ai_chat.context_menu_enabled": False,
    "brave.ai_chat.tab_organization_enabled": False,
    "brave.wallet.show_wallet_icon_on_toolbar": False,
    "brave.rewards.show_brave_rewards_button_in_location_bar": False,
    "brave.today.should_show_toolbar_button": False,
    "brave.show_side_panel_button": False,
    # The address bar takes all the room there is.
    "brave.location_bar_is_wide": True,
    # Passwords, addresses and cards are switched off by policy. That does not reach these.
    "credentials_enable_autosignin": False,
}
LISTS = ("easylist", "easyprivacy", "ublock-filters", "VIE-1")


class Tab:
    def __init__(self, url=None, kind=None):
        self.url, self.kind, self.count = url, kind, 0
        self.events = []

    async def __aenter__(self):
        if self.url:
            request = urllib.request.Request(f"http://127.0.0.1:{PORT}/json/new?{self.url}", method="PUT")
            info = json.load(urllib.request.urlopen(request))
        else:
            info = next(t for t in targets() if self.kind(t))
        self.socket = await websockets.connect(info["webSocketDebuggerUrl"], max_size=None)
        await asyncio.sleep(3 if self.url else 0)
        return self

    async def __aexit__(self, *_):
        await self.socket.close()

    async def call(self, method, **params):
        self.count += 1
        await self.socket.send(json.dumps({"id": self.count, "method": method, "params": params}))
        while True:
            answer = json.loads(await asyncio.wait_for(self.socket.recv(), 60))
            if answer.get("id") == self.count:
                return answer["result"]
            self.events.append(answer)

    async def js(self, code):
        """Run an async function body in the page and return what it returns."""
        result = await self.call("Runtime.evaluate", expression=f"(async()=>{{{code}}})().then(JSON.stringify)",
                                 awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in result:
            raise SystemExit(f"Brave refused a setting: {result['exceptionDetails']}\nwhile running: {code}")
        value = result["result"].get("value")
        return json.loads(value) if value else None


CR = "const cr = await import('chrome://resources/js/cr.js');"


def targets():
    return json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json"))


async def until(check, seconds, what):
    for _ in range(seconds * 2):
        if await check():
            return
        await asyncio.sleep(0.5)
    raise SystemExit(f"Brave: {what} did not happen")


async def add_ublock():
    async with Tab("brave://settings/extensions/v2") as tab:
        for _ in range(3):  # a download can fail
            await tab.js(f"{CR} globalThis.over = false; cr.sendWithPromise('enableExtensionManifestV2', '{UBLOCK}', true)"
                         ".catch(() => 0).then(() => { globalThis.over = true; });")
            # Brave asks once it has the extension, however long that takes. The question takes the focus from the page.
            await until(lambda: tab.js("return over || !document.hasFocus();"), 120, "downloading uBlock Origin")
            if not await tab.js("return over;"):
                await asyncio.sleep(2)  # it takes no answer in its first moment
                # Its safe answer has the focus; the other one is next to it.
                subprocess.run(["xdotool", "key", "--delay", "300", "Tab", "Return"], check=True)
            for _ in range(20):
                if any(UBLOCK in t["url"] for t in targets()):
                    break
                await asyncio.sleep(1)
            else:
                continue
            break
        else:
            raise SystemExit("Brave: installing uBlock Origin did not happen")
    async with Tab("brave://extensions") as tab:
        await tab.js(f"await chrome.developerPrivate.updateExtensionConfiguration({{extensionId: '{UBLOCK}', incognitoAccess: true}});"
                     f"await chrome.developerPrivate.updateExtensionConfiguration({{extensionId: '{UBLOCK}', pinnedToToolbar: true}});")


async def choose_settings():
    async with Tab("brave://settings/shields") as tab:
        for key, value in PREFS.items():
            done = await tab.js(f"return await new Promise(r => chrome.settingsPrivate.setPref({json.dumps(key)}, {json.dumps(value)}, '', r));")
            if not done:
                raise SystemExit(f"Brave no longer has the setting {key}")
        # uBlock Origin does the blocking; two blockers get in each other's way.
        await tab.js("chrome.send('setAdControlType', [false]); chrome.send('setCosmeticFilteringControlType', ['allow']);"
                     "chrome.send('setHttpsUpgradeControlType', ['block']);")
        blocking, https = await tab.js(f"{CR} return [await cr.sendWithPromise('isAdControlEnabled'),"
                                       "await cr.sendWithPromise('getHttpsUpgradeControlType')];")
        if blocking or https != "block":
            raise SystemExit(f"Shields did not take the settings: {blocking}, {https}")
    async with Tab("brave://settings/search") as tab:
        engines = await tab.js(f"{CR} return (await cr.sendWithPromise('getSearchEnginesList')).defaults;")
        duck = next(e for e in engines if e["name"] == "DuckDuckGo")
        await tab.js(f"chrome.send('setDefaultSearchEngine', [{json.dumps(duck['id'])}, 1, null]);"
                     f"chrome.send('setDefaultPrivateSearchEngine', [{json.dumps(duck['id'])}]);")


async def wait_for_lists(seconds):
    """Wait until uBlock Origin holds its lists, compiled."""
    await until(lambda: asyncio.to_thread(lambda: any(is_ublock(t) for t in targets())), 30, "opening uBlock Origin")
    async with Tab(kind=is_ublock) as page:
        missing = []
        for _ in range(seconds):
            missing = await page.js(
                "const b = globalThis.µBlock; if (!b?.readyToFilter) return ['itself'];"
                f"return {json.dumps(LISTS)}.filter(k => !(b.availableFilterLists[k]?.entryCount > 0));")
            if not missing:
                return
            await asyncio.sleep(1)
        raise SystemExit(f"uBlock Origin did not load: {', '.join(missing)}")


def is_ublock(target):
    return UBLOCK in target["url"] and target["type"] == "background_page"


async def report():
    async with Tab("brave://settings/search") as tab:
        engines = await tab.js(f"{CR} return (await cr.sendWithPromise('getSearchEnginesList')).defaults;")
        private = await tab.js(f"{CR} return await cr.sendWithPromise('getPrivateSearchEnginesList');")
        chosen = [[e["name"] for e in some if e["default"]] for some in (engines, private)]
        if chosen != [["DuckDuckGo"], ["DuckDuckGo"]]:
            raise SystemExit(f"DuckDuckGo is not the default search: {chosen}")


async def close():
    async with Tab("about:blank") as tab:
        await tab.call("Browser.close")


async def prepare():
    await until(lambda: asyncio.to_thread(alive), 40, "starting")
    await asyncio.sleep(4)
    await add_ublock()
    await choose_settings()
    await wait_for_lists(90)
    await asyncio.sleep(70)  # it writes the compiled lists out within a minute
    await report()
    await close()


async def check():
    """What counts is what a new session finds, with nothing left to download."""
    await until(lambda: asyncio.to_thread(alive), 40, "starting again")
    await wait_for_lists(20)
    await report()
    await close()


def tidy(path):
    """Settings that Brave's own pages do not offer, and marks that would tell this profile apart."""
    prefs = json.loads(path.read_text())
    brave = prefs["brave"]
    brave["always_show_bookmark_bar_on_ntp"] = False
    # The search box of the new tab page only knows Brave Search; the address bar uses DuckDuckGo.
    brave["brave_search"].update({"show-ntp-search": False, "show-ntp-chat": False})
    brave["new_tab_page"].update({"show_background_image": True, "show_branded_background_image": False})
    for name in ("enterprise_profile_guid", "gcm", "gaia_cookie", "brave_sync_v2", "sync", "sessions"):
        prefs.pop(name, None)
    prefs.get("google", {}).get("services", {}).pop("signin_scoped_device_id", None)
    prefs["profile"]["content_settings"]["exceptions"].pop("site_engagement", None)
    path.write_text(json.dumps(prefs))


def alive():
    try:
        return bool(targets())
    except OSError:
        return False


def no_proxy():
    """The debugging port is on this computer; no proxy on the way there."""
    urllib.request.install_opener(urllib.request.build_opener(urllib.request.ProxyHandler({})))
    os.environ["NO_PROXY"] = "127.0.0.1"


def run(command, steps):
    browser = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    asyncio.run(steps())
    browser.wait(30)


if __name__ == "__main__":
    no_proxy()
    run(sys.argv[1:], prepare)
    tidy(Path(os.environ["BI_PREFERENCES"]))
    run([*sys.argv[1:], "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost", "--proxy-server=direct://"], check)
    tidy(Path(os.environ["BI_PREFERENCES"]))
