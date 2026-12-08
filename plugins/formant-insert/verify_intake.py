"""Fail closed on changed selected source or either generated header."""
import hashlib
import json
from pathlib import Path
import sys
root = Path(__file__).resolve().parent
manifest = json.loads((root / "source-manifest.json").read_text(encoding="utf-8"))
def blob(p):
    b = p.read_bytes()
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
