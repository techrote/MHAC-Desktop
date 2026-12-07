"""Same-job Formant Insert QA custody. Local staging only; never uploads."""
import hashlib
import json
import pathlib
import re
import sys
import zipfile

BUNDLE = 'MHACFormantInsert.vst3'
MODULES = {'win32': 'Contents/x86_64-win/MHACFormantInsert.vst3',
           'linux': 'Contents/x86_64-linux/MHACFormantInsert.so'}


# Optional pinned SDK Windows folder branding, not needed for VST3 operation.
WINDOWS_DECORATION = {
    'PlugIn.ico': '1dda09aceb9fa930a3894cce4ad57edd8fa48ce58157c97ba5f971d2d4e79821',
    'desktop.ini': '3f3d19c85c40231d4dec0c6526b77d8325031eb7d52fcf141d68feaa3a88547f',
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def stage(bundle, output, source_sha, module_sha, sdk_lock, sdk_license, rights, platform=None):
    """Return the exact isolated module path; a QA archive is not an accepted distribution."""
    platform = platform or sys.platform
    bundle, output = pathlib.Path(bundle), pathlib.Path(output)
    if platform not in MODULES or not re.fullmatch(r'[0-9a-f]{40}', source_sha):
        raise ValueError('Unsupported platform or source identity')
    if not re.fullmatch(r'[0-9a-f]{64}', module_sha):
        raise ValueError('Invalid module identity')
    if bundle.name != BUNDLE or bundle.is_symlink() or not bundle.is_dir():
        raise ValueError('Expected a single ordinary VST3 bundle')
    payload = {}
    for p in sorted(bundle.rglob('*')):
        if p.is_symlink() or (not p.is_file() and not p.is_dir()):
            raise ValueError('Nonordinary bundle entry')
        if p.is_file():
            rel = p.relative_to(bundle).as_posix()
            if any(c in rel for c in ('\\', ':')):
                raise ValueError('Nonportable bundle path')
            payload[rel] = p.read_bytes()
    mod = MODULES[platform]
    if mod not in payload or digest(payload[mod]) != module_sha:
        raise ValueError('Built module identity mismatch')
    if any(p != mod and p.lower().endswith(('.so', '.dll', '.vst3')) for p in payload):
        raise ValueError('Unexpected additional module')
    for rel, expected in [('Contents/Resources/SDK-LOCK.txt', sdk_lock),
                          ('Contents/Resources/LICENSE.txt', sdk_license)]:
        if not expected or payload.get(rel) != expected:
            raise ValueError('Missing or mismatched upstream notice/lock: ' + rel)
    if not rights or not payload.get('Contents/Resources/moduleinfo.json'):
        raise ValueError('Missing rights record or module metadata')
    # Preserve the built bundle; omit only the exact known optional pair from
    # the staged copy. A partial, unexpected or altered decoration fails closed.
    decoration = {k: digest(v) for k, v in payload.items()
                  if k.casefold() in {p.casefold() for p in WINDOWS_DECORATION}}
    if decoration and (platform != 'win32' or decoration != WINDOWS_DECORATION):
        raise ValueError('Unexpected SDK folder decoration')
    for k in decoration:
        del payload[k]
    # The frozen native Windows/Linux builds contained exactly these four files
    # after optional SDK decoration removal. Do not copy unreviewed assets,
    # executables or other resources into the QA archive by default.
    allowed = {mod, 'Contents/Resources/SDK-LOCK.txt',
               'Contents/Resources/LICENSE.txt', 'Contents/Resources/moduleinfo.json'}
    if set(payload) != allowed:
        raise ValueError('Unexpected bundle payload: ' + repr(sorted(set(payload) - allowed)))
    receipt = {'schema': 1, 'status': 'QA_HOLD_NOT_ACCEPTED', 'source_sha': source_sha,
               'platform': platform, 'module': BUNDLE + '/' + mod, 'module_sha256': module_sha,
               'bundle_files': {k: digest(v) for k, v in payload.items()},
               'rights_sha256': digest(rights), 'omitted_sdk_folder_decoration': decoration}
    members = {BUNDLE + '/' + k: v for k, v in payload.items()}
    members['RIGHTS-AND-NOTICES.md'] = rights
    members['qa-receipt.json'] = (json.dumps(receipt, indent=2, sort_keys=True) + '\n').encode()
    if len({k.casefold() for k in members}) != len(members):
        raise ValueError('Case-colliding archive paths')
    # Fresh output is required; no upload or access change is performed.
    output.mkdir(parents=True, exist_ok=False)
    archive = output / 'Formant-Insert-QA-HOLD.zip'
    with zipfile.ZipFile(archive, 'x', compression=zipfile.ZIP_DEFLATED) as z:
        for k, v in sorted(members.items()):
            z.writestr(k, v)
    scan = output / 'scan'
    scan.mkdir()
    with zipfile.ZipFile(archive) as z:
        if sorted(z.namelist()) != sorted(members) or z.testzip() is not None:
            raise ValueError('QA archive member or CRC mismatch')
        for k, original in members.items():
            data = z.read(k)
            if digest(data) != digest(original):
                raise ValueError('QA archive byte mismatch: ' + k)
            if k.startswith(BUNDLE + '/'):
                dest = scan.joinpath(*pathlib.PurePosixPath(k).parts)
                dest.parent.mkdir(parents=True, exist_ok=True)
                with dest.open('xb') as f:
                    f.write(data)
                if digest(dest.read_bytes()) != digest(original):
                    raise ValueError('Extracted byte mismatch: ' + k)
    (output / 'qa-receipt.json').write_bytes(members['qa-receipt.json'])
    result = scan / BUNDLE / mod
    print('QA HOLD archive SHA256:', digest(archive.read_bytes()), flush=True)
    print('QA HOLD receipt:', json.dumps(receipt, sort_keys=True), flush=True)
    return result
