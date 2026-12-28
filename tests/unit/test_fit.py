"""The screen fits the phone or computer that connects, and gets its own size back."""
import json
import os
import re
import subprocess
import threading
import time

import pytest

from bi_rdp import fit

# As lamco-rdp-server 1.4.6 writes them with --log-format compact.
INITIAL = ('2026-12-24T15:09:12.330008Z DEBUG ironrdp_acceptor::connection: Received ConnectInitial {{ conference_create_request: ConferenceCreateRequest {{ gcc_blocks: ClientGccBlocks '
           '{{ core: ClientCoreData {{ version: RdpVersion(524305), desktop_width: {}, desktop_height: {}, color_depth: Bpp8, sec_access_sequence: Del, client_name: "{}", keyboard_type: KeyboardType(4), '
           'optional_data: ClientCoreOptionalData {{ server_selected_protocol: Some(SecurityProtocol(SSL)), desktop_physical_width: {}, desktop_physical_height: {}, desktop_orientation: Some(0), '
           'desktop_scale_factor: {}, device_scale_factor: Some(100) }} }} }} }} }}')
REQUEST = '2026-12-24T15:09:12.268449Z DEBUG ironrdp_acceptor::connection: Received ConnectionRequest { nego_data: Some(Cookie(Cookie("%s"))), flags: RequestFlags(0x0) }'
ACCEPTED = "2026-12-24T15:09:12.372454Z  INFO lamco_rdp_server::login: Login accepted: the desktop isn't ready, so the client sees why"
SHOWING = "2026-12-24T15:09:12.372454Z  INFO lamco_rdp_server::login: Login accepted: showing the desktop"
ATTACHED = "2026-12-24T15:09:14.858579Z  INFO lamco_rdp_server::server::attach: Desktop attached: libei/EIS server serving the desktop"
RELEASED = "2026-12-24T15:19:14.858579Z  INFO lamco_rdp_server::server::display_handler: Desktop capture released"
SCALES = "2026-12-24T15:09:13.858579Z  INFO lamco_rdp_server::session::strategies::libei: [libei] The pointer follows the scale of the monitor"
TURNED = "2026-12-24T15:11:13.858579Z  INFO lamco_rdp_server::server::display_handler: The client's screen is now {}x{}"
SIGNED_IN = "2026-12-24T15:09:12.474828Z  INFO lamco_rdp_server::server: A client has signed in: requesting the desktop session"


def as_a_service(line):
    """The same as its service writes it: with colours, moved in, and a comma more."""
    when, level, where, text = re.fullmatch(r"(\S+) +(\w+) ([\w:]+): (.*)", line).groups()
    text = text.replace("Received ", "Received, \x1b[34m", 1)
    return f"  \x1b[2m{when}\x1b[0m \x1b[34m{level:>5}\x1b[0m \x1b[1;34m{where}\x1b[0m\x1b[34m: \x1b[34m{text}\x1b[0m\n"


def initial(width, height, name="iPhone", mm=None, scale=None):
    some = lambda value: "None" if value is None else f"Some({value})"
    return INITIAL.format(width, height, name, *(some(side) for side in mm or (None, None)), some(scale))


def device(width, height, mm=None, scale=100):
    return fit.Device(width, height, mm, scale)


IPHONE = device(2556, 1179)


class Screen:
    """kscreen-doctor with one monitor. Like the real one it numbers the modes anew after each change,
    says nothing in its exit code, and does not tell the modes that were added from the others in its JSON."""

    def __init__(self, size=(1920, 1080), refresh=59.94, scale=1.0, refuses=(), **more):
        self.own = [(3840, 2160, 60.0), (1920, 1080, 60.0), (1920, 1080, 59.94), (1280, 720, 60.0)]
        self.custom, self.now, self.scale, self.refuses = [], (*size, refresh), scale, refuses
        self.dark = False
        self.deaf = 0  # that many wishes are not heard: a monitor without a signal, or one that is waking up
        self.asked = []
        self.more, self.turn, self.changes = {"rotation": 1, "enabled": True, "connected": True, "priority": 1, **more}, 0, []

    def modes(self):
        listed = self.own + self.custom
        at = self.turn % len(listed)
        return {str(i + 1): m for i, m in enumerate(listed[at:] + listed[:at])}

    def __call__(self, *words):
        self.asked.append(words)
        if words == ("-j",):
            modes = self.modes()
            return json.dumps({"outputs": [{"name": "eDP-1", "enabled": False, "connected": True, "priority": 0, "modes": []},
                                           {"name": "DP-2", "scale": self.scale, "currentModeId": next(i for i, m in modes.items() if m == self.now),
                                            "modes": [{"id": i, "refreshRate": m[2], "size": {"width": m[0], "height": m[1]}} for i, m in modes.items()], **self.more}]})
        if words == ("--dpms", "on"):
            self.dark = False
            return ""
        if words == ("-o",):
            return ("\x1b[01;32mOutput: \x1b[0;0m1 eDP-1 a\n\tCustom modes: None\n\x1b[01;32mOutput: \x1b[0;0m2 DP-2 b\n\tenabled\n\tCustom modes:\n"
                    + "".join(f"\t\t{i}: {w}x{h}@{r:.2f}\n" for i, (w, h, r) in enumerate(self.custom)) + "\tGeometry: 0,0 1x1\n")
        modes = self.modes()
        for word in words:
            what = re.fullmatch(r"output\.DP-2\.(\w+)\.(.+)", word)
            assert what, word
            self.changes.append(word)
            if self.deaf:
                self.deaf -= 1
                continue
            if what[1] == "addCustomMode":
                width, height, rate, _ = what[2].split(".")
                self.custom.append((int(width), int(height), int(rate) / 1000))
            elif what[1] == "removeCustomMode":
                assert self.custom[int(what[2])] != self.now, "the mode in use"
                del self.custom[int(what[2])]
            elif what[1] == "mode":
                # by its number, or as "1560x720@60"
                mode = modes.get(what[2]) or next((m for m in modes.values() if f"{m[0]}x{m[1]}@{round(m[2])}" == what[2]), None)
                if mode and mode[:2] not in self.refuses:
                    self.now = mode
            elif what[1] == "scale":
                self.scale = float(what[2])
        self.turn += 1
        return ""


@pytest.fixture
def kept(tmp_path):
    return tmp_path / "state/screen.json"


# --- which size
@pytest.mark.parametrize("asked, size", [
    (device(2556, 1179), (1560, 720)),   # iPhone 15 and 16, every pixel
    (device(2532, 1170), (1560, 720)),   # iPhone 12 to 14
    (device(2796, 1290), (1560, 720)),   # the large ones
    (device(852, 393), (1560, 720)),     # the same phone, counted in points: a desktop needs more
    (device(1179, 2556), (720, 1560)),   # held upright
    (device(2208, 1179), (1352, 720)),   # without the edges at the camera and the corners
    (device(2400, 1080), (1600, 720)),   # most Android phones
    (device(2340, 1080), (1560, 720)),   # Samsung
    (device(2520, 1080), (1680, 720)),   # Sony
    (device(2640, 1080), (1760, 720)),   # one that folds
    (device(2160, 1080), (1440, 720)),
    (device(1334, 750, (104, 58), 200), (1280, 720)),    # iPhone SE has the shape of a monitor; its millimetres tell
    (device(2400, 1080, (155, 70), 300), (1600, 720)),
])
def test_a_phone_gets_its_shape_and_a_picture_large_enough_to_read(asked, size):
    first = fit.plans(asked, (1920, 1080))[0]
    assert first == (*size, 1)
    assert abs(size[0] / size[1] / (asked.width / asked.height) - 1) < .01


@pytest.mark.parametrize("asked, plan", [
    (device(1920, 1080), (1920, 1080)),
    (device(1366, 768), (1360, 768)),               # what a mode can be: a multiple of eight, and no larger
    (device(2560, 1440, (597, 336)), (2560, 1440)),
    (device(2880, 1800, (302, 189), 200), (2880, 1800)),
    (device(1920, 1080, (309, 174), 125), (1920, 1080)),
    (device(2560, 1080, (798, 335)), (2560, 1080)),  # wide monitors are no phones
    (device(3440, 1440), (3440, 1440)),
    (device(2560, 1080), (2560, 1080)),
    (device(3840, 1600), (3840, 1600)),
    (device(1900, 950, (527, 296)), (1896, 950)),    # a window in the shape of a phone, on a monitor
    (device(1280, 1024), (1280, 1024)),
    (device(1920, 1080, None, 300), (1920, 1080)),
    (device(3840, 2160, (600, 340), 150), (3840, 2160)),
    (device(1920, 1080, (1000, 1000)), (1920, 1080)),  # millimetres that cannot be true
])
def test_a_computer_gets_exactly_the_points_it_has(asked, plan):
    assert fit.plans(asked, (1920, 1080))[0] == (*plan, 1)


# The server of bi-os puts the pointer in the right place at any scale. The one of its maker does not.
@pytest.mark.parametrize("asked, plan", [
    (device(2556, 1179), (2552, 1178, 1.6333)),    # an iPhone gets every point it has, and all is as large as before
    (device(1179, 2556), (1176, 2556, 1.6333)),
    (device(2868, 1320), (2864, 1320, 1.8333)),
    (device(2400, 1080), (2400, 1080, 1.5)),
    (device(852, 393), (1560, 720, 1)),            # it says less than it has: nothing to gain
    (device(1600, 756), (1520, 720, 1)),
])
def test_a_phone_on_a_quick_line_gets_a_picture_as_sharp_as_its_screen(asked, plan):
    sharp = fit.plans(asked, (1920, 1080), near=True, scales=True)
    assert (*sharp[0][:2], round(sharp[0].scale, 4)) == plan
    # A monitor may refuse so many points. Then, and on a slow line, it is the light one.
    light = fit.plans(asked, (1920, 1080), near=False, scales=True)
    assert light[0].scale == 1 and min(light[0][:2]) == 720 and sharp[-1] == light[0]
    assert fit.plans(asked, (1920, 1080), near=True, scales=False) == light


@pytest.mark.parametrize("asked, scale", [
    (device(1920, 1080), 1), (device(1920, 1080, (309, 174), 125), 1.25), (device(2880, 1800, (302, 189), 200), 2),
    (device(3840, 2160, (600, 340), 150), 1.5),
    (device(1920, 1080, None, 300), 1.5),          # but a desktop needs 720 lines
    (device(1366, 768, None, 150), 1.0667),
])
def test_a_computer_gets_the_text_as_large_as_it_has_it(asked, scale):
    assert round(fit.plans(asked, (1920, 1080), scales=True)[0].scale, 4) == scale


def test_kwin_can_keep_every_scale_exactly():
    """It counts in steps of 1/120, and an answer that differs from the question would be asked for again and again."""
    for short in range(900, 1440, 7):
        step = fit.plans(device(short * 2, short), (1920, 1080), near=True, scales=True)[0].scale * 120
        assert abs(step - round(step)) < 1e-9


def ss(*lines):
    return "\n".join(f"0 0 192.168.1.10:3389 192.168.1.{n}:51234 cubic wscale:7,10 rto:204 rtt:{rtt}/1.5 bytes_acked:{sent} segs_out:9 minrtt:{low}"
                     for n, (rtt, low, sent) in enumerate(lines))


@pytest.mark.parametrize("said, delay", [
    (ss((9.5, 3.1, 90_000)), 3.1),
    (ss((1.0, 0.1, 300), (80.0, 41.5, 90_000)), 41.5),   # somebody knocks from nearby while the owner is on the road
    ("", None), ("Error: an inet address is expected", None), ("0 0 a b cubic rtt:1/1", None),
])
def test_how_quick_the_line_is(said, delay):
    assert fit.delay(said) == delay


@pytest.mark.parametrize("asked, monitor, second", [
    (device(2560, 1440), (1920, 1080), (1920, 1080)),
    (device(2880, 1800, None, 200), (1920, 1080), (1728, 1080)),
    (device(1280, 1024), (1366, 768), (960, 768)),
])
def test_a_monitor_that_cannot_do_it_is_offered_the_same_shape_in_its_own_size(asked, monitor, second):
    assert fit.plans(asked, monitor)[1][:2] == second


def test_a_tablet_gets_its_shape_in_the_size_of_the_monitor():
    assert fit.plans(device(2360, 1640), (1920, 1080)) == [(1552, 1080, 1)]


def test_nothing_is_larger_than_the_server_can_send():
    for asked in (device(5120, 2880), device(7680, 4320, None, 250), device(5120, 2160)):
        width, height, _ = fit.plans(asked, (3840, 2160))[0]
        assert width * height <= 3840 * 2400 and abs(width / height / (asked.width / asked.height) - 1) < .01


@pytest.mark.parametrize("asked", [(0, 0), (1, 9000), (60000, 27000), (100, 50)])
def test_nonsense_changes_nothing(asked, kept):
    screen = Screen()
    assert fit.plans(device(*asked), (1920, 1080)) == []
    assert fit.adapt(device(*asked), screen, kept) is None and screen.changes == []


# --- who asks
@pytest.mark.parametrize("written", [str, as_a_service])
def test_only_who_has_signed_in_changes_the_screen(written):
    said = fit.Guests()
    assert said.read(written(initial(2556, 1179, mm=(140, 65), scale=300))) is None
    assert said.read(written(ACCEPTED)) is None and said.read(written(SIGNED_IN)) is None
    # Not before the server has the desktop: it would go on using the size it asked for at first,
    # and the pointer would not get past that.
    assert said.read(written(ATTACHED)) == (2556, 1179, (140, 65), 300)
    assert said.read(written(ATTACHED)) is None


@pytest.mark.parametrize("written", [str, as_a_service])
def test_a_phone_that_is_turned_and_a_window_that_is_pulled_larger(written):
    said = fit.Guests()
    assert said.read(written(TURNED.format(300, 300))) is None
    for line in (initial(2556, 1179, mm=(140, 65), scale=300), ACCEPTED, SIGNED_IN):
        said.read(written(line))
    # It does not see the desktop yet, but when it does, it is held upright.
    assert said.read(written(TURNED.format(1179, 2556))) is None
    assert said.read(written(ATTACHED)) == (1179, 2556, (65, 140), 300) and not said.turned
    said.read(written(TURNED.format(2556, 1179)))
    assert said.read(written(TURNED.format(1179, 2556))) == (1179, 2556, (65, 140), 300) and said.turned
    assert said.read(written(TURNED.format(2556, 1179))) == (2556, 1179, (140, 65), 300)
    for line in (initial(1280, 800, "laptop", scale=125), SHOWING):
        said.read(written(line))
    assert not said.turned
    assert said.read(written(TURNED.format(1100, 700))) == (1100, 700, None, 125)
    said.read(written(RELEASED))
    assert said.read(written(TURNED.format(300, 300))) is None


@pytest.mark.parametrize("written", [str, as_a_service])
def test_whether_the_server_knows_about_scales(written):
    said = fit.Guests()
    said.read(written(ATTACHED))
    assert not said.scales
    said.read(written(SCALES))
    assert said.scales


def test_only_the_last_of_many_wishes_is_fulfilled():
    """A window that is pulled larger says so all the time."""
    out, into = os.pipe()
    done = []

    def write():
        for text in ("one\ntw", "o\nthree\n", None, "four\n"):
            os.write(into, text.encode()) if text else time.sleep(.5)
        time.sleep(.3)
        os.close(into)
    writer = threading.Thread(target=write)
    writer.start()
    fit.watch(out, lambda line: line or None, done.append, lambda: .1)
    writer.join()
    assert done == ["three", "four"]


def test_the_next_one_finds_the_desktop_there_until_it_is_released():
    said = fit.Guests()
    for line in (initial(2556, 1179), ACCEPTED, SIGNED_IN, ATTACHED):
        said.read(line)
    assert said.read(initial(1280, 800, "laptop")) is None
    assert said.read(SHOWING) == (1280, 800, None, 100)  # an old client says no more
    assert said.read(RELEASED) is None
    said.read(initial(2400, 1080))
    assert said.read(ACCEPTED) is None and said.read(ATTACHED)[:2] == (2400, 1080)


def test_whoever_only_knocks_does_not_get_the_desktop_of_another():
    said = fit.Guests()
    said.read(initial(2556, 1179))
    assert said.read(ATTACHED) is None


@pytest.mark.parametrize("line", [REQUEST % ("x INFO lamco_rdp_server::login: Login accepted"), initial(9, 9, "Login accepted"), "lamco_rdp_server::login: Login accepted", ""])
def test_a_stranger_cannot_say_so_himself(line):
    said = fit.Guests()
    said.read(initial(2556, 1179))
    assert said.read(line) is None and said.read(ATTACHED) is None


def test_the_name_of_a_device_is_not_taken_for_its_size():
    said = fit.Guests()
    said.read(initial(2556, 1179, "core: ClientCoreData { version: RdpVersion(1), desktop_width: 7, desktop_height: 7,"))
    said.read(ACCEPTED)
    assert said.read(ATTACHED)[:2] == (2556, 1179)


# --- the screen
def test_a_phone_comes_and_goes(kept):
    screen = Screen(scale=1.25)
    assert fit.adapt(IPHONE, screen, kept)[:2] == (1560, 720)
    assert screen.now == (1560, 720, 60.0) and screen.scale == 1
    fit.undo(screen, kept)
    # Not some other mode of that size: a monitor can have it at 60 and at 59.94.
    assert screen.now == (1920, 1080, 59.94) and screen.scale == 1.25 and screen.custom == []
    assert not kept.exists()


def test_the_guest_does_not_wait_for_needless_questions(kept):
    """Each start of kscreen-doctor takes a tenth of a second and more, and the guest looks at the wrong size meanwhile."""
    screen = Screen()
    fit.adapt(IPHONE, screen, kept)
    until = next(i for i, words in enumerate(screen.asked) if any(".mode." in word for word in words))
    assert until == 4, screen.asked[:until]  # light, what is there, what was added by hand, add the size
    screen.asked.clear()
    fit.adapt(device(1179, 2556), screen, kept, turned=True)
    assert next(i for i, words in enumerate(screen.asked) if any(".mode." in word for word in words)) == 2


def test_only_the_wish_of_somebody_who_goes_on_wishing_waits():
    """Turning and pulling say a lot of sizes one after the other. Whoever has just come has one."""
    reader, writer = os.pipe()
    done, began = [], time.monotonic()
    os.write(writer, b"came\n")
    thread = threading.Thread(target=fit.watch, args=(reader, lambda line: (IPHONE if line == "came" else device(700, 900)), lambda asked: done.append((asked, time.monotonic() - began)), lambda: .3 if len(done) else 0))
    thread.start()
    time.sleep(.15)
    assert [asked for asked, _ in done] == [IPHONE]
    os.write(writer, b"turned\n")
    time.sleep(.15)
    assert len(done) == 1
    time.sleep(.3)
    assert len(done) == 2
    os.close(writer)
    thread.join(2)


class Animations:
    """How long KDE's own movements take, as a factor. None: nobody has set it."""

    def __init__(self, value):
        self.value, self.writes = value, 0

    def __call__(self, *new):
        if new:
            self.value, self.writes = new[0], self.writes + 1
        return self.value


@pytest.mark.parametrize("before", [None, "1.5"])
def test_nothing_glides_into_view_on_a_phone(kept, before):
    """A menu that fades in takes a dozen pictures, and the one that counts comes last."""
    screen, animations = Screen(), Animations(before)
    fit.adapt(IPHONE, screen, kept)
    fit.calm(IPHONE, animations, kept)
    assert animations.value == "0"
    fit.adapt(device(1179, 2556), screen, kept, turned=True)
    fit.calm(device(1179, 2556), animations, kept)
    fit.adapt(IPHONE, screen, kept)
    fit.calm(IPHONE, animations, kept)  # comes back before the desktop was released
    assert animations.value == "0"
    fit.undo(screen, kept, animations)
    assert animations.value == before


def test_a_computer_keeps_the_movements(kept):
    screen, animations = Screen(), Animations("1.5")
    fit.adapt(device(1920, 1200), screen, kept)
    fit.calm(device(1920, 1200), animations, kept)
    fit.undo(screen, kept, animations)
    assert animations.value == "1.5" and not animations.writes


def test_the_movements_come_back_after_a_power_cut_and_without_the_monitor(kept):
    screen, animations = Screen(), Animations("0.5")
    fit.adapt(IPHONE, screen, kept)
    fit.calm(IPHONE, animations, kept)
    screen.more["connected"] = False
    fit.undo(screen, kept, animations)
    assert animations.value == "0.5"
    screen.more["connected"] = True
    fit.undo(screen, kept, animations)
    assert (animations.value, screen.now) == ("0.5", (1920, 1080, 59.94)) and not kept.exists()


def test_a_desktop_that_is_too_busy_to_answer_is_asked_again():
    said, asked = [], []

    def change():
        asked.append(1)
        if len(asked) < 3:
            raise subprocess.TimeoutExpired("kscreen-doctor", 15)
        return "done"

    assert fit.patiently(change, said.append, pause=0) == "done" and not said
    asked.clear()
    assert fit.patiently(lambda: asked.append(1) or {}["gone"], said.append, pause=0) is None
    assert len(asked) == 3 and "KeyError" in said[0]


def test_a_dark_screen_is_lit_for_a_guest(kept):
    """It goes dark a minute after the last guest has left. KWin wakes it for a mouse, but not for a finger, and
    whoever came with a phone saw black."""
    for guest in (IPHONE, device(1920, 1080)):
        screen = Screen()
        screen.dark = True
        fit.adapt(guest, screen, kept)
        assert not screen.dark
        fit.undo(screen, kept)
    # Not when a phone is turned: then it is lit, or somebody has switched it off on purpose.
    screen.dark = True
    fit.adapt(IPHONE, screen, kept, turned=True)
    assert screen.dark


def test_a_laptop_comes_and_goes(kept):
    screen = Screen()
    assert fit.adapt(device(2880, 1800, (302, 189), 200), screen, kept)[:2] == (2880, 1800)
    assert screen.now == (2880, 1800, 60.0) and screen.scale == 1
    fit.undo(screen, kept)
    assert screen.now == (1920, 1080, 59.94) and screen.scale == 1 and screen.custom == []


def test_a_phone_with_a_sharp_picture_comes_turns_and_goes(kept):
    screen = Screen(scale=1.25)
    sharp = {"near": True, "scales": True}
    assert fit.adapt(IPHONE, screen, kept, **sharp)[:2] == (2552, 1178)
    assert screen.now == (2552, 1178, 60.0) and round(screen.scale, 3) == 1.633
    screen.changes.clear()
    assert fit.adapt(IPHONE, screen, kept, **sharp) is None and screen.changes == []
    fit.adapt(device(1179, 2556), screen, kept, **sharp)
    assert screen.now == (1176, 2556, 60.0) and round(screen.scale, 3) == 1.633
    fit.undo(screen, kept)
    assert screen.now == (1920, 1080, 59.94) and screen.scale == 1.25 and screen.custom == []


def test_an_echo_is_not_taken_for_a_wish(kept):
    """The second guest gets the desktop in the size of the first at first. Some clients then say that this is
    the size of their screen, before they learn of the change."""
    screen = Screen()
    fit.adapt(device(2560, 1440), screen, kept)
    assert fit.adapt(IPHONE, screen, kept)[:2] == (1560, 720)
    assert fit.adapt(device(2560, 1440), screen, kept, turned=True) is None and screen.now[:2] == (1560, 720)
    # Once it has said something of its own, it may wish for that size too.
    assert fit.adapt(device(1179, 2556), screen, kept, turned=True)[:2] == (720, 1560)
    assert fit.adapt(device(2560, 1440), screen, kept, turned=True)[:2] == (2560, 1440)
    # Whoever signs in with that size means it.
    fit.adapt(IPHONE, screen, kept)
    assert fit.adapt(device(2560, 1440), screen, kept)[:2] == (2560, 1440)


def test_a_window_that_is_pulled_larger_leaves_no_trail_of_sizes(kept):
    # Also with a computer whose screen is like this one, where there was nothing to do at first.
    screen = Screen()
    screen.custom = [(1000, 700, 60.0)]
    assert fit.adapt(device(1920, 1080), screen, kept) is None and screen.changes == []
    for width in (1500, 1400, 1300, 1200):
        fit.adapt(device(width, 800), screen, kept)
    assert screen.now[:2] == (1200, 800) and len(screen.custom) == 2
    fit.undo(screen, kept)
    assert screen.now == (1920, 1080, 59.94) and screen.custom == [(1000, 700, 60.0)] and not kept.exists()


def test_a_second_device_does_not_make_the_first_the_normal_state(kept):
    screen = Screen()
    fit.adapt(IPHONE, screen, kept)
    assert fit.adapt(device(1366, 768), screen, kept)[:2] == (1360, 768)
    assert fit.adapt(device(1920, 1080), screen, kept)[:2] == (1920, 1080)
    fit.undo(screen, kept)
    assert screen.now == (1920, 1080, 59.94) and screen.custom == []


def test_modes_that_the_user_has_added_stay(kept):
    screen = Screen()
    screen.custom = [(1024, 600, 60.0), (1560, 720, 60.0)]
    assert fit.adapt(IPHONE, screen, kept)[:2] == (1560, 720)
    assert fit.adapt(device(1366, 768), screen, kept)
    fit.undo(screen, kept)
    assert screen.custom == [(1024, 600, 60.0), (1560, 720, 60.0)] and screen.now == (1920, 1080, 59.94)


def test_a_monitor_that_refuses_gets_the_next_best(kept):
    screen = Screen(refuses=[(2560, 1600)])
    assert fit.adapt(device(2560, 1600), screen, kept)[:2] == (1728, 1080)
    fit.undo(screen, kept)
    assert screen.now == (1920, 1080, 59.94) and screen.custom == []


def test_a_monitor_that_refuses_everything_keeps_what_it_has(kept):
    screen = Screen(refuses=[(1560, 720)], scale=1.5)
    assert fit.adapt(IPHONE, screen, kept) is None
    assert screen.now == (1920, 1080, 59.94) and screen.scale == 1.5
    fit.undo(screen, kept)
    assert screen.custom == [] and not kept.exists()


@pytest.mark.parametrize("more", [{"rotation": 2}, {"enabled": False}, {"connected": False}])
def test_a_turned_or_missing_monitor_is_left_alone(kept, more):
    screen = Screen(**more)
    assert fit.adapt(IPHONE, screen, kept) is None
    assert screen.changes == [] and not kept.exists()


def test_after_a_power_cut_the_next_start_puts_it_right(kept):
    # KWin remembers the last mode; the monitor may not even show it.
    screen = Screen()
    fit.adapt(IPHONE, screen, kept)
    later = Screen()
    later.custom, later.now = screen.custom, screen.now
    fit.undo(later, kept)
    assert later.now == (1920, 1080, 59.94) and later.custom == []


@pytest.mark.parametrize("text", [None, "", "{", "[]", '{"name": "DP-9", "mode": [1, 2, 3], "scale": 1, "custom": []}'])
def test_nothing_to_undo(kept, text):
    screen = Screen()
    if text is not None:
        kept.parent.mkdir()
        kept.write_text(text)
    fit.undo(screen, kept)
    assert screen.changes == []


def test_the_scale_of_a_phone_does_not_stay_when_the_monitor_does_not_listen(kept):
    """It had no signal, as it could not show the size of the phone. KWin gave it its own size back, but not the scale, and what
    there was before was forgotten: text at 163 % from then on, over every restart (reported 2026-12-26)."""
    screen = Screen()
    fit.adapt(IPHONE, screen, kept, near=True, scales=True)
    assert screen.scale > 1.6
    screen.now, screen.deaf = (1920, 1080, 59.94), 1
    fit.undo(screen, kept, pause=0)
    assert screen.scale == 1 and screen.custom == [] and not kept.exists()


def test_what_there_was_is_remembered_until_it_is_there_again(kept):
    screen = Screen(scale=1.25)
    fit.adapt(IPHONE, screen, kept, near=True, scales=True)
    screen.deaf = 1000
    fit.undo(screen, kept, pause=0)
    assert kept.exists()
    screen.deaf = 0
    fit.undo(screen, kept, pause=0)
    assert screen.scale == 1.25 and screen.now == (1920, 1080, 59.94) and not kept.exists()


def test_a_scale_that_an_earlier_version_left_behind_is_not_taken_for_the_users_own(kept):
    screen = Screen(scale=196 / 120)
    fit.adapt(device(1920, 1080), screen, kept, scales=True)
    fit.undo(screen, kept, pause=0)
    assert screen.scale == 1
    # Nor does it need a guest to be put right
    screen = Screen(scale=196 / 120)
    fit.undo(screen, kept, pause=0)
    assert screen.scale == 1 and screen.now == (1920, 1080, 59.94)


@pytest.mark.parametrize("scale", [1, 1.05, 1.25, 1.5, 1.6, 1.65, 1.75, 2, 2.35])
def test_a_scale_that_people_can_choose_is_their_own(kept, scale):
    screen = Screen(scale=round(scale * 120) / 120)
    fit.undo(screen, kept, pause=0)
    assert screen.changes == []


# --- the monitor of this computer
def test_the_monitor_is_dark_from_before_it_is_changed_until_it_has_its_own_size_again(kept, tmp_path):
    dark, seen = tmp_path / "bi-screen/dark", []
    screen = Screen()

    def run(*words):
        if words not in (("-j",), ("-o",)):
            seen.append((dark.exists(), words[0]))
        return screen(*words)

    fit.darken(dark, tmp_path / "keep-lit")
    fit.adapt(IPHONE, run, kept)
    fit.undo(run, kept, pause=0, dark=dark)
    assert seen and all(was_dark for was_dark, _ in seen)
    assert not dark.exists() and screen.now == (1920, 1080, 59.94)


def test_the_monitor_is_lit_again_whatever_happens(kept, tmp_path):
    dark = tmp_path / "dark"
    dark.touch()

    def broken(*words):
        raise subprocess.TimeoutExpired("kscreen-doctor", 15)

    kept.parent.mkdir()
    kept.write_text('{"name": "DP-2", "mode": [1920, 1080, 60], "scale": 1, "custom": []}')
    with pytest.raises(subprocess.TimeoutExpired):
        fit.undo(broken, kept, pause=0, dark=dark)
    assert not dark.exists() and kept.exists()


def test_whoever_wants_to_see_it_at_the_computer_too_can(tmp_path):
    (tmp_path / "keep-lit").touch()
    fit.darken(tmp_path / "bi-screen/dark", tmp_path / "keep-lit")
    assert not (tmp_path / "bi-screen/dark").exists()


def test_another_monitor_at_the_same_socket_is_not_asked_for_ever(kept):
    kept.parent.mkdir()
    kept.write_text('{"name": "DP-2", "mode": [5120, 2880, 60], "scale": 1, "custom": []}')
    screen = Screen()
    fit.undo(screen, kept)
    assert screen.now == (1920, 1080, 59.94) and not kept.exists()


def test_the_pointer_of_an_uncorrected_server_is_only_right_at_a_scale_of_one(kept):
    # On KDE it sends the pointer to the point of the picture, which is another one of the desktop.
    screen = Screen(scale=1.5)
    assert fit.adapt(device(1920, 1080, None, 150), screen, kept)[:2] == (1920, 1080)
    assert screen.scale == 1
    fit.undo(screen, kept)
    assert screen.scale == 1.5 and screen.now == (1920, 1080, 59.94)


# --- the pointer
def test_the_server_does_not_paint_a_second_pointer(tmp_path):
    fit.prepare(tmp_path, "plasmashell 6.6.7\n")
    file = tmp_path / "KDE Plasma 6.6.7.json"
    record = json.loads(file.read_text())
    assert record["compositor"] == "KDE Plasma 6.6.7" and record["detected_transform"] == "none"
    assert set(record) == {"output_label", "compositor", "detected_transform", "detected_at"}
    file.write_text("what the server has found out itself")
    fit.prepare(tmp_path, "plasmashell 6.6.7\n")
    assert file.read_text() == "what the server has found out itself"
    fit.prepare(tmp_path / "new", "plasmashell 6.7.1\n")
    assert [f.name for f in (tmp_path / "new").iterdir()] == ["KDE Plasma 6.7.1.json"]


@pytest.mark.parametrize("said", ["", "plasmashell ../../x\n", "error\n"])
def test_without_a_version_nothing_is_written(tmp_path, said):
    fit.prepare(tmp_path / "there", said)
    assert not (tmp_path / "there").exists()
