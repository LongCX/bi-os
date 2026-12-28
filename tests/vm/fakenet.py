"""A small internet for the guest: encrypted DNS at 9.9.9.9 and two web sites.

QEMU's user network is given the range 9.9.9.0/24, so the guest finds "Quad9"
without any change to its settings. Only the certificate authority is ours.
"""
import http.server
import socket
import socketserver
import ssl
import struct
import subprocess
import sys
import threading
from pathlib import Path

UNKNOWN = "shop-that-nobody-knows.com"
SITES = {"example.com": "9.9.9.80", "example.org": "9.9.9.81", "www.example.com": "9.9.9.82", UNKNOWN: "9.9.9.83"}
NETWORK_DNS = "9.9.9.3"


def answer(query: bytes, records: dict[str, str]) -> bytes:
    """A DNS reply holding the A record of the name asked for, if there is one."""
    labels, at = [], 12
    while query[at]:
        labels.append(query[at + 1:at + 1 + query[at]].decode())
        at += 1 + query[at]
    question = query[12:at + 5]
    kind = struct.unpack("!H", query[at + 1:at + 3])[0]
    name = ".".join(labels).lower()
    address = records.get(name) if kind == 1 else None
    code = 0 if name in records else 3
    head = query[:2] + struct.pack("!HHHHH", 0x8180 | code, 1, 1 if address else 0, 0, 0)
    return head + question + (b"\xc0\x0c" + struct.pack("!HHIH", 1, 1, 60, 4) + socket.inet_aton(address) if address else b"")


class _Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = daemon_threads = True


class FakeNet:
    def __init__(self, folder: Path):
        self.folder, self.asked, self.visits = folder, [], []  # visits: (site, browser)
        self.called = []  # the names under which the DNS server was addressed
        self.pcap = folder / "net.pcap"
        self._certificates()
        self.dot = self._serve(self._dot_handler())
        self.web = {name: self._serve(self._web_handler(name)) for name in SITES}
        with socket.create_server(("127.0.0.1", 0)) as s:
            self.port_to_guest = s.getsockname()[1]

    def _serve(self, handler) -> int:
        server = _Server(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server.server_address[1]

    def _certificates(self):
        def ssl_tool(*args):
            subprocess.run(["openssl", *args], check=True, capture_output=True, cwd=self.folder)
        key = ["-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-days", "3650"]
        ssl_tool("req", "-x509", *key, "-keyout", "ca.key", "-out", "ca.crt", "-subj", "/CN=bi-os test CA",
                 "-addext", "keyUsage=critical,keyCertSign,cRLSign")
        ssl_tool("req", "-x509", *key, "-keyout", "dns.key", "-out", "dns.crt", "-subj", "/CN=dns.quad9.net",
                 "-addext", "subjectAltName=DNS:dns.quad9.net,DNS:*.dns.nextdns.io", "-addext", "basicConstraints=CA:FALSE",
                 "-CA", "ca.crt", "-CAkey", "ca.key")
        self.ca = (self.folder / "ca.crt").read_text()
        # The name under which OpenSSL looks for this authority.
        self.ca_name = subprocess.run(["openssl", "x509", "-noout", "-subject_hash", "-in", self.folder / "ca.crt"],
                                      check=True, capture_output=True, text=True).stdout.strip() + ".0"

    def _dot_handler(net):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(net.folder / "dns.crt", net.folder / "dns.key")
        context.sni_callback = lambda _socket, name, _context: net.called.append(name)

        class Handler(socketserver.BaseRequestHandler):
            def handle(self):
                try:
                    with context.wrap_socket(self.request, server_side=True) as s, s.makefile("rwb") as f:
                        while size := f.read(2):
                            query = f.read(struct.unpack("!H", size)[0])
                            reply = answer(query, SITES)
                            net.asked.append(query)
                            f.write(struct.pack("!H", len(reply)) + reply)
                            f.flush()
                except OSError:
                    pass
        return Handler

    def _web_handler(net, name):
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                net.visits.append((name, self.headers.get("User-Agent", "")))
                body = f"<p>hello from {name}</p>".encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass
        return Handler

    def qemu_args(self) -> list[str]:
        def forward(address, port):
            return f"guestfwd=tcp:{address}-cmd:{sys.executable} -I {Path(__file__).resolve()} {port}"
        netdev = ["user", "id=net0", "ipv6=off", "net=9.9.9.0/24", "host=9.9.9.2", f"dns={NETWORK_DNS}", "dhcpstart=9.9.9.100",
                  f"hostfwd=tcp:127.0.0.1:{self.port_to_guest}-:8000", forward("9.9.9.9:853", self.dot),
                  *(forward(f"{SITES[n]}:80", port) for n, port in self.web.items())]
        return ["-netdev", ",".join(netdev), "-device", "virtio-net-pci,netdev=net0",
                "-object", f"filter-dump,id=dump,netdev=net0,file={self.pcap}"]

    def guest_port_answers(self, timeout=20) -> bool:
        """Whether something outside can reach port 8000 of the guest."""
        with socket.create_connection(("127.0.0.1", self.port_to_guest), timeout=timeout) as s:
            s.sendall(b"GET / HTTP/1.0\r\n\r\n")
            try:
                return s.recv(10) != b""
            except (TimeoutError, ConnectionResetError):
                return False

    def packets_to(self, port: int) -> int:
        """How many IPv4 packets the guest has sent to this port."""
        data, at, count = self.pcap.read_bytes(), 24, 0
        while at + 16 <= len(data):
            size = struct.unpack("<I", data[at + 8:at + 12])[0]
            frame, at = data[at + 16:at + 16 + size], at + 16 + size
            if frame[12:14] == b"\x08\x00" and frame[23] in (6, 17):
                start = 14 + (frame[14] & 15) * 4
                count += struct.unpack("!H", frame[start + 2:start + 4])[0] == port
        return count


def relay(port: int) -> None:
    """Join stdin and stdout to a local port. QEMU starts one of these per connection."""
    import os
    s = socket.create_connection(("127.0.0.1", port))

    def upward():
        while data := os.read(0, 65536):
            s.sendall(data)
        s.shutdown(socket.SHUT_WR)
    threading.Thread(target=upward, daemon=True).start()
    while data := s.recv(65536):
        os.write(1, data)


if __name__ == "__main__":
    relay(int(sys.argv[1]))
