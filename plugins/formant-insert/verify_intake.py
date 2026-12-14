"""Fail closed on changed selected source or either generated header."""
import hashlib
import json
import os
import stat
from pathlib import Path
import sys
root = Path(__file__).resolve().parent
# The selected intake is a small source-only tree. Bound even a substituted
# manifest or generated file before reading it; no special-file I/O.
MAX_INPUT = 4 * 1024 * 1024

def read_input(p):
    def check(st):
        if not stat.S_ISREG(st.st_mode) or not 0 <= st.st_size <= MAX_INPUT:
            raise SystemExit("unsafe or oversized intake: " + str(p))
    check(p.stat())
    fd = os.open(p, os.O_RDONLY | getattr(os, "O_BINARY", 0) |
                 getattr(os, "O_NONBLOCK", 0))
    try:
        before = os.fstat(fd)
        check(before)
        with os.fdopen(fd, "rb", closefd=False) as f:
            data = f.read(before.st_size + 1)
        after = os.fstat(fd)
        if (len(data) != before.st_size or after.st_size != before.st_size or
                after.st_mtime_ns != before.st_mtime_ns):
            raise SystemExit("intake changed during read: " + str(p))
        return data
    finally:
        os.close(fd)

manifest = json.loads(read_input(root / "source-manifest.json").decode("utf-8"))
def blob(p):
    b = read_input(p)
    return hashlib.sha1(b"blob " + str(len(b)).encode() + bytes([0]) + b).hexdigest()
for name, expected in manifest["files"].items():
    if blob(root / name) != expected:
        raise SystemExit("source intake mismatch: " + name)
core = Path(sys.argv[1])
for name in ("formant_core.hpp", "insert.hpp"):
    shadow = root / name
    if shadow.exists() or shadow.is_symlink():
        raise SystemExit("source-root generated header shadow: " + name)
if blob(core) != manifest["generated_core_blob"]:
    raise SystemExit("generated core mismatch")
if blob(core.with_name("insert.hpp")) != manifest["files"]["source/insert.hpp"]:
    raise SystemExit("generated insert mismatch")
print("Verified exact selected Formant Insert intake and both generated headers")
