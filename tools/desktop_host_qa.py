"""Same-job Desktop QA. No uploads, no producer edits, no stock-host claim.

Reuse the reviewed Element application adapter at one literal research commit.
The local observation-only extension captures native VST3 presets, and imports
one into a fresh graph without replaying case parameters. It does not repair
stopped-save or change the research repository.
"""
import argparse
import copy
import zlib
import hashlib
import json
import math
import pathlib
import re
import stat
import struct
import subprocess
import sys
import uuid
import xml.etree.ElementTree as ET

PIN = "8d63ebf0661537bea8018a035a618dea747f886c"
ADAPTER_BLOB = "b57360e2e3f37e554c9e6032dc2d78e086716966"
ROOT = pathlib.Path("tools/experimental/vst-host-qualification")
ADAPTER = ROOT / "adapters/element/main.cpp"
TRACE_SPEC = ROOT / "adapters/element/editor_trace_spec.json"
TRACE_SPEC_BLOB = "98b1838c7f80271fc252c4a2c0d73ad3dc8e6f29"
# Exact host-only corrective experiment; computed from pinned spec and literal patch.
TRACE_SPEC_OBSERVED_SHA256 = "ec67a1b02b0ffa90a98144f0822c55836c5b7e66378ea83f67e1841b13845272"
CID = "5C1F12A864DC4A13A298AC47E3CFBC25"
# Pinned fi-w-a fixture (IDs 3100–3103), observed in both native platforms
# before this correction: host float32-rounded values stored as FM01 doubles.
# This is a fixture-specific byte oracle, not a restriction on general FM01 ABI.
FIXTURE_FM01 = bytes.fromhex("464d30310000000000000000000000606666d63f000000000000e83f000000403333c33f")
MODULES = {
    "win32": ("windows-x64", "Contents/x86_64-win/MHACFormantInsert.vst3"),
    "linux": ("linux-x86_64", "Contents/x86_64-linux/MHACFormantInsert.so"),
}
BUNDLE = "MHACFormantInsert.vst3"
ALPHABET = ".ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+"
LIMIT = 8 * 1024 * 1024


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args])


def blob(data):
    return hashlib.sha1(("blob %d\0" % len(data)).encode() + data).hexdigest()


def decode_juce(value):
    size, sep, encoded = value.partition(".")
    require(sep and size.isdecimal() and len(size) <= 8, "invalid JUCE memory block length")
    n = int(size)
    require(0 < n <= LIMIT and len(encoded) == (n * 8 + 5) // 6,
            "invalid JUCE memory block extent")
    acc = bits = 0
    out = bytearray()
    for c in encoded:
        require(c in ALPHABET, "invalid JUCE alphabet")
        acc |= ALPHABET.index(c) << bits
        bits += 6
        if bits >= 8:
            out.append(acc & 255)
            acc >>= 8
            bits -= 8
    require(len(out) == n and acc == 0, "invalid JUCE trailing bits")
    return bytes(out)


def component(data):
    require(len(data) == 36 and data[:4] == b"FM01", "not an exact FM01 component")
    values = struct.unpack("<4d", data[4:])
    require(all(math.isfinite(x) and 0 <= x <= 1 for x in values) and values[0] in (0.0, 1.0),
            "invalid normalized FM01 values or non-binary bypass")
    return {"hex": data.hex(), "sha256": digest(data), "values": list(values),
            "status": "PASS" if data == FIXTURE_FM01 else "FAIL"}


def require_fixture_components(*observations):
    require(len(observations) == 3 and all(
        x.get("status") == "PASS" and x.get("hex") == FIXTURE_FM01.hex()
        and x.get("sha256") == digest(FIXTURE_FM01) for x in observations),
        "component observations differ from exact pinned fixture bytes")


def native_session_state(raw, xml_root):
    """Strict bounded reader for the pinned Element/JUCE pilot ValueTree.

    This is an evidence decoder, not a general project importer. JUCE's
    writeToStream framing is checked before interpreting any property.
    """
    pos = nodes = fields = 0
    native = []

    def take(n, end):
        nonlocal pos
        require(0 <= n <= end-pos, "truncated native ValueTree")
        value = raw[pos:pos+n]
        pos += n
        return value

    def count(end):
        n = take(1, end)[0]
        require(n <= 4, "invalid native compressed integer")
        data = take(n, end)
        require(not data or data[-1] != 0, "noncanonical native compressed integer")
        value = int.from_bytes(data, "little")
        require(value <= 0x7fffffff, "native compressed integer outside range")
        return value

    def name(end):
        nonlocal pos
        stop = raw.find(b"\0", pos, min(end, pos+1024))
        require(stop > pos, "invalid native type/property name")
        return take(stop-pos+1, end)[:-1].decode("utf-8")

    def variant(end, depth=0):
        nonlocal fields
        fields += 1
        require(fields <= 65536 and depth <= 64, "native variant budget exceeded")
        size = count(end)
        require(size <= end-pos, "native variant extent invalid")
        if not size:
            return None
        stop = pos+size
        marker = take(1, stop)[0]
        if marker in (1, 6, 4):
            value = struct.unpack({1: "<i", 6: "<q", 4: "<d"}[marker],
                                  take({1: 4, 6: 8, 4: 8}[marker], stop))[0]
        elif marker in (2, 3, 9):
            value = {2: True, 3: False, 9: None}[marker]
        elif marker == 5:
            data = take(stop-pos, stop)
            require(data.endswith(b"\0") and b"\0" not in data[:-1],
                    "invalid native string extent")
            value = data[:-1].decode("utf-8")
        elif marker == 8:
            value = take(stop-pos, stop)
        elif marker == 7:
            n = count(stop)
            require(n <= 65536-fields and n <= stop-pos, "native array budget exceeded")
            for _ in range(n):
                variant(stop, depth+1)
            value = None  # arrays are not identity or state properties
        else:
            raise ValueError("unknown native variant marker")
        require(pos == stop, "native variant trailing data")
        return value

    def tree(path):
        nonlocal nodes
        nodes += 1
        require(nodes <= 16384 and len(path) < 64, "native tree budget exceeded")
        path += (name(len(raw)),)
        props = {}
        n = count(len(raw))
        require(n <= 65536-fields and n <= len(raw)-pos, "native property budget exceeded")
        for _ in range(n):
            key = name(len(raw))
            require(key not in props, "duplicate native property")
            props[key] = variant(len(raw))
        native.append((path, props))
        n = count(len(raw))
        require(n <= 16384-nodes and n <= len(raw)-pos, "native child budget exceeded")
        for _ in range(n):
            tree(path)

    tree(())
    require(pos == len(raw), "native ValueTree trailing data")
    inspection = []
    stack = [((), xml_root)]
    while stack:
        path, node = stack.pop()
        require(len(inspection) < 16384 and len(path) < 64, "inspection tree budget exceeded")
        path += (node.tag,)
        inspection.append((path, node.attrib))
        stack.extend((path, child) for child in node)

    graph_path = ("Session", "graphs", "Node")
    plugin_path = graph_path + ("nodes", "Node")

    def selected(records, xml=False):
        def unique(path):
            matches = [p for k, p in records if k == path]
            require(len(matches) == 1, "expected unique pilot graph/container")
            return matches[0]
        unique(("Session",))
        unique(("Session", "graphs"))
        graph = unique(graph_path)
        unique(graph_path + ("nodes",))
        require(graph.get("type") == "Graph", "wrong pilot graph type")
        matches = [p for k, p in records if k == plugin_path and
                   (p.get("id") == ("100" if xml else 100) or p.get("format") == "VST3")]
        require(len(matches) == 1, "expected unique pilot VST3 node")
        plugin = matches[0]
        node_id = plugin.get("id")
        require(type(node_id) is (str if xml else int) and node_id == ("100" if xml else 100)
                and plugin.get("format") == "VST3" and plugin.get("type") == "plugin"
                and plugin.get("name") == "MHAC FORMANT INSERT", "wrong pilot node identity")
        states = [p for _, p in records if "state" in p]
        require(len(states) == 1 and states[0] is plugin and
                isinstance(plugin["state"], str) and plugin["state"], "state not on unique pilot node")
        identity = (graph.get("uuid"), graph.get("name"), plugin.get("uuid"),
                    plugin.get("identifier"), plugin.get("pluginIdentifierString"))
        require(all(isinstance(v, str) and v for v in identity), "missing pilot graph/node identity")
        return identity, plugin["state"]

    identity, state = selected(native)
    require((identity, state) == selected(inspection, xml=True),
            "inspection graph/node/state differs from native project")
    return state


def session_component(project, xml):
    # The XML is the same native model's inspection export, not an independent
    # project. Bind its exact state property back to the actual compressed ValueTree.
    require(xml.stat().st_size <= LIMIT, "session XML exceeds bound")
    # Historical real Element .els blob 7b3ed31ec809b185ee999c5a17e9291c8050b770
    # is zlib-framed, despite the adapter describing it as gzip ValueTree.
    require(0 < project.stat().st_size <= LIMIT, "native project size outside bound")
    decoder = zlib.decompressobj(47)
    raw = decoder.decompress(project.read_bytes(), LIMIT + 1)
    require(len(raw) <= LIMIT and decoder.eof and not decoder.unused_data
            and not decoder.unconsumed_tail, "native project compression extent invalid")
    encoded = native_session_state(raw, ET.parse(xml).getroot())
    require(raw.count(encoded.encode("ascii")) == 1, "XML state not bound uniquely to saved native project")
    state = decode_juce(encoded)
    require(len(state) >= 9 and state[:4] == b"VC2!", "unexpected JUCE VST3 state container")
    size = struct.unpack_from("<I", state, 4)[0]
    require(0 < size <= len(state)-8 and all(x == 0 for x in state[8+size:]),
            "invalid JUCE XML extent")
    root = ET.fromstring(state[8:8+size].rstrip(b"\0"))
    items = root.findall("IComponent")
    require(root.tag == "VST3PluginState" and len(items) == 1 and items[0].text,
            "missing or duplicate serialized IComponent")
    return component(decode_juce(items[0].text))


def preset_component(path):
    require(56 <= path.stat().st_size <= LIMIT, "native preset length outside bound")
    data = path.read_bytes()
    require(data[:4] == b"VST3" and data[8:40].decode("ascii").upper() == CID,
            "native preset magic or class ID mismatch")
    require(struct.unpack_from("<I", data, 4)[0] == 1, "native preset format version mismatch")
    offset = struct.unpack_from("<Q", data, 40)[0]
    require(48 <= offset <= len(data)-8 and data[offset:offset+4] == b"List",
            "native preset index invalid")
    count = struct.unpack_from("<I", data, offset+4)[0]
    require(1 <= count <= 64 and offset+8+20*count == len(data), "native preset index length mismatch")
    chunks = []
    extents = []
    for i in range(count):
        kind, start, size = struct.unpack_from("<4sQQ", data, offset+8+20*i)
        require(48 <= start <= offset and size <= offset-start, "native preset chunk extent invalid")
        if size:
            extents.append((start, start+size))
        if kind == b"Comp":
            chunks.append(data[start:start+size])
    extents.sort()
    require(all(a[1] <= b[0] for a,b in zip(extents, extents[1:])),
            "native preset nonempty chunk extents overlap")
    require(len(chunks) == 1, "native preset must have one component chunk")
    return component(chunks[0])


def capture_saved_components(checked, project, directory):
    """Keep project-save and later preset observations separate, even on failure."""
    errors = {}
    for name, read in (
        ("saved_component", lambda: session_component(project, directory/"session-inspect.xml")),
        ("exported_preset", lambda: preset_component(directory/"desktop-saved.vstpreset")),
    ):
        try:
            checked[name] = read()
        except (OSError, ValueError, ET.ParseError, zlib.error) as exc:
            errors[name] = str(exc)
    if errors:
        checked["component_errors"] = errors
        checked["component_error"] = "; ".join(f"{name}: {reason}" for name, reason in errors.items())


def patched_adapter(original):
    require(blob(original) == ADAPTER_BLOB, "unexpected research adapter source")
    source = original.decode("utf-8")
    anchor = '    verifyParameters (*instance, spec, phase == "restore" || authoredPresetCase, report); pump();'
    replacement = '''    const bool desktopQA = (bool) field(spec, "desktop_qa");
    const bool desktopPreset = desktopQA && text(spec, "desktop_preset_input").isNotEmpty();
    if (desktopQA && (phase == "restore" || desktopPreset))
    {
        require(observedProcessCalls.load() == 0 && observedProcessFrames.load() == 0,
                "Unexpected processing before Desktop component observation");
        auto* client = instance->getVST3Client();
        require(client != nullptr, "Desktop requires actual VST3 client");
        if (desktopPreset)
        {
            require(phase == "save", "Desktop preset import requires new graph");
            MemoryBlock raw;
            const File input(text(spec, "desktop_preset_input"));
            require(input.existsAsFile() && input.getSize() >= 56 && input.getSize() <= 8*1024*1024
                    && input.loadFileAsData(raw), "Desktop preset input invalid");
            put(report, "desktop_preset_host_before", parameters (*instance));
            require(client->setPreset(raw), "Native Desktop preset import failed");
            put(report, "desktop_preset_host_after", parameters (*instance));
            put(report, "desktop_preset_import", "PASS");
        }
        const auto nativePreset = client->getPreset();
        require(nativePreset.getSize() >= 56 && nativePreset.getSize() <= 8*1024*1024
                && outputDir.getChildFile("desktop-before-replay.vstpreset").replaceWithData(
                    nativePreset.getData(), nativePreset.getSize()), "Desktop component observation failed");
        put(report, "desktop_pre_observation_callbacks", (int64) observedProcessCalls.load());
        require(observedProcessCalls.load() == 0, "Processing during Desktop component observation");
    }
    verifyParameters (*instance, spec, phase == "restore" || authoredPresetCase || desktopPreset, report); pump();'''
    anchor2 = '        recordSetupStage ("native_session_saved");'
    replacement2 = '''        if (desktopQA)
        {
            auto* client = instance->getVST3Client();
            require(client != nullptr, "Desktop requires actual VST3 client");
            const auto nativePreset = client->getPreset();
            require(nativePreset.getSize() >= 56 && nativePreset.getSize() <= 8*1024*1024
                    && outputDir.getChildFile("desktop-saved.vstpreset").replaceWithData(
                        nativePreset.getData(), nativePreset.getSize()), "Desktop native preset export failed");
        }
        recordSetupStage ("native_session_saved");'''
    require(source.count(anchor) == 1 and source.count(anchor2) == 1, "adapter patch anchors changed")
    return source.replace(anchor, replacement).replace(anchor2, replacement2).encode()


def verify_research_changes(changes, prepare):
    expected = {ADAPTER.as_posix()}
    if not prepare:
        expected.add(TRACE_SPEC.as_posix())
    require(set(changes) == expected and len(changes) == len(expected),
            "unexpected tracked modifications in research checkout: " + repr(sorted(changes)))


def verify_trace_spec(original, worktree, prepare):
    require(blob(original) == TRACE_SPEC_BLOB, "unexpected original editor trace spec")
    if prepare:
        require(worktree == original, "editor trace spec not pristine at adapter preparation")
    else:
        require(digest(worktree) == TRACE_SPEC_OBSERVED_SHA256,
                "editor trace spec differs from exact corrective experiment transformation")


def verify_research_inputs(root, allowed=()):
    """Authenticate raw pinned host inputs, including ignored import shadows."""
    paths = tuple((ROOT / p).as_posix() for p in (
        "orchestration", "adapters/element", "HOST-LOCK.json", "CONTRACT.md",
        "fixtures/effects/fi-w-a.json"))
    allowed = set(allowed)
    require(allowed <= {ADAPTER.as_posix(), TRACE_SPEC.as_posix()}, "unexpected raw input exception")
    found = {}
    for entry in git(root, "ls-tree", "-r", "-z", "HEAD", "--", *paths).split(b"\0"):
        if not entry:
            continue
        meta, name = entry.split(b"\t", 1)
        mode, kind, expected = meta.decode("ascii").split()
        rel = name.decode("utf-8")
        path = root / rel
        require(mode in ("100644", "100755") and kind == "blob" and path.is_file()
                and not any(p.is_symlink() for p in (path, *path.parents) if root in p.parents),
                "nonordinary research input: " + rel)
        if rel not in allowed:
            require(blob(path.read_bytes()) == expected, "research raw input mismatch: " + rel)
        found[rel] = (mode, expected)
    require(allowed <= set(found) and all(any(f == p or f.startswith(p + "/") for f in found)
                                    for p in paths), "missing pinned research inputs")
    indexed = {}
    for entry in git(root, "ls-files", "--stage", "-z", "--", *paths).split(b"\0"):
        if not entry:
            continue
        meta, name = entry.split(b"\t", 1)
        mode, oid, stage = meta.decode("ascii").split()
        rel = name.decode("utf-8")
        require(stage == "0" and rel not in indexed, "unmerged research index: " + rel)
        indexed[rel] = (mode, oid)
    require(indexed == found, "research index differs from pinned tree")
    require(not git(root, "diff", "--cached", "--name-only", "-z", "HEAD"),
            "unexpected staged research modification")
    if not allowed:
        require(not git(root, "diff", "--name-only", "-z", "HEAD"),
                "research checkout not pristine")
    for entry in git(root, "ls-files", "-v", "-z", "--", *paths).split(b"\0"):
        require(not entry or not (entry[:1].islower() or entry[:1] == b"S"),
                "hidden research index flag: " + repr(entry))
    require(not git(root, "ls-files", "--others", "-z", "--", *paths),
            "unexpected untracked research host input")
    return len(found)


def test_research_input_guard():
    import tempfile
    with tempfile.TemporaryDirectory(prefix="mhac-host-input-") as directory:
        root = pathlib.Path(directory).resolve()
        def g(*args):
            return git(root, *args)
        g("init", "-q")
        g("config", "core.autocrlf", "false")
        helper = ROOT / "orchestration/common.py"
        paths = (helper, ADAPTER, TRACE_SPEC, ROOT / "HOST-LOCK.json",
                 ROOT / "CONTRACT.md", ROOT / "fixtures/effects/fi-w-a.json")
        for path in paths:
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_bytes(b"pinned\n")
        outside = root / "outside.txt"
        outside.write_bytes(b"pinned\n")
        g("add", ".")
        g("-c", "user.name=MHAC fixture", "-c", "user.email=fixture@example.invalid",
          "-c", "commit.gpgsign=false", "commit", "-qm", "fixture")
        assert verify_research_inputs(root) == len(paths)
        test_prepare_order(root, helper)
        def refused(allowed=()):
            try:
                verify_research_inputs(root, allowed)
            except ValueError:
                return
            raise AssertionError("unexpected research input admitted")
        # Git diff alone can miss hidden tracked edits and untracked import shadows.
        g("update-index", "--assume-unchanged", helper.as_posix())
        (root / helper).write_bytes(b"modified\n")
        assert not g("diff", "--name-only", "HEAD")
        refused()
        (root / helper).write_bytes(b"pinned\n")
        refused()  # Even a currently clean hidden index flag is inadmissible.
        g("update-index", "--no-assume-unchanged", helper.as_posix())
        g("update-index", "--skip-worktree", helper.as_posix())
        refused()
        g("update-index", "--no-skip-worktree", helper.as_posix())
        shadow = root / ROOT / "orchestration/common/__init__.py"
        shadow.parent.mkdir()
        shadow.write_bytes(b"shadow\n")
        (root / ".git/info/exclude").write_text("**/orchestration/common/\n", encoding="utf-8")
        assert not g("diff", "--name-only", "HEAD") and not g("status", "--porcelain")
        refused()
        g("add", "-f", shadow.relative_to(root).as_posix())
        refused()  # Staged import shadow is no longer an untracked file.
        g("reset", "-q", "HEAD", "--", shadow.relative_to(root).as_posix())
        shadow.unlink()
        shadow.parent.rmdir()
        (root / helper).write_bytes(b"modified\n")
        g("add", helper.as_posix())
        (root / helper).write_bytes(b"pinned\n")
        refused()  # Raw worktree matches HEAD but staged bytes differ.
        g("reset", "-q", "HEAD", "--", helper.as_posix())
        g("rm", "--cached", "-q", helper.as_posix())
        refused()
        g("reset", "-q", "HEAD", "--", helper.as_posix())
        outside.write_bytes(b"modified\n")
        refused()
        g("add", "outside.txt")
        outside.write_bytes(b"pinned\n")
        refused()
        g("reset", "-q", "HEAD", "--", "outside.txt")
        assert verify_research_inputs(root) == len(paths)
        (root / helper).write_bytes(b"pinned\r\n")
        refused()
        (root / helper).write_bytes(b"pinned\n")
        for path in (ADAPTER, TRACE_SPEC):
            (root / path).write_bytes(b"transformed\n")
        refused()
        assert verify_research_inputs(root, (ADAPTER.as_posix(), TRACE_SPEC.as_posix())) == len(paths)
        g("add", ADAPTER.as_posix())
        refused((ADAPTER.as_posix(), TRACE_SPEC.as_posix()))
        g("reset", "-q", "HEAD", "--", ADAPTER.as_posix())
        assert verify_research_inputs(root, (ADAPTER.as_posix(), TRACE_SPEC.as_posix())) == len(paths)
        refused((helper.as_posix(),))
        print("Research raw host input guard: all expected outcomes (synthetic Git fixture)")


def test_prepare_order(root, helper):
    import tempfile
    from unittest.mock import patch
    adapter = root / ADAPTER
    pinned = adapter.read_bytes()
    transformed = b"transformed\n"
    with tempfile.TemporaryDirectory(prefix="mhac-prepare-canary-") as directory, \
            patch.dict(globals(), {"PIN": git(root, "rev-parse", "HEAD").decode().strip(),
                                   "TRACE_SPEC_BLOB": blob((root / TRACE_SPEC).read_bytes()),
                                   "patched_adapter": lambda original: transformed}):
        outside = pathlib.Path(directory).resolve() / "canary.txt"
        outside.write_bytes(pinned)
        def refused():
            before = adapter.read_bytes()
            canary = outside.read_bytes()
            helper_before = (root / helper).read_bytes()
            try:
                verify_research(root, prepare=True)
            except ValueError:
                assert adapter.read_bytes() == before and outside.read_bytes() == canary
                assert (root / helper).read_bytes() == helper_before
                return
            raise AssertionError("nonpristine research preparation admitted")
        (root / helper).write_bytes(b"dirty\n")
        refused()
        (root / helper).write_bytes(pinned)
        shadow = root / ROOT / "orchestration/shadow.py"
        shadow.write_bytes(b"shadow\n")
        git(root, "add", "-f", shadow.relative_to(root).as_posix())
        refused()
        git(root, "reset", "-q", "HEAD", "--", shadow.relative_to(root).as_posix())
        shadow.unlink()
        adapter.unlink()
        try:
            adapter.symlink_to(outside)
        except OSError as error:
            if getattr(error, "winerror", None) != 1314:
                raise
            print("Research preparation symlink control SKIP (Windows symlink privilege unavailable)")
        else:
            refused()
            assert adapter.is_symlink()
            adapter.unlink()
        for target in (outside, root / helper):
            adapter.hardlink_to(target)
            assert adapter.samefile(target) and adapter.stat().st_nlink >= 2
            assert verify_research_inputs(root) > 0  # Git bytes and mode remain pristine.
            refused()
            assert adapter.samefile(target) and target.read_bytes() == pinned
            adapter.unlink()
        adapter.write_bytes(pinned)
        assert verify_research(root, prepare=True) == digest(transformed)
        assert adapter.read_bytes() == transformed
        refused()  # Repeated preparation must preserve the already transformed bytes.
        adapter.write_bytes(pinned)
    print("Research preparation mutation-order and hardlink controls PASS (synthetic Git fixture)")


def verify_adapter_destination(root, path):
    """Reject pre-existing aliases before mutating the pinned adapter."""
    for entry in (path, *path.parents):
        if entry == root:
            break
        info = entry.lstat()
        require(not stat.S_ISLNK(info.st_mode) and not (
            getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT),
            "linked or reparse adapter destination: " + str(entry))
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
            "adapter destination must be an ordinary singly linked file")


def verify_research(root, prepare=False):
    require(git(root, "rev-parse", "HEAD").decode().strip() == PIN, "research HEAD mismatch")
    if prepare:
        verify_research_inputs(root)
    original = git(root, "show", "HEAD:" + ADAPTER.as_posix())
    expected = patched_adapter(original)
    original_spec = git(root, "show", "HEAD:" + TRACE_SPEC.as_posix())
    verify_trace_spec(original_spec, (root / TRACE_SPEC).read_bytes(), prepare)
    path = root / ADAPTER
    if prepare:
        verify_adapter_destination(root, path)
        require(path.read_bytes() == original, "adapter worktree not clean before preparation")
        path.write_bytes(expected)
    require(path.read_bytes() == expected, "local observation extension differs from exact prepared bytes")
    changes = git(root, "diff", "--name-only", "-z", "HEAD").decode().split("\0")
    verify_research_changes([p for p in changes if p], prepare)
    count = verify_research_inputs(root, [p for p in changes if p])
    print("Research raw host inputs verified:", count, flush=True)
    return digest(expected)


def failed_instance_identity(raw, checked, case):
    """Retain scoped identity even if a later native check failed."""
    reported = checked["checks"]["identity"]
    evidence = {"reported_identity_check": reported, "status": reported,
                "runtime_libraries_verified": False}
    if reported != "PASS":
        return evidence
    try:
        path = pathlib.Path(raw["loaded_module_path"])
        bundle = pathlib.Path(case["module_path"]).resolve()
        binary = (bundle / case["module_binary"]).resolve()
        require(binary.is_relative_to(bundle) and binary.is_file(), "declared binary missing or unconfined")
        require(path.is_absolute() and not path.is_symlink() and path.resolve() in (bundle, binary),
                "failed-phase runtime path differs from exact bundle/binary")
        kind = "bundle" if path.resolve() == bundle else "declared_binary"
        require(raw.get("loaded_path_kind", kind) == kind, "failed-phase runtime path kind mismatch")
        actual, expected = raw["plugin"], case["plugin"]
        keys = ("class_id", "controller_id", "name", "type")
        require(all(actual[k] == expected[k] for k in keys), "failed-phase runtime identity mismatch")
        inventory = actual["parameters"]
        require(isinstance(inventory, list) and [{k: p[k] for k in ("id", "name")} for p in inventory]
                == expected["parameters"], "failed-phase parameter inventory mismatch")
        require(all(type(p["value"]) in (int, float) and 0 <= p["value"] <= 1 and math.isfinite(p["value"])
                    for p in inventory), "failed-phase invalid normalized parameter")
        evidence.update(loaded_module_path=str(path), loaded_path_kind=kind,
                        plugin={k: actual[k] for k in keys}, parameters=inventory)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        evidence.update(status="INCONCLUSIVE", reason=str(exc))
    return evidence


def require_zero_observation(raw):
    count = raw.get("desktop_pre_observation_callbacks")
    require(type(count) is int and count == 0, "explicit zero-callback observation witness missing")


def qa(args):
    import os
    import platform
    root = args.research.resolve()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    result = {"status": "NOT RUN", "promotion_authorized": False, "cases": {},
              "host_kind": "instrumented Element; not ordinary stock host",
              "preset_scope": "fresh native VST3Client import before fixture replay",
              "restore_scope": "component captured after native graph reconstruction, before fixture replay; internal host reconstruction not independently traced"}
    try:
        result["adapter_sha256"] = verify_research(root)
        sys.path.insert(0, str(root / ROOT / "orchestration"))
        import common
        import run as hostrun
        import acquire
        from runtime_libraries import apply_runtime_environment, verify_loaded_runtime_libraries
        require(sys.platform in MODULES and platform.machine().lower() in ("x86_64", "amd64"), "unsupported native platform")
        target, rel = MODULES[sys.platform]
        result["platform"] = target
        desktop = pathlib.Path(__file__).resolve().parents[1]
        head = git(desktop, "rev-parse", "HEAD").decode().strip()
        q = args.handoff.resolve()
        receipt = common.load_json(q / "qa-receipt.json")
        require(receipt["schema"] == 1 and receipt["status"] == "QA_HOLD_NOT_ACCEPTED"
                and receipt["source_sha"] == head and receipt["platform"] == sys.platform,
                "same-job custody receipt/source/platform mismatch")
        require(receipt["module"] == BUNDLE + "/" + rel, "unexpected receipt module path")
        require(set(p.name for p in (q / "scan").iterdir()) == {BUNDLE}, "non-isolated scan root")
        bundle = (q / "scan" / BUNDLE).resolve()
        require(not (q / "scan" / BUNDLE).is_symlink(), "bundle symlink")
        common.verify_payload(bundle, receipt["bundle_files"])
        binary = common.confined(bundle, rel)
        require(common.sha256(binary) == receipt["module_sha256"], "same-job module hash mismatch")
        common.verify_architecture(binary, target)
        rights = desktop / "plugins/formant-insert/RIGHTS-AND-NOTICES.md"
        require(common.sha256(rights) == receipt["rights_sha256"], "rights record mismatch")
        # Independently bind the actual clean extraction and its source receipt.
        with __import__("zipfile").ZipFile(q / "Formant-Insert-QA-HOLD.zip") as z:
            members = set(z.namelist())
            require(len(members) == len(z.namelist()) and members ==
                    {BUNDLE+"/"+p for p in receipt["bundle_files"]} | {"qa-receipt.json", "RIGHTS-AND-NOTICES.md"},
                    "QA archive membership differs from receipt")
            require(z.testzip() is None and z.read("qa-receipt.json") == (q/"qa-receipt.json").read_bytes()
                    and digest(z.read("RIGHTS-AND-NOTICES.md")) == receipt["rights_sha256"], "QA archive metadata mismatch")
            for p, h in receipt["bundle_files"].items():
                require(digest(z.read(BUNDLE+"/"+p)) == h, "archive member hash mismatch")
        result.update(source_sha=head, module_sha256=receipt["module_sha256"], clean_extraction="PASS",
                      custody_archive_sha256=common.sha256(q/"Formant-Insert-QA-HOLD.zip"))
        host_receipt = common.load_json(args.host_receipt)
        executable = hostrun.verify_host_receipt(host_receipt, "element")
        result["host_executable_sha256"] = common.sha256(executable)
        result["host_source_sha"] = host_receipt["source_sha"]
        fixture = common.load_json(root / ROOT / "fixtures/effects/fi-w-a.json")
        # No fabricated Actions metadata or historical producer artifact identity.
        for name in ("artifact", "identity_basis", "source", "payload"):
            fixture.pop(name, None)
        fixture.update(platform=target, module_binary=rel, module_path=str(bundle),
                       desktop_qa=True, hold_reason="Desktop same-job native QA only")
        acquire.verify_moduleinfo(bundle, fixture)
        result["native_module"] = "NOT RUN"

        def phase(case, name, directory):
            directory.mkdir(parents=True)
            case = copy.deepcopy(case)
            case["invocation_id"] = str(uuid.uuid4())
            environment = hostrun.isolated_environment(directory/"isolated", host_receipt.get("environment"))
            apply_runtime_environment(environment, host_receipt)
            cp, rp = directory/"case.json", directory/"adapter.json"
            common.write_json(cp, case)
            process = common.bounded_process([str(executable), "--mhac-case", str(cp), "--mhac-output",
                                              str(rp), "--mhac-phase", name],
                    cwd=host_receipt.get("working_directory", str(executable.parent)),
                    log_path=directory/"process.log", timeout=180, env=environment)
            process["log_sha256"] = common.sha256(directory / "process.log")
            if process["timed_out"] or not rp.is_file():
                return {"status": "FAIL", "process": process,
                        "phase_error": "native process timed out or produced no report",
                        "adapter_report_present": rp.is_file()}, None
            try:
                raw = common.load_json(rp)
                checked, samples = hostrun.validate_report(raw, case, "element", name, directory)
            except (OSError, ValueError, KeyError, TypeError) as exc:
                return {"status": "FAIL", "process": process,
                        "phase_error": str(exc), "adapter_report_present": True,
                        "adapter_report_validated": False}, None
            try:
                hostrun.require_adapter_exit("element", checked["status"], process["returncode"], name)
            except common.QualificationError as exc:
                checked["adapter_reported_status"] = checked["status"]
                checked["status"] = "FAIL"
                checked["phase_exit_error"] = str(exc)
            if checked["status"] == "PASS":
                verify_loaded_runtime_libraries(raw, host_receipt)
            else:
                checked["failed_phase_identity"] = failed_instance_identity(raw, checked, case)
            checked["process"] = process
            # Only the positive primary stereo render, never the silent setup or controls.
            if checked["status"] == "PASS":
                measured = checked["measured_audio"]
                if measured["channels"] != 2 or not samples or len(samples) != 2 * measured["frames"]:
                    checked["adapter_reported_status"] = checked["status"]
                    checked["status"] = "FAIL"
                    checked["phase_error"] = "invalid measured primary stereo extent"
                else:
                    measured["channel_peaks"] = [max(abs(v) for v in samples[c::2]) for c in (0, 1)]
                    if 0.0 in measured["channel_peaks"]:
                        checked["adapter_reported_status"] = checked["status"]
                        checked["status"] = "FAIL"
                        checked["phase_error"] = "silent channel in dual-excitation primary stereo render"
            # retain component bytes even when native parameter comparison fails
            if name == "save":
                project = pathlib.Path(case["native_session_path"])
                capture_saved_components(checked, project, directory)
            else:
                from desktop_preset_observation import observe_restore_component
                # Separate diagnostic: no change to existing restore acceptance.
                checked["immediate_restore_component"] = observe_restore_component(
                    directory/"process.log", process, FIXTURE_FM01)
                checked["immediate_restore_component"]["native_phase_status"] = checked["status"]
                checked["pre_observation_callbacks"] = raw.get("desktop_pre_observation_callbacks")
                try:
                    require_zero_observation(raw)
                    checked["restored_component"] = preset_component(directory/"desktop-before-replay.vstpreset")
                except (OSError, ValueError) as exc:
                    checked["component_error"] = str(exc)
            if raw.get("parameter_mismatch") is not None:
                checked["parameter_mismatch"] = raw["parameter_mismatch"]
            if case.get("desktop_preset_input"):
                checked["preset_import_receipt"] = raw.get("desktop_preset_import")
                checked["preset_host_before"] = raw.get("desktop_preset_host_before")
                checked["preset_host_after"] = raw.get("desktop_preset_host_after")
                checked["preset_pre_observation_callbacks"] = raw.get("desktop_pre_observation_callbacks")
                try:
                    require_zero_observation(raw)
                    checked["imported_component"] = preset_component(directory/"desktop-before-replay.vstpreset")
                except (OSError, ValueError) as exc:
                    checked["component_error"] = str(exc)
            common.verify_payload(bundle, receipt["bundle_files"])
            return checked, samples

        active_reference_samples = None
        for mode in ("active", "stopped"):
            folder = output/mode
            case = copy.deepcopy(fixture)
            case.update(case_id="desktop-formant-"+mode, native_session_path=str(folder/"audition.els"))
            if mode == "stopped":
                case.pop("state_setup", None)
                case.pop("state_setup_rationale", None)
            item = result["cases"][mode] = {"status": "FAIL"}
            try:
                before, a = phase(case, "save", folder/"save")
                item["save"] = before
                if before["status"] != "PASS":
                    raise ValueError("native save/render did not pass")
                result["native_module"] = "PASS"
                session_hash = common.sha256(pathlib.Path(case["native_session_path"]))
                after, b = phase(case, "restore", folder/"restore")
                item["restore"] = after
                require(after["status"] == "PASS", "native fresh restore did not pass")
                require(common.sha256(pathlib.Path(case["native_session_path"])) == session_hash,
                        "project changed in restore")
                require(before["process"]["pid"] != after["process"]["pid"], "fresh process not witnessed")
                require(before["topology_sha256"] == after["topology_sha256"], "native graph topology differs")
                require(before["native_session_sha256"] == after["native_session_sha256"], "phase project identity differs")
                require(len(before["parameters"]) == len(after["parameters"]) and all(
                    x["id"] == y["id"] and x["name"] == y["name"] and abs(x["value"]-y["value"]) <= 1e-6
                    for x, y in zip(before["parameters"], after["parameters"])), "fresh-process parameter inventory/state differs")
                require(len(a) == len(b), "native audio length mismatch")
                item["max_audio_delta"] = max(abs(x-y) for x,y in zip(a,b))
                require(item["max_audio_delta"] <= case["expected"]["audio_abs_tolerance"], "native audio differs")
                require_fixture_components(before.get("saved_component", {}),
                                           before.get("exported_preset", {}),
                                           after.get("restored_component", {}))
                item["status"] = "PASS"
                if mode == "active":
                    active_reference_samples = a
            except (OSError, ValueError, KeyError, common.QualificationError) as exc:
                item["reason"] = str(exc)
        # Controls on the active fixture only (avoid repeated equivalent campaigns).
        if result["cases"]["active"]["status"] == "PASS":
            case = copy.deepcopy(fixture)
            case.update(case_id="desktop-formant-active", native_session_path=str(output/"active/audition.els"))
            result["controls"] = hostrun.negative_controls(case, "element", host_receipt, output/"controls", 180)
            case.update(case_id="desktop-formant-preset", native_session_path=str(output/"preset/audition.els"),
                        desktop_preset_input=str(output/"active/save/desktop-saved.vstpreset"))
            try:
                p, preset_samples = phase(case, "save", output/"preset/save")
                result["preset"] = p
                require(all(isinstance(p.get(key), list) and len(p[key]) == 6
                            for key in ("preset_host_before", "preset_host_after")),
                        "native preset host parameter snapshots missing")
                require(p["status"] == "PASS" and p.get("preset_import_receipt") == "PASS"
                        and p.get("imported_component", {}).get("status") == "PASS", "native preset import not qualified")
                # Import success and nonzero audio alone are not a roundtrip.
                # Use the same campaign\'s active-save stimulus and silent setup;
                # no fixture replay or comparison against an old binary.
                reference = result["cases"]["active"]["save"]
                restored = result["cases"]["active"]["restore"]
                require(p["process"]["pid"] not in (reference["process"]["pid"], restored["process"]["pid"]),
                        "fresh preset process not witnessed")
                require(p["topology_sha256"] == reference["topology_sha256"], "preset graph topology differs")
                require_fixture_components(p.get("imported_component", {}),
                                           p.get("saved_component", {}),
                                           p.get("exported_preset", {}))
                expected_component = reference["exported_preset"]["sha256"]
                require(all(p.get(key, {}).get("status") == "PASS" and
                            p[key]["sha256"] == expected_component
                            for key in ("imported_component", "saved_component", "exported_preset")),
                        "preset component or subsequent native save differs from source preset")
                require(active_reference_samples is not None and len(active_reference_samples) > 0 and
                        len(preset_samples) == len(active_reference_samples), "preset audio length differs")
                p["active_reference_audio_sha256"] = reference["measured_audio"]["sha256"]
                p["max_audio_delta"] = max(abs(x-y) for x,y in zip(active_reference_samples, preset_samples))
                require(math.isfinite(p["max_audio_delta"]) and
                        p["max_audio_delta"] <= case["expected"]["audio_abs_tolerance"], "preset audio differs")
                result["preset_status"] = "PASS"
            except (OSError, ValueError, KeyError, common.QualificationError) as exc:
                result["preset_status"] = "FAIL"
                result["preset_reason"] = str(exc)
        else:
            result["preset_status"] = "NOT RUN"
        if all(x["status"] == "PASS" for x in result["cases"].values()) and result.get("preset_status") == "PASS" and \
                len(result.get("controls", {})) == 4 and all(x["status"] == "PASS" for x in result["controls"].values()):
            result["status"] = "PASS"
        else:
            result["status"] = "FAIL"
    except Exception as exc:
        result["reason"] = str(exc)
    (output/"desktop-host-result.json").write_text(json.dumps(result, indent=2, sort_keys=True)+"\n", encoding="utf-8")
    # Only the compact textual receipt is intended for the public CI log.
    # No plugin, project, preset, WAV, host executable, or QA ZIP upload.
    print("DESKTOP_HOST_RESULT", json.dumps(result, sort_keys=True), flush=True)
    return 0 if result["status"] == "PASS" else 1


def self_test():
    test_research_input_guard()
    # Preparation and execution have different, exact mutation sets.
    adapter, spec = ADAPTER.as_posix(), TRACE_SPEC.as_posix()
    verify_research_changes([adapter], True)
    verify_research_changes([spec, adapter], False)
    for changed, prepare in (([adapter, spec], True), ([adapter], False),
                             ([adapter, spec, "unrelated"], False),
                             ([spec], False), ([adapter, adapter], True)):
        try:
            verify_research_changes(changed, prepare)
        except ValueError:
            continue
        raise AssertionError("unexpected tracked mutation set admitted")
    # A synthetic spec is not a valid substitute for either pinned input.
    for prepare in (True, False):
        try:
            verify_trace_spec(b"{}", b"{}", prepare)
        except ValueError:
            continue
        raise AssertionError("untrusted editor trace spec admitted")
    raw = FIXTURE_FM01
    assert digest(raw) == "1c928e88c306d00dc53a5dbfef161db46f59343ec7ac533313c866061ae2d503"
    assert raw == struct.pack("<4s4d", b"FM01", *struct.unpack("<4f", struct.pack("<4f", 0., .35, .75, .15)))
    canonical = component(raw)
    require_fixture_components(canonical, canonical, canonical)
    values = struct.unpack("<4d", raw[4:])
    valid_noncanonical = [struct.pack("<4s4d", b"FM01", *v) for v in (
        (0., .35, .75, .15), (-0., *values[1:]),
        (0., math.nextafter(values[1], math.inf), *values[2:]),
        (*values[:3], values[3]+5e-7), (1., .5, .85, 0.))]
    assert digest(valid_noncanonical[-1]) == "e7267e7f52707a978ace01b4a13b79ef884e5a9c187ee6162ab51d1044ee63b0"

    def refused(fn, *args):
        try:
            fn(*args)
        except ValueError:
            return
        raise AssertionError("incorrect exact-state acceptance")

    for data in valid_noncanonical:
        record = component(data)
        assert record["status"] == "FAIL"
        for i in range(3):
            mixed = [canonical]*3
            mixed[i] = record
            refused(require_fixture_components, *mixed)
        # PASS labels alone cannot erase distinct bytes or hashes.
        refused(require_fixture_components, canonical, dict(record, status="PASS"), canonical)
    for x in (5e-7, math.nextafter(0., 1.), float("nan"), float("inf"), -1., 2.):
        refused(component, struct.pack("<4s4d", b"FM01", x, *values[1:]))
    for x in ({}, dict(canonical, sha256="0"*64), dict(canonical, hex="00"*36)):
        refused(require_fixture_components, canonical, x, canonical)
    refused(require_fixture_components, canonical, canonical)
    enc = "".join(ALPHABET[(int.from_bytes(raw, "little") >> i) & 63] for i in range(0,len(raw)*8,6))
    assert decode_juce(str(len(raw))+"."+enc) == raw
    assert component(raw)["status"] == "PASS"
    assert component(struct.pack("<4s4d", b"FM01", 1., .5, .85, 0.))["status"] == "FAIL"
    for bad in (raw[:-1], raw+b"\0", b"BAD!"+raw[4:], struct.pack("<4s4d",b"FM01",float("nan"),0,0,0)):
        try:
            component(bad)
        except ValueError:
            continue
        raise AssertionError("malformed component admitted")
    import tempfile
    def encode(data):
        bits = int.from_bytes(data, "little")
        return str(len(data))+"."+"".join(ALPHABET[(bits >> i) & 63] for i in range(0,len(data)*8,6))
    inner = ("<VST3PluginState><IComponent>"+encode(raw)+"</IComponent></VST3PluginState>").encode()
    outer = encode(b"VC2!"+struct.pack("<I",len(inner))+inner+b"\0")
    with tempfile.TemporaryDirectory() as tmp:
        d = pathlib.Path(tmp)
        bundle = d/"Formant.vst3"
        bundle.mkdir()
        (bundle/"module").touch()
        plugin = {"class_id": "CID", "controller_id": "CTL", "name": "Formant", "type": "effect",
                  "parameters": [{"id": "3100", "name": "Bypass"}]}
        case = {"module_path": str(bundle), "module_binary": "module", "plugin": plugin}
        report = {"loaded_module_path": str(bundle/"module"), "loaded_path_kind": "declared_binary",
                  "plugin": copy.deepcopy(plugin)}
        report["plugin"]["parameters"][0]["value"] = 0.0
        checked = {"checks": {"identity": "PASS"}}
        assert failed_instance_identity(report, checked, case)["status"] == "PASS"
        for key, value in (("loaded_module_path", str(d/"other")), ("loaded_path_kind", "bundle"), ("plugin", {})):
            bad = copy.deepcopy(report)
            bad[key] = value
            assert failed_instance_identity(bad, checked, case)["status"] == "INCONCLUSIVE"
        for key, value in (("class_id", "other"), ("controller_id", "other"), ("parameters", [])):
            bad = copy.deepcopy(report)
            bad["plugin"][key] = value
            assert failed_instance_identity(bad, checked, case)["status"] == "INCONCLUSIVE"
        # Bounds must precede float coercion: JSON can carry oversized integers.
        for value in (float("nan"), float("inf"), -float("inf"), 10**400, -(10**400),
                      -1, 2, True, False, "0", None):
            bad = copy.deepcopy(report)
            bad["plugin"]["parameters"][0]["value"] = value
            assert failed_instance_identity(json.loads(json.dumps(bad)), checked, case)["status"] == "INCONCLUSIVE"
        for value in (0, 1, 0.35):
            good = copy.deepcopy(report)
            good["plugin"]["parameters"][0]["value"] = value
            assert failed_instance_identity(good, checked, case)["status"] == "PASS"
        assert failed_instance_identity({}, {"checks": {"identity": "NOT RUN"}}, case)["status"] == "NOT RUN"
        require_zero_observation({"desktop_pre_observation_callbacks": 0})
        for observation in ({}, *({"desktop_pre_observation_callbacks": v} for v in (None, False, 0.0, 1, -1, "0"))):
            try:
                require_zero_observation(observation)
            except ValueError:
                continue
            raise AssertionError("invalid callback witness accepted")
        project, xml, preset = d/"native.els", d/"session.xml", d/"native.vstpreset"
        def fixture_tree(state):
            def ci(value):
                data = value.to_bytes((value.bit_length()+7)//8, "little")
                return bytes([len(data)])+data
            def string(value):
                return value.encode("utf-8")+b"\0"
            def node(tag, props, children=()):
                data = string(tag)+ci(len(props))
                for key, value in props:
                    body = b"\x01"+struct.pack("<i", value) if type(value) is int else b"\x05"+string(value)
                    data += string(key)+ci(len(body))+body
                return data+ci(len(children))+b"".join(children)
            p = [("id",100),("type","plugin"),("name","MHAC FORMANT INSERT"),("format","VST3"),
                 ("uuid","plugin-uuid"),("identifier","module-path"),("pluginIdentifierString","plugin-key"),
                 ("state",state)]
            g = [("type","Graph"),("uuid","graph-uuid"),("name","pilot-graph")]
            data = node("Session", [], [node("graphs", [], [node("Node",g,[node("nodes",[],[node("Node",p)])])])])
            root = ET.Element("Session")
            graph = ET.SubElement(ET.SubElement(root,"graphs"),"Node",dict(g))
            ET.SubElement(ET.SubElement(graph,"nodes"),"Node",{k:str(v) for k,v in p})
            return data, ET.tostring(root)
        tree, inspection = fixture_tree(outer)
        xml.write_bytes(inspection)
        for window in (15, 31):
            writer = zlib.compressobj(wbits=window)
            project.write_bytes(writer.compress(tree)+writer.flush())
            assert session_component(project, xml)["status"] == "PASS"
        for bad in (tree.replace(b"state\0",b"stale\0"), tree[:-1], tree+b"\0",
                    tree.replace(b"id\0\x01\x05\x01\x64\0\0\0", b"id\0\x01\x05\x01\x65\0\0\0"),
                    tree.replace(b"uuid\0",b"name\0",1),
                    tree.replace(b"state\0",b"other\0"),
                    tree.replace(b"\x05"+outer.encode()+b"\0",b"\x08"+outer.encode()+b"\0")):
            assert bad != tree
            project.write_bytes(zlib.compress(bad))
            refused(session_component, project, xml)
        project.write_bytes(zlib.compress(tree))
        xml.write_bytes(inspection.replace(b"plugin-uuid",b"wrong-uuid"))
        refused(session_component, project, xml)
        xml.write_bytes(inspection)
        project.write_bytes(zlib.compress(b"unrelated"))
        try:
            session_component(project, xml)
        except ValueError:
            pass
        else:
            raise AssertionError("unbound XML accepted")
        preset.write_bytes(b"VST3"+struct.pack("<I",1)+CID.encode()+struct.pack("<Q",48+len(raw))
                           +raw+b"List"+struct.pack("<I",1)+struct.pack("<4sQQ",b"Comp",48,len(raw)))
        assert preset_component(preset)["status"] == "PASS"
        # Project serialization and later preset export are distinct observations.
        # A bad project must not erase an independently readable preset (or vice versa).
        valid_project = zlib.compress(tree)
        valid_xml = xml.read_bytes()
        valid_preset = preset.read_bytes()
        stale_raw = struct.pack("<4s4d", b"FM01", 1., .5, .85, 0.)
        stale_inner = ("<VST3PluginState><IComponent>"+encode(stale_raw)+"</IComponent></VST3PluginState>").encode()
        stale_outer = encode(b"VC2!"+struct.pack("<I",len(stale_inner))+stale_inner+b"\0")
        stale_tree, stale_xml = fixture_tree(stale_outer)
        stale_project = zlib.compress(stale_tree)
        saved_xml = d/"session-inspect.xml"
        saved_preset = d/"desktop-saved.vstpreset"
        for project_data, xml_data, preset_data, statuses in (
            (valid_project, valid_xml, valid_preset, ("PASS", "PASS")),
            (b"bad zlib header", valid_xml, valid_preset, (None, "PASS")),
            (zlib.compress(b"unrelated"), valid_xml, valid_preset, (None, "PASS")),
            (valid_project, b"<broken", valid_preset, (None, "PASS")),
            (valid_project, None, valid_preset, (None, "PASS")),
            (valid_project, valid_xml, b"bad", ("PASS", None)),
            (b"bad zlib header", valid_xml, b"bad", (None, None)),
            (stale_project, stale_xml, valid_preset, ("FAIL", "PASS")),
        ):
            inputs = ((project, project_data), (saved_xml, xml_data), (saved_preset, preset_data))
            for filename, payload in inputs:
                if payload is None:
                    filename.unlink(missing_ok=True)
                else:
                    filename.write_bytes(payload)
            evidence = {}
            capture_saved_components(evidence, project, d)
            keys = ("saved_component", "exported_preset")
            assert tuple(evidence.get(k, {}).get("status") for k in keys) == statuses
            assert set(evidence.get("component_errors", {})) == {k for k, v in zip(keys, statuses) if v is None}
            assert all(filename.read_bytes() == payload for filename, payload in inputs if payload is not None)
        # Validate emitted v1 framing, not arbitrary native import support.
        comp = (b"Comp", 48, len(raw))
        cont = (b"Cont", 48+len(raw), 4)
        def framed(version, entries):
            payload = raw+b"abcd"
            return (b"VST3"+struct.pack("<I",version)+CID.encode()+struct.pack("<Q",48+len(payload))
                    +payload+b"List"+struct.pack("<I",len(entries))
                    +b"".join(struct.pack("<4sQQ",*entry) for entry in entries))
        for entries in ((comp, cont), (cont, comp), (comp, (b"Cont",48,0))):
            preset.write_bytes(framed(1, entries))
            assert preset_component(preset)["status"] == "PASS"
        for version, entries in ((0,(comp,cont)), (2147483647,(comp,cont)),
                                 (1,(comp,(b"Cont",48,len(raw)))),
                                 (1,(comp,(b"Cont",48+len(raw)-1,4))),
                                 (1,(comp,comp)), (1,(comp,(b"Cont",48+len(raw),5)))):
            preset.write_bytes(framed(version, entries))
            try:
                preset_component(preset)
            except ValueError:
                continue
            raise AssertionError("invalid emitted preset framing admitted")
        preset.write_bytes(framed(1,(comp,cont))+b"\0")
        try:
            preset_component(preset)
        except ValueError:
            pass
        else:
            raise AssertionError("malformed preset accepted")
    print("FM01 decoder and synthetic project/preset framing self-test PASS (not native evidence)")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--research", type=pathlib.Path)
    p.add_argument("--prepare-host", action="store_true")
    p.add_argument("--verify-host-inputs", choices=("pristine", "prepared"))
    p.add_argument("--self-test", action="store_true")
    p.add_argument("--handoff", type=pathlib.Path)
    p.add_argument("--host-receipt", type=pathlib.Path)
    p.add_argument("--output", type=pathlib.Path)
    args = p.parse_args()
    if args.self_test:
        self_test()
        return 0
    require(args.research is not None, "pinned research checkout required")
    if args.verify_host_inputs:
        root = args.research.resolve()
        require(git(root, "rev-parse", "HEAD").decode().strip() == PIN, "research HEAD mismatch")
        if args.verify_host_inputs == "pristine":
            print("Research pristine raw host inputs verified:", verify_research_inputs(root), flush=True)
        else:
            verify_research(root)
        return 0
    if args.prepare_host:
        print("Desktop observation-only adapter SHA256", verify_research(args.research.resolve(), prepare=True))
        return 0
    require(all((args.handoff, args.host_receipt, args.output)), "native QA inputs missing")
    return qa(args)


if __name__ == "__main__":
    raise SystemExit(main())
