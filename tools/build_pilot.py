"""Build the single reviewed-source pilot; no publishing or acceptance claims."""
import argparse
import hashlib
import json
import pathlib
import re
import subprocess
import sys
from stage_pilot import stage

ROOT = pathlib.Path(__file__).resolve().parents[1]
CAT = json.loads((ROOT / "catalogue.json").read_text(encoding="utf-8"))

def run(*args, capture=False):
    print("+", *map(str, args), flush=True)
    return subprocess.check_output(list(map(str,args)), text=True).strip() if capture else subprocess.run(list(map(str,args)), check=True)

def pin(path, sha):
    if run("git", "-C", path, "rev-parse", "HEAD", capture=True) != sha:
        raise SystemExit("SDK pin mismatch: " + str(path))
    if run("git", "-C", path, "status", "--porcelain", "--untracked-files=no", capture=True):
        raise SystemExit("SDK tracked changes: " + str(path))

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sdk", required=True, type=pathlib.Path)
    ap.add_argument("--build", required=True, type=pathlib.Path)
    ap.add_argument('--handoff', type=pathlib.Path, help='Fresh same-job QA custody directory; no upload')
    a = ap.parse_args()
    sdk, build = a.sdk.resolve(), a.build.resolve()
    source = ROOT / "plugins/formant-insert"
    for p in ("CMakeLists.txt", "source/formant_morph.cpp", "source/insert.hpp", "SOURCE-PROVENANCE.md", "RIGHTS-AND-NOTICES.md"):
        if not (source / p).is_file():
            raise SystemExit("HOLD: missing Foundry intake file " + p)
    if build.exists():
        raise SystemExit("Use a new build directory")
    pin(sdk, CAT["sdk"]["root"])
    for name, sha in CAT["sdk"]["gitlinks"].items():
        pin(sdk / name, sha)
    submodules = run("git", "-C", sdk, "submodule", "status", "--recursive", capture=True)
    if any(line.startswith(("-", "+", "U")) for line in submodules.splitlines()):
        raise SystemExit("Recursive SDK mismatch")
    source_sha = run("git", "-C", ROOT, "rev-parse", "HEAD", capture=True)
    print("Desktop checkout:", source_sha)
    win = sys.platform == "win32"
    generator = ["-G", "Visual Studio 17 2022", "-A", "x64"] if win else ["-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release"]
    run("cmake", "-S", source, "-B", build, *generator,
        "-DMHAC_BUILD_VST3=ON", "-DMHAC_VST3_SDK=" + str(sdk),
        "-Dpublic_sdk_SOURCE_DIR:PATH=" + str(sdk / "public.sdk"),
        "-DDONOR=" + str(source / "source/formant_morph.cpp"),
        "-DINSERT=" + str(source / "source"),
        "-DSMTG_CREATE_BUNDLE_FOR_WINDOWS=ON")
    run("cmake", "--build", build, "--config", "Release", "--parallel", "2", "--target",
        "MHACFormantInsert", "validator", "formant_automation_test", "formant_curve_test",
        "formant_rate_ingress_test", "formant_sdk_ingress_test")
    tests = json.loads(run("ctest", "--test-dir", build, "-C", "Release", "--show-only=json-v1", capture=True))
    required = {"formant_automation", "formant_curve", "formant_rate_ingress", "formant_sdk_ingress"}
    if not required <= {t["name"] for t in tests["tests"]}:
        raise SystemExit("Missing native test targets")
    run("ctest", "--test-dir", build, "-C", "Release", "--output-on-failure", "--no-tests=error")
    arch = "x86_64-win" if win else "x86_64-linux"
    module = "MHACFormantInsert.vst3" if win else "MHACFormantInsert.so"
    bundles = [p for p in build.rglob("MHACFormantInsert.vst3") if p.is_dir() and (p/"Contents"/arch/module).is_file()]
    validators = [p for p in build.rglob("validator.exe" if win else "validator") if p.is_file() and (not win or "Release" in p.parts)]
    if len(bundles) != 1 or len(validators) != 1:
        raise SystemExit("Expected exactly one platform bundle and official validator")
    def validate(bundle):
        result = subprocess.run([str(validators[0]), str(bundle)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        print(result.stdout, flush=True)
        if result.returncode or not re.search(r"Result:\s+[1-9][0-9]* tests passed, 0 tests failed", result.stdout) or "ERROR:" in result.stdout:
            raise SystemExit("Official validator failed")
    validate(bundles[0])
    module_sha = hashlib.sha256((bundles[0] / "Contents" / arch / module).read_bytes()).hexdigest()
    for p in sorted(bundles[0].rglob("*")):
        if p.is_file():
            print("bundle sha256", hashlib.sha256(p.read_bytes()).hexdigest(), p.relative_to(bundles[0]))
    if a.handoff is not None:
        isolated = stage(bundles[0], a.handoff.resolve(), source_sha, module_sha,
                         (source / "SDK-LOCK.txt").read_bytes(), (sdk / "LICENSE.txt").read_bytes(),
                         (source / "RIGHTS-AND-NOTICES.md").read_bytes())
        validate(isolated.parents[2])
        print("Isolated QA module:", isolated, flush=True)
    print("Built-bundle validation only; extracted package and independent host admission remain HOLD.")

if __name__ == "__main__":
    main()
