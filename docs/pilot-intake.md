# Formant Insert pilot — Refs #1

**Draft/HOLD.** The standalone source intake exists on Draft PR #2; this is not an accepted or released plugin. Main remains policy-only. Harmonic Aperture is deferred.

The selected historical Windows producer [47487653590](https://github.com/techrote/MachineHumanAudioCybersemiotics/actions/runs/47487653590) completed successfully, with execution `566e1f603acd1a038c50f5791a20264a6c53ce0b` and source checkout `594fc95e2bab9f84fb583c2408a3ef4223994083`. The producer workflow generates corrected automation, live recall, rate and host-ingress derivatives; simply copying the 004 wrapper will not reproduce that artifact. Historical selected wrapper blob `460f9806715ca9f09ccc432fd2af499072f34b8a`; generated core `c61a8602730d108057bce0029527ead32ee1e03e`. See [Foundry source receipt](https://github.com/techrote/MHAC-Desktop/issues/1#issuecomment-7441044784), the plugin source manifest, provenance and rights records. A later corrective source must have its own exact provenance and tests. Preserve CIDs, IDs 3100–3105 and the 36-byte FM01 state.

## Frozen evidence and remaining gates

The [integrated native campaign](https://github.com/techrote/MHAC-Desktop/actions/runs/47574768468) at `c598dd04f64c40582f71ec4fefe9df64f4cac7e0` produced Windows and Linux build/CTest (4/4), built/extracted validator (47/47), active-save and instrumented Element corrected preset scoped PASS, but stopped-save FAIL on both targets. The [Independent Host receipt](https://github.com/techrote/MHAC-Desktop/issues/1#issuecomment-7446719183) is not stock-host acceptance. The subsequent custody changes at `3790023326e614541e2460e0104ef41fcd320b5d` have [17/17 committed producer fixture tests PASS](https://github.com/techrote/MHAC-Desktop/issues/1#issuecomment-7450533942) on Linux, and [separate Host inventory review](https://github.com/techrote/MHAC-Desktop/issues/1#issuecomment-7450776479); no native platform credit for that successor. See the issue for live heads rather than treating these frozen identities as current.

- Dot: executable paired stopped-save causal successor; no competing correction.
- Foundry: plugin source, provenance, rights/notice closure and any coordinated plugin repair.
- Mergedown: shared build/CI/catalogue and one changed dual-platform native campaign; private retrievable package custody.
- Independent Host: exact extracted-bundle native behavior and independent scoped adjudication. An eligible separate reviewer is still required.
- Owner: evaluation and next catalogue decision only after all gates pass. No merge, tag, release, public binary upload or physical acceptance.

## Reproducible local build procedure — preparation only

This documents a possible owner-local build from the eventual explicitly accepted exact candidate. It is **not** an instruction to install, audition or distribute the current HOLD pilot, and does not replace the private retrieval or native acceptance gates. No SDK source or binary is redistributed by these commands. Use the pinned upstream license and the pilot rights record; do not copy older plug-in packages.

Prerequisites: Git, Python (CI pins Windows 3.12.10 / Linux 3.12.16), CMake 3.31.6; Windows x64 Visual Studio 2022 C++ desktop workload, MSVC and Windows SDK (use a VS developer terminal); Linux x86-64 compiler, GNU binutils (readelf), Ninja 1.11.1.3 and native SDK build prerequisites. The exact CI dependency setup is in [formant-pilot.yml](../.github/workflows/formant-pilot.yml). The following commands work as single-line commands in PowerShell or Bash, from a new empty parent directory, with no existing output paths. Replace OWNER_ACCEPTED_SHA with the full SHA communicated by the owner after acceptance; do not use a moving branch head.

Before running any clone or recursive submodule update, set the same process-scoped Git configuration used by CI. Use a dedicated disposable terminal with no pre-existing `GIT_CONFIG_COUNT` overrides; do not change global Git configuration. Keep these variables set for the entire procedure, including all subprocesses. Clone-local configuration alone does not propagate to newly cloned nested SDK submodules. See the [Foundry reproduction](https://github.com/techrote/MHAC-Desktop/issues/1#issuecomment-7451205701).

PowerShell:

```powershell
$env:GIT_CONFIG_COUNT = '3'
$env:GIT_CONFIG_KEY_0 = 'core.longpaths'
$env:GIT_CONFIG_VALUE_0 = 'true'
$env:GIT_CONFIG_KEY_1 = 'core.autocrlf'
$env:GIT_CONFIG_VALUE_1 = 'false'
$env:GIT_CONFIG_KEY_2 = 'core.eol'
$env:GIT_CONFIG_VALUE_2 = 'lf'
```

Bash:

```bash
export GIT_CONFIG_COUNT=3
export GIT_CONFIG_KEY_0=core.longpaths GIT_CONFIG_VALUE_0=true
export GIT_CONFIG_KEY_1=core.autocrlf GIT_CONFIG_VALUE_1=false
export GIT_CONFIG_KEY_2=core.eol GIT_CONFIG_VALUE_2=lf
```

Then run the common sequence below. Close the dedicated terminal when finished to discard the process-only overrides.

```text
git clone --config core.autocrlf=false --config core.eol=lf --no-checkout https://github.com/techrote/MHAC-Desktop.git mhac-desktop
git -C mhac-desktop checkout --detach OWNER_ACCEPTED_SHA
git -C mhac-desktop rev-parse HEAD
git clone --config core.autocrlf=false --config core.eol=lf --depth 1 --branch v3.8.0_build_66 https://github.com/steinbergmedia/vst3sdk.git sdk380
git -C sdk380 submodule update --init --recursive --depth 1
git -C sdk380 rev-parse HEAD
cd mhac-desktop
python -X pycache_prefix=../mhac-pycache -m unittest discover -s tools -p test_stage_pilot.py -v
python -X pycache_prefix=../mhac-pycache -B plugins/formant-insert/prepare_test.py
python -X pycache_prefix=../mhac-pycache tools/build_pilot.py --sdk ../sdk380 --build ../formant-build --handoff ../formant-qa
```

Stop after any nonzero exit or identity mismatch. Both producer preflights must pass before starting the build: the standalone generator regression exercises generated-header destination isolation, including refusal of unsafe links and preservation of existing inputs. These local producer checks do not execute the independent host decoder, native host tests or application acceptance campaign. The first rev-parse must equal the approved Desktop SHA and the second must equal `9fad9770f2ae8542ab1a548a68c1ad1ac690abe0`. The driver checks the complete pinned SDK gitlink set in catalogue.json, rejects unexpected untracked or ignored files and assume-unchanged/skip-worktree index flags in the SDK root and every pinned nested submodule, authenticates ordinary tracked SDK files against their raw committed blobs under the documented LF policy, and checks raw Desktop inputs, compiles the four native test targets and the plug-in, then runs the built and locally extracted SDK validator. Do not bypass an error or reuse a dirty checkout, a prior cache, build directory or handoff. If SDK checkout filters, explicit upstream attributes or a nonordinary tracked entry prevent raw equality, retain the mismatch and obtain a source-policy adjudication rather than normalizing it silently. The guard is a pre-build snapshot, not protection against concurrent changes. No prior plugin should be present in the isolated scan root.

Expected outputs on success: sibling `formant-qa/Formant-Insert-QA-HOLD.zip`, `formant-qa/qa-receipt.json`, and `formant-qa/scan/MHACFormantInsert.vst3`. The archive remains QA HOLD; the receipt supplies source, platform, module and file hashes plus omitted optional Windows decorations. Keep these outputs local; do not upload them to this public repository. Preserve the build and validator logs. [Same-job QA custody](qa-custody.md) describes the additional independent host checks. Owner-local builds produce their own module identities; historical binary hashes cannot authenticate a newly compiled module.

### Windows runtime prerequisite — pending final module inspection

The [historical selected producer inspection](https://github.com/techrote/MHAC-Desktop/issues/1#issuecomment-7452007622) found AMD64 imports of MSVCP140.dll, VCRUNTIME140.dll, VCRUNTIME140_1.dll and UCRT API sets. That is not an import receipt for the new Desktop binary. The Windows build driver now runs the Visual Studio developer-terminal `dumpbin.exe /DEPENDENTS` tool on the exact extracted module after SDK validation, checking the module SHA-256 against the built identity before and after inspection. Preserve that report and its hash; review actual imports from the final accepted build, including any additional runtime dependencies. Static import inspection is not native host or clean-machine execution.

For a Windows x64 candidate with those MSVC v14 dependencies, the owner machine needs a supported x64 Visual C++ v14 runtime at least as recent as the build toolset. Use Microsoft's [official runtime guidance](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist/) if necessary after acceptance. Do not copy runtime DLLs into the bundle, vendor an installer, or install anything automatically. The later exact Desktop campaign [47732164140, Windows job 146343794600](https://github.com/techrote/MHAC-Desktop/actions/runs/47732164140/job/146343794600) at `92ecd4cebb96c5198afc6896a2a5b3c0267beb54` actually inspected the extracted module with dumpbin; the observed MSVC v14 and UCRT dependencies and module SHA256 `8dcf366b80ff54408937d534eb70965503eb73f8a0595ce1006e5e070d96cb2f` are recorded in Draft PR #2. That candidate failed stopped-save on both platforms; the dependency witness does not establish final-successor imports or clean owner-machine operation.

### Linux runtime prerequisite — pending final module inspection

For a Linux x86-64 build, GNU binutils `readelf` must be available on PATH. The producer's mandatory handoff inspection now executes `readelf --wide --file-header --dynamic --version-info` on the exact extracted module, after the extracted SDK validator. It verifies the module SHA-256 before and after inspection. Retain the complete producer log, including ELF class/machine, NEEDED libraries, any RPATH/RUNPATH and symbol-version requirements; compare the exact final module's requirements to the intended evaluation machine. Absence of a reported RPATH/RUNPATH is not proof that every dependency resolves. Neither a successful readelf invocation nor a successful Ubuntu 24.04 runner build establishes compatibility with other distributions, minimum glibc/libstdc++ versions, or a clean owner-machine host launch.

The intended Linux evaluator uses the isolated `formant-qa/scan/MHACFormantInsert.vst3/Contents/x86_64-linux/MHACFormantInsert.so` module. Do not copy older binaries, bundle arbitrary system libraries, change RPATH, or bypass a dependency failure. Keep the package on HOLD until the final exact module has the required native host and independent acceptance receipts and the authorized private custody route is confirmed.

The local command sequence is documented from the committed driver and pinned CI workflow, not a new native Windows/Linux execution or evidence of private package retrieval.

## Owner evaluation procedure — only after exact-candidate acceptance and private custody

Use a disposable host project and a separately configured scan root containing only the accepted Formant Insert bundle. Do not scan the research predecessors (#880/#881) alongside it: their class IDs collide. Record the accepted Desktop commit, package and extracted-module SHA-256, host/version, OS, sample rate and buffer size before evaluating. Do not install over an existing bundle or use a valuable project as the first test.

Start with monitoring muted or very low, no autoplay, and an original or otherwise authorized stereo test signal attenuated upstream (for example, -18 dBFS sample peak). Establish dry bypass first, then enable the insert and vary morph, wet mix and wet gain separately; level-match comparisons externally and check both channels. The current insert intentionally clamps active output samples to +/-1 FS; true settled bypass passes input unchanged. This is not a transparent limiter, loudness normalization or an acoustic safety guarantee. Reduce input gain before raising wet gain, rather than relying on the clamp.

The [Foundry headroom witness, 9 Dec 2026](https://github.com/techrote/MHAC-Desktop/issues/1#issuecomment-7557627431) reports a worst sampled fixed-configuration gain of 1.504911, deliberate rail contact in 62 of 99 full-scale configurations, and no rail contact in the corresponding 99 attenuated cases or 11 dynamic tests per compiler. Its suggested -4 dBFS upstream sample peak applies only to the tested rate/configuration population; it is not a continuous-rate, intersample-peak, arbitrary automation, DAW, VST3 or physical listening guarantee. The underlying generated core and insert are identified by blobs `c61a8602730d108057bce0029527ead32ee1e03e` and `5e792a920036990072f269b9481c4930a790448b`. This is reported author core-only evidence, not independent native acceptance; re-adjudicate the guidance if the DSP changes.

After accepted native stopped-save proof exists, a disposable project can be used for optional owner usability evaluation: save active and stopped states separately, close the project, reopen in a fresh host instance, compare controls and audio, then check preset export/import. A matching UI alone is not proof of matching serialized component bytes. Keep observations separate from the mandatory independent host receipts; report unexpected clipping, state loss, failure to scan or abnormal output and stop the evaluation. Do not treat owner audition as permission to release or redistribute.
