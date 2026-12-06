"""Fail closed on changed selected source or generated core."""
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
if blob(Path(sys.argv[1])) != manifest["generated_core_blob"]:
    raise SystemExit("generated core mismatch")
print("Verified exact selected Formant Insert intake and generated core")
