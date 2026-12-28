"""Checking a browser extension package: who signed it, and is it unchanged?"""
import hashlib
import io
import json
import struct
import subprocess
import zipfile

import pytest

from bi_okx import package
from bi_okx.package import BadPackage


def openssl(*args, input=None):
    return subprocess.run(["openssl", *map(str, args)], input=input, check=True, capture_output=True).stdout


class Signer:
    def __init__(self, folder, name, kind):
        self.path, self.field = folder / name, 2 if kind == "rsa" else 3
        what = ["RSA", "-pkeyopt", "rsa_keygen_bits:2048"] if kind == "rsa" else ["EC", "-pkeyopt", "ec_paramgen_curve:P-256"]
        openssl("genpkey", "-algorithm", *what, "-out", self.path)
        self.public = openssl("pkey", "-in", self.path, "-pubout", "-outform", "DER")

    def sign(self, data):
        return openssl("dgst", "-sha256", "-sign", self.path, input=data)


def varint(n):
    out = b""
    while n > 127:
        out, n = out + bytes([n & 127 | 128]), n >> 7
    return out + bytes([n])


def field(number, value):
    return varint(number << 3 | 2) + varint(len(value)) + value


def crx(signers, id_key, files=None):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        for name, text in (files or {"manifest.json": json.dumps({"name": "Wallet", "version": "1.2.0"})}).items():
            z.writestr(name, text)
    archive = buffer.getvalue()
    signed = field(1, hashlib.sha256(id_key).digest()[:16])
    message = b"CRX3 SignedData\0" + struct.pack("<I", len(signed)) + signed + archive
    header = b"".join(field(s.field, field(1, s.public) + field(2, s.sign(message))) for s in signers) + field(10000, signed)
    return b"Cr24" + struct.pack("<II", 3, len(header)) + header + archive


@pytest.fixture(scope="module")
def keys(tmp_path_factory):
    folder = tmp_path_factory.mktemp("keys")
    return {name: Signer(folder, name, kind) for name, kind in (("dev", "rsa"), ("store", "ec"), ("thief", "rsa"))}


@pytest.fixture(autouse=True)
def our_store(monkeypatch, keys):
    monkeypatch.setattr(package, "STORE_KEY", hashlib.sha256(keys["store"].public).hexdigest())


def id_of(signer):
    return package.id_from_key(signer.public)


def test_a_genuine_package(keys):
    opened = package.verify(crx([keys["dev"], keys["store"]], keys["dev"].public), id_of(keys["dev"]))
    assert opened.manifest["version"] == "1.2.0" and opened.key == keys["dev"].public


def test_changed_contents(keys):
    data = bytearray(crx([keys["dev"], keys["store"]], keys["dev"].public))
    data[-30] ^= 1
    with pytest.raises(BadPackage, match="signature"):
        package.verify(bytes(data), id_of(keys["dev"]))


def test_a_look_alike_from_someone_else(keys):
    fake = crx([keys["thief"], keys["store"]], keys["thief"].public)
    with pytest.raises(BadPackage, match="another developer"):
        package.verify(fake, id_of(keys["dev"]))


def test_a_thief_who_claims_the_real_id(keys):
    fake = crx([keys["thief"], keys["store"]], keys["dev"].public)
    with pytest.raises(BadPackage, match="not signed by its developer"):
        package.verify(fake, id_of(keys["dev"]))


def test_never_went_through_the_store(keys):
    with pytest.raises(BadPackage, match="Chrome Web Store"):
        package.verify(crx([keys["dev"]], keys["dev"].public), id_of(keys["dev"]))


@pytest.mark.parametrize("data", [b"", b"PK\x03\x04 a plain zip", b"Cr24" + struct.pack("<II", 3, 9999) + b"x"])
def test_not_a_package_at_all(data):
    with pytest.raises(BadPackage):
        package.verify(data, "a" * 32)


def test_unpacking_pins_the_version_and_the_id(keys, tmp_path):
    files = {"manifest.json": json.dumps({"name": "W", "version": "1.2.0", "update_url": "https://x"}),
             "js/a.js": "1", "_metadata/verified_contents.json": "[]"}
    opened = package.verify(crx([keys["dev"], keys["store"]], keys["dev"].public, files), id_of(keys["dev"]))
    package.unpack(opened, tmp_path / "ext")
    manifest = json.loads((tmp_path / "ext/manifest.json").read_text())
    assert "update_url" not in manifest and manifest["key"]
    assert (tmp_path / "ext/js/a.js").read_text() == "1" and not (tmp_path / "ext/_metadata").exists()


def test_a_path_that_climbs_out_is_refused(keys, tmp_path):
    files = {"manifest.json": "{}", "../evil.sh": "x"}
    opened = package.verify(crx([keys["dev"], keys["store"]], keys["dev"].public, files), id_of(keys["dev"]))
    with pytest.raises(BadPackage, match="unsafe"):
        package.unpack(opened, tmp_path / "ext")
    assert not (tmp_path / "evil.sh").exists()


def test_any_later_change_to_the_files_shows(tmp_path):
    folder = tmp_path / "ext"
    (folder / "js").mkdir(parents=True)
    (folder / "js/a.js").write_text("1")
    before = package.fingerprint(folder)
    assert package.fingerprint(folder) == before
    (folder / "js/a.js").write_text("2")
    changed = package.fingerprint(folder)
    (folder / "js/a.js").write_text("1")
    (folder / "extra.js").write_text("")
    assert len({before, changed, package.fingerprint(folder)}) == 3
