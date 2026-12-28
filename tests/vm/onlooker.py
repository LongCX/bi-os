"""A program that wants the picture of a shared screen without having been given it.

It connects to PipeWire by itself, asks for the desktop's picture by name, and says what
becomes of that: "waiting" while nobody connects it, "streaming" once the picture flows."""
import ctypes
import json
import subprocess

shared = next(thing["info"]["props"]["object.serial"] for thing in json.loads(subprocess.check_output("pw-dump"))
              if thing["type"].endswith("Node") and thing["info"]["props"].get("media.class") == "Stream/Output/Video")
pw = ctypes.CDLL("libpipewire-0.3.so.0")
for name in ("pw_main_loop_new", "pw_main_loop_get_loop", "pw_properties_new_string", "pw_stream_new_simple", "pw_stream_state_as_string"):
    getattr(pw, name).restype = ctypes.c_void_p
STATE = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_char_p)


@STATE
def changed(_data, _old, new, error):
    print({-1: "error", 0: "unconnected", 1: "connecting", 2: "waiting", 3: "streaming"}.get(new, new), (error or b"").decode(), flush=True)


class Events(ctypes.Structure):
    _fields_ = [("version", ctypes.c_uint32), ("destroy", ctypes.c_void_p), ("state_changed", STATE), ("rest", ctypes.c_void_p * 10)]


pw.pw_init(None, None)
loop = ctypes.c_void_p(pw.pw_main_loop_new(None))
wish = ctypes.c_void_p(pw.pw_properties_new_string(f"media.type=Video media.category=Capture media.role=Screen target.object={shared}".encode()))
events = Events(version=2, state_changed=changed)
stream = ctypes.c_void_p(pw.pw_stream_new_simple(ctypes.c_void_p(pw.pw_main_loop_get_loop(loop)), b"onlooker", wish, ctypes.byref(events), None))
# Any picture will do: an object of type Format, id EnumFormat, "video" and "raw".
pod = b"".join(v.to_bytes(4, "little") for v in (56, 15, 0x40003, 3, 1, 0, 4, 3, 2, 0, 2, 0, 4, 3, 1, 0))
params = (ctypes.c_char_p * 1)(pod)
pw.pw_stream_connect(stream, 0, 0xFFFFFFFF, 1, params, 1)
pw.pw_main_loop_run(loop)
