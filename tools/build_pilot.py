"""Build the single reviewed-source pilot; no publishing or acceptance claims."""
import argparse
import hashlib
import json
import pathlib
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parents[1]
CAT = json.loads((ROOT / "catalogue.json").read_text(encoding="utf-8"))

def run(*args, capture=False):
    print("+", *map(str, args), flush=True)
    return subprocess.check_output(list(map(str,args)), text=True).strip() if capture else subprocess.run(list(map(str,args)), check=True)

def build_tool(name):
    found = shutil.which(name)
    if not found:
        raise SystemExit("Missing producer build tool: " + name)
    return str(pathlib.Path(found).absolute())


def pin(path, sha, *, recurse=False):
    if run("git", "-C", path, "rev-parse", "HEAD", capture=True) != sha:
        raise SystemExit("SDK pin mismatch: " + str(path))
    def git(*args):
        return subprocess.check_output(["git", "-C", str(path), *args])
    # Lowercase tags mean assume-unchanged; S/s means skip-worktree.
    for entry in git("ls-files", "-v", "-z").split(b"\0"):
        if entry and (entry[:1].islower() or entry[:1] == b"S"):
            raise SystemExit("SDK index flags: " + str(path) + ": " + repr(entry))
    if run("git", "-C", path, "status", "--porcelain", "--untracked-files=no", capture=True):
        raise SystemExit("SDK tracked changes: " + str(path))
    if git("ls-files", "--others", "-z"):
        raise SystemExit("Unexpected SDK source entries: " + str(path))
    # The documented LF checkout policy requires exact raw blob bytes.
    for entry in git("ls-tree", "-r", "-z", sha).split(b"\0"):
        if not entry:
            continue
        meta, name = entry.split(b"\t", 1)
        mode, kind, expected = meta.decode("ascii").split()
        p = path / name.decode("utf-8")
        if mode == "160000" and kind == "commit":
            if recurse:
                pin(p, expected, recurse=True)
            continue
        if (mode not in ("100644", "100755") or kind != "blob" or not p.is_file()
                or any(q.is_symlink() for q in (p, *p.parents) if q != path and path in q.parents)):
            raise SystemExit("Nonordinary SDK input: " + str(p))
        data = p.read_bytes()
        actual = hashlib.sha1(("blob %d\0" % len(data)).encode() + data).hexdigest()
        if actual != expected:
            raise SystemExit("SDK raw input mismatch: " + str(p))


def verify_sdk_metadata(metadata, lock, tree_entries):
    """Bind the packaged lock and catalogue to the selected SDK root tree."""
    if (metadata.get("version") != "3.8.0 build 66"
            or metadata.get("root") != "9fad9770f2ae8542ab1a548a68c1ad1ac690abe0"):
        raise SystemExit("SDK catalogue version/root mismatch")
    gitlinks = {}
    for entry in tree_entries.split(b"\0"):
        if not entry:
            continue
        meta, name = entry.split(b"\t", 1)
        mode, kind, sha = meta.decode("ascii").split()
        if mode == "160000" and kind == "commit":
            gitlinks[name.decode("utf-8")] = sha
    if not gitlinks or metadata.get("gitlinks") != gitlinks:
        raise SystemExit("SDK catalogue gitlink inventory mismatch")
    expected = ("VST3 SDK: " + metadata["version"] + "\nroot=" + metadata["root"] + "\n"
                + "".join(name + "=" + sha + "\n" for name, sha in sorted(gitlinks.items()))).encode("utf-8")
    if lock != expected:
        raise SystemExit("SDK packaged lock mismatch")


def verify_desktop_inputs(root, source_sha):
    """Bind raw producer inputs to the named commit, not just Git's normalized status."""
    paths = ("plugins/formant-insert", "catalogue.json", "tools/build_pilot.py", "tools/stage_pilot.py")
    def git(*args):
        return subprocess.check_output(["git", "-C", str(root), *args])
    if git("rev-parse", "HEAD").decode().strip() != source_sha:
        raise SystemExit("Desktop checkout changed")
    entries = git("ls-tree", "-r", "-z", source_sha, "--", *paths)
    found = set()
    for entry in entries.split(b"\0"):
        if not entry:
            continue
        meta, name = entry.split(b"\t", 1)
        mode, kind, expected = meta.decode("ascii").split()
        rel = name.decode("utf-8")
        p = root / rel
        if (mode not in ("100644", "100755") or kind != "blob" or not p.is_file()
                or any(q.is_symlink() for q in (p, *p.parents) if q != root and root in q.parents)):
            raise SystemExit("Nonordinary Desktop input: " + rel)
        data = p.read_bytes()
        actual = hashlib.sha1(("blob %d\0" % len(data)).encode() + data).hexdigest()
        if actual != expected:
            raise SystemExit("Desktop raw input mismatch: " + rel)
        found.add(rel)
    if not all(p in found for p in paths[1:]) or not any(p.startswith(paths[0] + "/") for p in found):
        raise SystemExit("Missing committed Desktop inputs")
    # Do not allow local headers or ignored generated files in the producer source tree.
    source = root / paths[0]
    for p in source.rglob("*"):
        if p.is_symlink() or (not p.is_dir() and p.relative_to(root).as_posix() not in found):
            raise SystemExit("Unexpected Desktop source entry: " + p.relative_to(root).as_posix())
    if git("diff", "--cached", "--name-only", "-z", source_sha, "--", *paths):
        raise SystemExit("Staged Desktop input changes")


def load_stage(root):
    """Compile verified stage source directly, never a reused checkout's pyc."""
    path = root / "tools/stage_pilot.py"
    namespace = {"__name__": "stage_pilot", "__file__": str(path)}
    exec(compile(path.read_bytes(), str(path), "exec"), namespace)
    return namespace["stage"]


def validator_summary(returncode, stdout):
    """Require the full pinned Formant Insert validator suite, not a partial success."""
    summaries = re.findall(r'(?m)^[ \t]*Result:[ \t]+([0-9]+) tests passed, ([0-9]+) tests failed[ \t]*\r?$', stdout)
    return returncode == 0 and summaries == [('47', '0')] and 'ERROR:' not in stdout


def native_test_receipt(path, required):
    """Require every named CTest to have actually executed and passed."""
    try:
        suite = ET.parse(path).getroot()
    except (OSError, ET.ParseError) as exc:
        raise SystemExit("Missing or malformed native CTest receipt") from exc
    cases = suite.findall("testcase")
    if (suite.tag != "testsuite" or suite.get("tests") != str(len(required))
            or any(suite.get(k) != "0" for k in ("failures", "disabled", "skipped"))
            or len(cases) != len(required) or {c.get("name") for c in cases} != required
            or any(c.get("status") != "run" or any(c.find(k) is not None
                   for k in ("failure", "error", "skipped")) for c in cases)):
        raise SystemExit("Incomplete or unsuccessful native CTest receipt")


def sdk_case_receipt(path):
    """Require the reviewed direct SDK fixture's full 73-case output."""
    suite = ET.parse(path).getroot()
    cases = [c for c in suite.findall("testcase") if c.get("name") == "formant_sdk_ingress"]
    if len(cases) != 1:
        raise SystemExit("Missing direct SDK case receipt")
    output = cases[0].findtext("system-out") or ""
    expected = [prefix + str(i) for i in range(9) for prefix in (
        "PASS SDK adverse cold processing/flush refusal ",
        "PASS adverse prior-configuration diagnostic ",
        "PASS SDK disabled setup/retry lifecycle ")]
    expected.append("PASS SDK direct stopped all-four flush / exact FM01 / fresh restore / negative control (adverse diagnostic)")
    expected.extend("PASS actual SDK IParameterChanges / Effect::process rate " + rate
                    + " fractional offsets 31/1024/2047, zero-frame, malformed refusal"
                    for rate in ("1234.57", "12345.7", "48000", "384000", "1.23457e+06"))
    # Exact Foundry donor 90ed9cd12c8c: lifecycle activation matrix in source order.
    expected.extend(f"PASS SDK inactive bus lifecycle rate {rate} input {ia} output {oa} form {form} / six active refusals"
                    for rate in (44100, 48000, 96000, 192000)
                    for ia in (0, 1) for oa in (0, 1) for form in range(3)
                    if not (ia and oa and form != 0))
    # MSVC and libstdc++ may use different exponent zero padding.
    observed = [re.sub(r"e\+0+6(?= )", "e+06", line) for line in output.splitlines()
                if line.startswith("PASS ")]
    if observed != expected or "test output was removed" in output:
        raise SystemExit("Incomplete or unexpected direct SDK case receipt")


def dependency_receipt(isolated, module_sha, *, win):
    """Log static dependencies of the identity-bound extracted module."""
    extracted_sha = hashlib.sha256(isolated.read_bytes()).hexdigest()
    if extracted_sha != module_sha:
        raise SystemExit("Extracted module changed before dependency inspection")
    platform = "Windows" if win else "Linux"
    print(platform + " extracted module dependency witness SHA256:", extracted_sha, flush=True)
    if win:
        run("dumpbin.exe", "/DEPENDENTS", isolated)
    else:
        run("readelf", "--wide", "--file-header", "--dynamic", "--version-info", isolated)
    if hashlib.sha256(isolated.read_bytes()).hexdigest() != module_sha:
        raise SystemExit("Extracted module changed during dependency inspection")


def output_paths(root, sdk, build, handoff):
    """Reject output paths that would contaminate pinned inputs or each other."""
    root, sdk = root.resolve(), sdk.resolve()
    outputs = []
    for label, raw in (("build", build), ("handoff", handoff)):
        if raw is None:
            continue
        path = raw.resolve()
        if raw.is_symlink() or path.exists():
            raise SystemExit("Use a new " + label + " directory")
        if any(path.is_relative_to(p) for p in (root, sdk)):
            raise SystemExit("Output must be outside pinned checkouts: " + label)
        for parent in path.parents:
            if parent.exists():
                if not parent.is_dir():
                    raise SystemExit("Output parent is not a directory: " + label)
                break
        if any(path.is_relative_to(p) or p.is_relative_to(path) for p in outputs):
            raise SystemExit("Build and handoff directories must be disjoint")
        outputs.append(path)
    return outputs[0], outputs[1] if handoff is not None else None


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sdk", required=True, type=pathlib.Path)
    ap.add_argument("--build", required=True, type=pathlib.Path)
    ap.add_argument('--handoff', type=pathlib.Path, help='Fresh same-job QA custody directory; no upload')
    a = ap.parse_args()
    sdk = a.sdk.resolve()
    build, handoff = output_paths(ROOT, sdk, a.build, a.handoff)
    source = ROOT / "plugins/formant-insert"
    for p in ("CMakeLists.txt", "source/formant_morph.cpp", "source/insert.hpp", "SOURCE-PROVENANCE.md", "RIGHTS-AND-NOTICES.md"):
        if not (source / p).is_file():
            raise SystemExit("HOLD: missing Foundry intake file " + p)
    source_sha = run("git", "-C", ROOT, "rev-parse", "HEAD", capture=True)
    verify_desktop_inputs(ROOT, source_sha)
    pin(sdk, CAT["sdk"]["root"], recurse=True)
    verify_sdk_metadata(CAT["sdk"], (source / "SDK-LOCK.txt").read_bytes(),
                        subprocess.check_output(["git", "-C", str(sdk), "ls-tree", "-z", CAT["sdk"]["root"]]))
    for name, sha in CAT["sdk"]["gitlinks"].items():
        pin(sdk / name, sha)
    submodules = run("git", "-C", sdk, "submodule", "status", "--recursive", capture=True)
    if any(line.startswith(("-", "+", "U")) for line in submodules.splitlines()):
        raise SystemExit("Recursive SDK mismatch")
    print("Desktop checkout:", source_sha)
    win = sys.platform == "win32"
    cmake, ctest = (build_tool(name) for name in ("cmake", "ctest"))
    generator = ["-G", "Visual Studio 17 2022", "-A", "x64"] if win else [
        "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release",
        "-DCMAKE_MAKE_PROGRAM:FILEPATH=" + build_tool("ninja")]
    run(cmake, "-S", source, "-B", build, *generator,
        # Keep the CMake generator/verification interpreter identical to this driver.
        "-DPython3_EXECUTABLE:FILEPATH=" + sys.executable,
        "-DMHAC_BUILD_VST3=ON", "-DMHAC_VST3_SDK=" + str(sdk),
        "-Dpublic_sdk_SOURCE_DIR:PATH=" + str(sdk / "public.sdk"),
        "-DDONOR=" + str(source / "source/formant_morph.cpp"),
        "-DINSERT=" + str(source / "source"),
        "-DSMTG_CREATE_BUNDLE_FOR_WINDOWS=ON")
    run(cmake, "--build", build, "--config", "Release", "--parallel", "2", "--target",
        "MHACFormantInsert", "validator", "formant_automation_test", "formant_curve_test",
        "formant_rate_ingress_test", "formant_sdk_ingress_test")
    tests = json.loads(run(ctest, "--test-dir", build, "-C", "Release", "--show-only=json-v1", capture=True))
    required = {"formant_automation", "formant_curve", "formant_rate_ingress", "formant_sdk_ingress"}
    if not required <= {t["name"] for t in tests["tests"]}:
        raise SystemExit("Missing native test targets")
    receipt = build / "formant-native-ctest.xml"
    if receipt.exists():
        raise SystemExit("Unexpected existing native CTest receipt")
    run(ctest, "--test-dir", build, "-C", "Release", "--output-on-failure", "--no-tests=error",
        "--output-junit", receipt, "--test-output-size-passed", "16384", "--verbose")
    native_test_receipt(receipt, required)
    sdk_case_receipt(receipt)
    print("Native CTest receipt: 4/4 executed and passed; 73/73 direct SDK case markers", flush=True)
    arch = "x86_64-win" if win else "x86_64-linux"
    module = "MHACFormantInsert.vst3" if win else "MHACFormantInsert.so"
    bundles = [p for p in build.rglob("MHACFormantInsert.vst3") if p.is_dir() and (p/"Contents"/arch/module).is_file()]
    validators = [p for p in build.rglob("validator.exe" if win else "validator") if p.is_file() and (not win or "Release" in p.parts)]
    if len(bundles) != 1 or len(validators) != 1:
        raise SystemExit("Expected exactly one platform bundle and official validator")
    def validate(bundle):
        result = subprocess.run([str(validators[0]), str(bundle)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        print(result.stdout, flush=True)
        if not validator_summary(result.returncode, result.stdout):
            raise SystemExit("Official validator failed")
    validate(bundles[0])
    module_sha = hashlib.sha256((bundles[0] / "Contents" / arch / module).read_bytes()).hexdigest()
    for p in sorted(bundles[0].rglob("*")):
        if p.is_file():
            print("bundle sha256", hashlib.sha256(p.read_bytes()).hexdigest(), p.relative_to(bundles[0]))
    verify_desktop_inputs(ROOT, source_sha)
    if handoff is not None:
        isolated = load_stage(ROOT)(bundles[0], handoff, source_sha, module_sha,
                         (source / "SDK-LOCK.txt").read_bytes(), (sdk / "LICENSE.txt").read_bytes(),
                         (source / "RIGHTS-AND-NOTICES.md").read_bytes())
        validate(isolated.parents[2])
        dependency_receipt(isolated, module_sha, win=win)
        print("Isolated QA module:", isolated, flush=True)
    print("Built-bundle validation only; extracted package and independent host admission remain HOLD.")

if __name__ == "__main__":
    main()
