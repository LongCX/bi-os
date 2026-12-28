"""Check and unpack a Chrome extension package (CRX, version 3).

A package carries signatures over its contents. The extension's id is a digest of
its developer's public key, so a package signed by the key behind an id can only
come from that developer. The Chrome Web Store adds a signature of its own.
"""
import base64
import hashlib
import io
import json
import shutil
import struct
import subprocess
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from typing import NamedTuple

# SHA-256 of the store's public key: kPublisherKeyHash in Chromium's crx_verifier.cc.
STORE_KEY = "61f7f2a6bfcf74cd0bc1fe2497cc9b04254c658f79f2145392867ea8366367cf"
MAGIC = b"Cr24"
RSA, ECDSA, SIGNED = 2, 3, 10000  # field numbers in the header


class BadPackage(Exception):
    """The package must not be used. The message is for the user."""


class Opened(NamedTuple):
    manifest: dict
    key: bytes
    files: dict[str, bytes]


def id_from_key(key: bytes) -> str:
    return _letters(hashlib.sha256(key).digest()[:16])


def _letters(digest: bytes) -> str:
    return "".join(chr(97 + (b >> 4)) + chr(97 + (b & 15)) for b in digest)


def _fields(data: bytes) -> list[tuple[int, bytes]]:
    """The fields of a protocol buffer message that holds only byte strings."""
    found, at = [], 0

    def number():
        nonlocal at
        value = shift = 0
        while True:
            byte = data[at]
            at += 1
            value |= (byte & 127) << shift
            shift += 7
            if byte < 128:
                return value
    while at < len(data):
        tag, size = number(), number()
        if tag & 7 != 2 or at + size > len(data):
            raise ValueError("unexpected field")
        found.append((tag >> 3, data[at:at + size]))
        at += size
    return found


def _signature_is_good(key: bytes, signature: bytes, message: bytes) -> bool:
    with tempfile.TemporaryDirectory() as folder:
        public, signed = Path(folder, "key"), Path(folder, "signature")
        public.write_bytes(key)
        signed.write_bytes(signature)
        done = subprocess.run(["openssl", "dgst", "-sha256", "-verify", str(public), "-keyform", "DER", "-signature", str(signed)],
                              input=message, capture_output=True)
    return done.returncode == 0


def verify(data: bytes, expected_id: str) -> Opened:
    """Return the contents if the package is the expected extension, unchanged."""
    try:
        if data[:4] != MAGIC:
            raise ValueError("no magic number")
        version, size = struct.unpack("<II", data[4:12])
        header, archive = data[12:12 + size], data[12 + size:]
        if version != 3 or len(header) != size:
            raise ValueError("bad header")
        fields = _fields(header)
        signed = next(value for number, value in fields if number == SIGNED)
        claimed = _letters(dict(_fields(signed))[1])
        proofs = [dict(_fields(value)) for number, value in fields if number in (RSA, ECDSA)]
        proofs = [(proof[1], proof[2]) for proof in proofs]
    except (ValueError, KeyError, IndexError, StopIteration, struct.error) as error:
        raise BadPackage("What the store sent is not a browser extension.") from error

    if claimed != expected_id:
        raise BadPackage("This extension was made by another developer.")
    message = b"CRX3 SignedData\0" + struct.pack("<I", len(signed)) + signed + archive
    if not all(_signature_is_good(key, signature, message) for key, signature in proofs):
        raise BadPackage("A signature does not match: the file was changed.")
    developer = next((key for key, _ in proofs if id_from_key(key) == expected_id), None)
    if developer is None:
        raise BadPackage("The file is not signed by its developer.")
    if not any(hashlib.sha256(key).hexdigest() == STORE_KEY for key, _ in proofs):
        raise BadPackage("The file is not signed by the Chrome Web Store.")

    try:
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            files = {info.filename: z.read(info) for info in z.infolist() if not info.is_dir()}
        return Opened(json.loads(files["manifest.json"]), developer, files)
    except (zipfile.BadZipFile, KeyError, ValueError) as error:
        raise BadPackage("The extension is damaged.") from error


def unpack(opened: Opened, folder: Path) -> None:
    """Write the files out as an extension that keeps its id and never updates itself."""
    for name in opened.files:
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts:
            raise BadPackage(f"The extension holds an unsafe file name: {name}")
    partial = folder.with_name(f".{folder.name}.partial")
    shutil.rmtree(partial, ignore_errors=True)
    for name, content in opened.files.items():
        if not name.startswith("_metadata/"):  # only the store's own installer may use this
            target = partial / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
    manifest = {k: v for k, v in opened.manifest.items() if k != "update_url"}
    manifest["key"] = base64.b64encode(opened.key).decode()
    (partial / "manifest.json").write_text(json.dumps(manifest))
    shutil.rmtree(folder, ignore_errors=True)
    partial.rename(folder)


def fingerprint(folder: Path) -> str:
    """One digest over every file name and content in the folder."""
    total = hashlib.sha256()
    for path in sorted(p for p in folder.rglob("*") if not p.is_dir()):
        total.update(str(path.relative_to(folder)).encode() + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    return total.hexdigest()
