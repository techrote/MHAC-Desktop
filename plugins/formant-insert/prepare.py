import hashlib
from pathlib import Path
import sys

def verified(path, expected):
    b = Path(path).read_bytes()
    if hashlib.sha1(b'blob ' + str(len(b)).encode() + b'\0' + b).hexdigest() != expected:
        raise SystemExit('donor blob mismatch: ' + path)
    return b

source = verified(sys.argv[1], '688968b965009896b377595ed3656be6b774ab20')
insert = verified(sys.argv[2], '5e792a920036990072f269b9481c4930a790448b')
out = Path(sys.argv[3])
(out / 'formant_core.hpp').write_bytes(b'#pragma once\n' + source[:source.index(b'void require(')])
(out / 'insert.hpp').write_bytes(insert)

# Rate-qualified derivative: preserve the actual sample clock; mute only out-of-band resonators.
core = out / 'formant_core.hpp'
s = core.read_text(encoding='utf-8')
old = 'sr<16000||sr>192000'
assert s.count(old)==1
s = s.replace(old, 'sr<1000||sr>1250000')
old = '            ch[v][j].prepare(sr,f[v][j],bw[j]);'
assert s.count(old)==1
s = s.replace(old, '            if(f[v][j] <= .45*sr) ch[v][j].prepare(sr,f[v][j],bw[j]);\n            else ch[v][j] = Resonator{};')
core.write_bytes(s.encode('utf-8'))
