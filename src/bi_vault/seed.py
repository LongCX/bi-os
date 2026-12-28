"""Fill vault folders from the running system, and keep shipped files current."""
import fnmatch
import hashlib
import json
import os
import shutil
from pathlib import Path


def _copy_owner(src, dst) -> None:
    st = os.lstat(src)
    if os.geteuid() == 0:
        os.chown(dst, st.st_uid, st.st_gid, follow_symlinks=False)


def _copy_file(src, dst) -> None:
    shutil.copy2(src, dst, follow_symlinks=False)
    _copy_owner(src, dst)


def seed(src: Path, dst: Path) -> None:
    """Copy src to dst, once. An existing dst is the user's data and is left alone."""
    if dst.exists():
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    partial = dst.parent / f".{dst.name}.partial"
    shutil.rmtree(partial, ignore_errors=True)
    if src.is_dir():
        shutil.copytree(src, partial, symlinks=True, copy_function=_copy_file)
        for folder, _, _ in os.walk(partial):
            _copy_owner(src / os.path.relpath(folder, partial), folder)
    else:
        partial.mkdir()
    os.rename(partial, dst)


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sync_presets(image: Path, stored: Path, patterns: tuple[str, ...], record: Path) -> None:
    """Carry changes to shipped files into the vault without undoing the user's.

    record remembers the digest of each shipped file as the image last had it. A
    stored file that still matches is untouched and follows the image. One that
    differs was edited, and one that is missing was deleted: both stay that way.
    Without a readable record nobody can tell new from deleted, so nothing is added.

    Writes only what differs: a vault without free space must still open.
    """
    last = _read_record(record)
    known = last if last is not None else {}
    shipped = {p.name: p for p in image.iterdir()
               if p.is_file() and any(fnmatch.fnmatch(p.name, pat) for pat in patterns)} if image.is_dir() else {}
    digests = {name: _digest(path) for name, path in shipped.items()}

    for name, source in shipped.items():
        target = stored / name
        if target.exists():
            untouched = name in known and _digest(target) == known[name]
            if untouched and digests[name] != known[name]:
                _replace(source, target)
        elif last is not None and name not in known:
            _replace(source, target)

    for name in set(known) - set(shipped):
        target = stored / name
        if target.exists() and _digest(target) == known[name]:
            target.unlink()

    if digests != last:
        temp = record.with_name(f".{record.name}.tmp")
        temp.write_text(json.dumps(digests, indent=2, sort_keys=True))
        os.rename(temp, record)


def _read_record(record: Path) -> dict[str, str] | None:
    try:
        last = json.loads(record.read_text())
    except (OSError, ValueError):
        return None
    return last if isinstance(last, dict) else None


def _replace(source: Path, target: Path) -> None:
    temp = target.with_name(f".{target.name}.tmp")
    _copy_file(source, temp)
    os.rename(temp, target)
