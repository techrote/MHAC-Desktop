import hashlib
import os
from pathlib import Path
import stat
import sys


def blob(data):
    return hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()


def verified(path, expected, size):
    # The selected donor blobs have exact finite extents. Do not wait on a
    # substituted pipe or allocate an arbitrary file before checking identity.
    def check(st):
        if not stat.S_ISREG(st.st_mode) or st.st_size != size:
            raise SystemExit('donor blob mismatch: ' + path)
    check(Path(path).stat())
    fd = os.open(path, os.O_RDONLY | getattr(os, 'O_BINARY', 0) |
                 getattr(os, 'O_NONBLOCK', 0))
    try:
        check(os.fstat(fd))
        with os.fdopen(fd, 'rb', closefd=False) as f:
            b = f.read(size + 1)
        if len(b) != size or blob(b) != expected:
            raise SystemExit('donor blob mismatch: ' + path)
        return b
    finally:
        os.close(fd)


def check_destination(path, inputs):
    # A reused build directory must not write through links or nonregular
    # entries into a donor, checkout or external file. Check both outputs
    # before modifying either. This is not a concurrent-writer guarantee.
    if path.resolve() in inputs:
        raise SystemExit('generated header aliases donor: ' + str(path))
    try:
        st = path.lstat()
    except FileNotFoundError:
        return
    if (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or
            getattr(st, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise SystemExit('unsafe generated header destination: ' + str(path))


source = verified(sys.argv[1], '688968b965009896b377595ed3656be6b774ab20', 6146)
insert = verified(sys.argv[2], '5e792a920036990072f269b9481c4930a790448b', 2048)
out = Path(sys.argv[3])

# Rate-qualified derivative: preserve the actual sample clock; mute only out-of-band resonators.
s = (b'#pragma once\n' + source[:source.index(b'void require(')]).decode('utf-8')
old = 'sr<16000||sr>192000'
if s.count(old) != 1:
    raise SystemExit('unexpected donor rate transformation')
s = s.replace(old, 'sr<1000||sr>1250000')
old = '            ch[v][j].prepare(sr,f[v][j],bw[j]);'
if s.count(old) != 1:
    raise SystemExit('unexpected donor resonator transformation')
s = s.replace(old, '            if(f[v][j] <= .45*sr) ch[v][j].prepare(sr,f[v][j],bw[j]);\n            else ch[v][j] = Resonator{};')
core = s.encode('utf-8')
if blob(core) != 'c61a8602730d108057bce0029527ead32ee1e03e':
    raise SystemExit('generated core mismatch before write')
inputs = {Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()}
outputs = [(out / 'formant_core.hpp', core), (out / 'insert.hpp', insert)]
for path, data in outputs:
    check_destination(path, inputs)
for path, data in outputs:
    # Preserve correct existing generated files (including timestamps).
    unchanged = False
    if path.exists() and path.stat().st_size == len(data):
        with path.open('rb') as f:
            unchanged = f.read(len(data) + 1) == data
    if not unchanged:
        path.write_bytes(data)
