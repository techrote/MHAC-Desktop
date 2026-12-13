"""Desktop-only host preset cache correction experiment and live observations.

Extend the pinned trace specification only in the local research checkout.
Refresh the host cache after successful preset load, never the processor.
A malformed native load must be refused without state or cache changes.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re

SPEC = "tools/experimental/vst-host-qualification/adapters/element/editor_trace_spec.json"
SPEC_BLOB = "98b1838c7f80271fc252c4a2c0d73ad3dc8e6f29"
JUCE = "7c9d3783b127263d72bb65fe0a7e2dc8a02a7ac2"
HEADER = "modules/juce_audio_processors_headless/format_types/juce_VST3PluginFormatImpl.h"
HEADER_BLOB = "feeb930012d3b3eb116712567e3f5c909629b143"
IDS = {3100, 3101, 3102, 3103}
OLD = """        return Vst::PresetFile::loadPreset (memoryStream.get(), holder->cidOfComponent,
                                            holder->component.get(), editController.get(), nullptr);"""
NEW = r'''        const auto desktopObserve = [this] (const char* stage)
        {
            std::fprintf (stderr, "DESKTOP_PRESET_SYNC stage=%s controller=%d\n",
                          stage, static_cast<int> (editController != nullptr));
            if (editController != nullptr)
                for (auto* parameter : getParameters())
                {
                    auto* vst3Param = static_cast<VST3Parameter*> (parameter);
                    const auto id = vst3Param->getParamID();
                    if (id >= 3100 && id <= 3103)
                        std::fprintf (stderr, "DESKTOP_PRESET_PARAM stage=%s id=%u controller=%.17g cache=%.17g\n",
                                      stage, static_cast<unsigned> (id),
                                      static_cast<double> (editController->getParamNormalized (id)),
                                      static_cast<double> (vst3Param->getValue()));
                }
            std::fflush (stderr);
        };
        const auto desktopLoad = [this] (auto* stream, const char* kind)
        {
            const auto loaded = Vst::PresetFile::loadPreset (stream, holder->cidOfComponent,
                                                             holder->component.get(), editController.get(), nullptr);
            const bool refreshed = loaded && editController != nullptr;
            if (refreshed)
                resetParameters();
            std::fprintf (stderr, "DESKTOP_PRESET_LOAD kind=%s result=%d refreshed=%d\n",
                          kind, static_cast<int> (loaded), static_cast<int> (refreshed));
            return loaded;
        };
        desktopObserve ("before");
        const auto beforeMalformed = getPreset();
        MemoryBlock malformed (64, true);
        VSTComSmartPtr malformedStream { new MemoryStream (malformed.getData(), (int) malformed.getSize()),
                                        IncrementRef::no };
        if (malformedStream != nullptr)
            desktopLoad (malformedStream.get(), "malformed");
        const auto afterMalformed = getPreset();
        std::fprintf (stderr, "DESKTOP_PRESET_REFUSAL unchanged=%d\n",
                      static_cast<int> (beforeMalformed.getSize() != 0 && beforeMalformed == afterMalformed));
        desktopObserve ("after-refusal");
        const auto loaded = desktopLoad (memoryStream.get(), "valid");
        desktopObserve ("after-load");
        return loaded;'''

RESTORE_OLD = '''            if (componentStream != nullptr && holder->component != nullptr)
                holder->component->setState (componentStream.get());'''
RESTORE_NEW = r'''            if (componentStream != nullptr && holder->component != nullptr)
            {
                auto encodeFM01 = [] (MemoryStream& stream, char (&out)[73])
                {
                    out[0] = '-'; out[1] = '\0';
                    if (stream.getSize() != 36 || stream.getData() == nullptr)
                        return false;
                    const auto* bytes = static_cast<const unsigned char*> (static_cast<const void*> (stream.getData()));
                    if (bytes[0] != 'F' || bytes[1] != 'M' || bytes[2] != '0' || bytes[3] != '1')
                        return false;
                    for (int i = 0; i < 36; ++i)
                    {
                        out[2*i] = "0123456789abcdef"[bytes[i] >> 4];
                        out[2*i+1] = "0123456789abcdef"[bytes[i] & 15];
                    }
                    out[72] = '\0';
                    return true;
                };
                char input[73] {};
                const bool observed = encodeFM01 (*componentStream, input);
                const auto setResult = holder->component->setState (componentStream.get());
                if (observed)
                {
                    VSTComSmartPtr readback { new MemoryStream(), IncrementRef::no };
                    char output[73] { '-', '\0' };
                    const auto getResult = setResult == Steinberg::kResultOk && readback != nullptr
                                         ? holder->component->getState (readback.get()) : Steinberg::kResultFalse;
                    if (getResult == Steinberg::kResultOk)
                        encodeFM01 (*readback, output);
                    std::fprintf (stderr, "DESKTOP_RESTORE_COMPONENT set_ok=%d get_ok=%d input=%s output=%s\n",
                                  static_cast<int> (setResult == Steinberg::kResultOk),
                                  static_cast<int> (getResult == Steinberg::kResultOk), input, output);
                    std::fflush (stderr);
                }
            }'''


def need(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def blob(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode("ascii") + b"\0" + data).hexdigest()


def prepare(root):
    from desktop_host_qa import verify_adapter_destination
    path = root / SPEC
    verify_adapter_destination(root, path)
    raw = path.read_bytes()
    need(blob(raw) == SPEC_BLOB, "original editor trace spec blob mismatch")
    spec = json.loads(raw)
    need(spec["juce_commit"] == JUCE, "JUCE commit mismatch")
    records = [x for x in spec["files"] if x["path"] == HEADER]
    need(len(records) == 1 and records[0]["git_blob"] == HEADER_BLOB, "header pin mismatch")
    edits = records[0]["edits"]
    need(any("#include <cstdio>" in new for old, new in edits), "stdio include missing")
    need(all(OLD not in old and OLD not in new for old, new in edits), "preset hook already present")
    edits.append([OLD, NEW])
    need(all(RESTORE_OLD not in old and RESTORE_OLD not in new for old, new in edits), "restore hook already present")
    edits.append([RESTORE_OLD, RESTORE_NEW])
    data = (json.dumps(spec, indent=2) + "\n").encode("utf-8")
    path.write_bytes(data)
    print("DESKTOP_PRESET_SPEC", json.dumps({"original_git_blob": SPEC_BLOB,
          "juce_commit": JUCE, "header_git_blob": HEADER_BLOB, "spec_sha256": sha(data)}))


def parse(text):
    lines = [x.strip() for x in text.splitlines() if x.startswith("DESKTOP_PRESET_")]
    need(len(lines) == 18, "expected three snapshots, two loader results and refusal witness")
    result = {}
    pos = 0
    for stage in ("before", "after-refusal", "after-load"):
        if stage != "before":
            kind = "malformed" if stage == "after-refusal" else "valid"
            match = re.fullmatch(r"DESKTOP_PRESET_LOAD kind=(\S+) result=([01]) refreshed=([01])", lines[pos])
            need(match is not None and match[1] == kind, "missing actual loader result")
            result[kind] = {"loaded": match[2] == "1", "refreshed": match[3] == "1"}
            pos += 1
            if kind == "malformed":
                need(lines[pos] in ("DESKTOP_PRESET_REFUSAL unchanged=0", "DESKTOP_PRESET_REFUSAL unchanged=1"),
                     "missing refusal state witness")
                result["refusal_unchanged"] = lines[pos].endswith("=1")
                pos += 1
        need(lines[pos] == f"DESKTOP_PRESET_SYNC stage={stage} controller=1",
             "missing live controller at " + stage)
        pos += 1
        values = {}
        for _ in IDS:
            m = re.fullmatch(r"DESKTOP_PRESET_PARAM stage=(\S+) id=(\d+) controller=(\S+) cache=(\S+)", lines[pos])
            pos += 1
            need(m is not None and m[1] == stage, "invalid observation stage")
            pid, ctrl, cache = int(m[2]), float(m[3]), float(m[4])
            need(pid in IDS and pid not in values and all(math.isfinite(v) and 0 <= v <= 1
                 for v in (ctrl, cache)), "invalid/duplicate parameter observation")
            values[pid] = {"controller": ctrl, "cache": cache}
        result[stage] = values
    return result


def qualification_errors(result):
    errors = []
    if result["malformed"] != {"loaded": False, "refreshed": False}:
        errors.append("malformed load was not refused without refresh")
    if not result["refusal_unchanged"] or result["before"] != result["after-refusal"]:
        errors.append("malformed load changed preset or observed parameters")
    if result["valid"] != {"loaded": True, "refreshed": True}:
        errors.append("valid load or guarded cache refresh failed")
    # JUCE caches normalized values as float; the held controller returns double.
    if any(abs(v["controller"] - v["cache"]) > 1e-7 for v in result["after-load"].values()):
        errors.append("controller and host cache differ after successful load")
    return errors


def read_phase_log(path, process):
    need(isinstance(process, dict) and process.get("log") == str(path.resolve())
         and process.get("timed_out") is False, "preset process log identity mismatch")
    limit = 16 * 1024 * 1024
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    need(len(data) <= limit, "diagnostic log exceeds bound")
    need(process.get("log_sha256") == sha(data), "preset process log digest mismatch")
    return data


def observe_restore_component(path, process, expected):
    """Diagnostic only: retain actual immediate post-setState observation."""
    result = {"status": "UNESTABLISHED"}
    try:
        data = read_phase_log(path, process)
        result["log_sha256"] = sha(data)
        rows = [x for x in data.splitlines() if x.startswith(b"DESKTOP_RESTORE_COMPONENT")]
        need(len(rows) == 1, "expected exactly one restore component marker")
        m = re.fullmatch(rb"DESKTOP_RESTORE_COMPONENT set_ok=([01]) get_ok=([01]) input=([0-9a-f]{72}) output=([0-9a-f]{72}|-)", rows[0])
        need(m is not None, "malformed restore component marker")
        result.update(set_ok=m[1] == b"1", get_ok=m[2] == b"1",
                      input_hex=m[3].decode("ascii"), output_hex=m[4].decode("ascii"))
        result["status"] = "MATCH" if m[1] == m[2] == b"1" and m[3] == m[4] == expected.hex().encode() else "MISMATCH"
    except (OSError, ValueError) as exc:
        result["reason"] = str(exc)
    return result


def report(root, host_receipt, output):
    host = json.loads(host_receipt.read_text(encoding="utf-8"))
    native = json.loads((output / "desktop-host-result.json").read_text(encoding="utf-8"))
    trace = host["editor_trace_source"]
    need(host["status"] == "PASS" and trace["juce_commit"] == JUCE, "host build identity mismatch")
    need(trace["spec_sha256"] == sha((root / SPEC).read_bytes()), "trace spec identity mismatch")
    records = [x for x in trace["files"] if x["path"].replace("\\", "/") == HEADER]
    need(len(records) == 1 and records[0]["git_blob"] == HEADER_BLOB, "trace header identity mismatch")
    need(native["host_executable_sha256"] == host["executable_sha256"], "native host hash mismatch")
    path = output / "preset/save/process.log"
    data = read_phase_log(path, native.get("preset", {}).get("process"))
    result = parse(data.decode("utf-8", errors="replace"))
    errors = qualification_errors(result)
    if native.get("preset", {}).get("preset_pre_observation_callbacks") != 0:
        errors.append("zero pre-observation callbacks not witnessed")
    print("DESKTOP_PRESET_OBSERVATION", json.dumps({
        "status": "CACHE_SYNC_FAIL" if errors else "CACHE_SYNC_PASS", "errors": errors,
        "source_sha": native["source_sha"],
        "module_sha256": native["module_sha256"], "host_sha256": host["executable_sha256"],
        "spec_sha256": trace["spec_sha256"], "instrumented_header_sha256": records[0]["instrumented_sha256"],
        "process_log_sha256": sha(data), "observations": result}, sort_keys=True))
    need(not errors, "; ".join(errors))


def self_test():
    rows = []
    for stage in ("before", "after-refusal", "after-load"):
        if stage == "after-refusal":
            rows.extend(("DESKTOP_PRESET_LOAD kind=malformed result=0 refreshed=0",
                         "DESKTOP_PRESET_REFUSAL unchanged=1"))
        if stage == "after-load":
            rows.append("DESKTOP_PRESET_LOAD kind=valid result=1 refreshed=1")
        rows.append(f"DESKTOP_PRESET_SYNC stage={stage} controller=1")
        for pid in sorted(IDS):
            ctrl, cache = (.35, .3500000238) if stage == "after-load" else (.5, .5)
            rows.append(f"DESKTOP_PRESET_PARAM stage={stage} id={pid} controller={ctrl} cache={cache}")
    good = "\n".join(rows)
    assert not qualification_errors(parse(good))
    for bad in (good + "\n" + rows[0], good.replace("id=3101", "id=3100", 1),
                good.replace("controller=0.5", "controller=nan", 1),
                good.replace("controller=1", "controller=0", 1), "\n".join(rows[:-1])):
        try:
            parse(bad)
        except ValueError:
            continue
        raise AssertionError("invalid trace accepted")
    for bad in (good.replace("kind=malformed result=0", "kind=malformed result=1"),
                good.replace("kind=malformed result=0 refreshed=0", "kind=malformed result=0 refreshed=1"),
                good.replace("unchanged=1", "unchanged=0"),
                good.replace("stage=after-refusal id=3100 controller=0.5", "stage=after-refusal id=3100 controller=0.4"),
                good.replace("kind=valid result=1 refreshed=1", "kind=valid result=1 refreshed=0"),
                good.replace("cache=0.3500000238", "cache=0.5")):
        assert qualification_errors(parse(bad)), "negative cache/refusal witness admitted"
    # Bind the parser to the actual phase log, not a later substitute.
    import contextlib
    import io
    import tempfile
    with tempfile.TemporaryDirectory(prefix="mhac preset receipt ") as tmp:
        root = Path(tmp)
        output = root / "results"
        path = output / "preset/save/process.log"
        path.parent.mkdir(parents=True)
        spec = root / SPEC
        spec.parent.mkdir(parents=True)
        spec.write_bytes(b"synthetic spec")
        host_path = root / "host.json"
        host = {"status": "PASS", "executable_sha256": "a" * 64,
                "editor_trace_source": {"juce_commit": JUCE, "spec_sha256": sha(spec.read_bytes()),
                    "files": [{"path": HEADER, "git_blob": HEADER_BLOB, "instrumented_sha256": "b" * 64}]}}
        host_path.write_text(json.dumps(host), encoding="utf-8")
        failed = good.replace("kind=valid result=1 refreshed=1", "kind=valid result=1 refreshed=0").encode()
        passed = good.encode()
        process = {"log": str(path.resolve()), "timed_out": False, "log_sha256": sha(failed)}
        native = {"source_sha": "c" * 40, "module_sha256": "d" * 64,
                  "host_executable_sha256": host["executable_sha256"],
                  "preset": {"preset_pre_observation_callbacks": 0, "process": process}}
        def check(data, expected):
            path.write_bytes(data)
            (output / "desktop-host-result.json").write_text(json.dumps(native), encoding="utf-8")
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    report(root, host_path, output)
            except ValueError as exc:
                need(str(exc) == expected, "unexpected fixture refusal: " + str(exc))
            else:
                need(expected is None, "invalid phase log accepted")
        check(failed, "valid load or guarded cache refresh failed")
        check(passed, "preset process log digest mismatch")
        process["log_sha256"] = sha(passed)
        check(passed, None)
        process["log"] = str(root / "other.log")
        check(passed, "preset process log identity mismatch")
        process["log"] = str(path.resolve())
        process["timed_out"] = True
        check(passed, "preset process log identity mismatch")
        process["timed_out"] = False
        del process["log_sha256"]
        check(passed, "preset process log digest mismatch")
        process["log_sha256"] = sha(passed)
        check(b"x" * (16 * 1024 * 1024 + 1), "diagnostic log exceeds bound")
        check(passed, None)
        from desktop_host_qa import FIXTURE_FM01
        hx = FIXTURE_FM01.hex().encode("ascii")
        marker = b"DESKTOP_RESTORE_COMPONENT set_ok=1 get_ok=1 input=" + hx + b" output=" + hx
        for data, expected in ((marker, "MATCH"), (marker.replace(b"get_ok=1", b"get_ok=0"), "MISMATCH"),
                               (marker.replace(b"output=" + hx, b"output=-"), "MISMATCH"),
                               (marker + b"\n" + marker, "UNESTABLISHED"), (marker[:-1], "UNESTABLISHED")):
            path.write_bytes(data)
            process["log_sha256"] = sha(data)
            need(observe_restore_component(path, process, FIXTURE_FM01)["status"] == expected,
                 "restore component diagnostic fixture mismatch")
        path.write_bytes(marker)
        process["log_sha256"] = "0" * 64
        need(observe_restore_component(path, process, FIXTURE_FM01)["status"] == "UNESTABLISHED",
             "unauthenticated restore marker admitted")
    print("Desktop preset cache/refusal parser and phase-log fixtures PASS (not native evidence)")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("prepare", "report", "self-test"))
    p.add_argument("--research", type=Path)
    p.add_argument("--host-receipt", type=Path)
    p.add_argument("--output", type=Path)
    a = p.parse_args()
    if a.mode == "prepare":
        prepare(a.research)
    elif a.mode == "report":
        report(a.research, a.host_receipt, a.output)
    else:
        self_test()
