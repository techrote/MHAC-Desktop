# Independent Desktop Formant host QA — Refs #1

Windows x64 and Linux x86_64: same-job **Element instrumented application** only, not stock application, not physical acceptance. The producer/CI owner retains workflow wiring. No plugin changes, no binaries or third-party source transferred, no uploads. Reuse the original owner-authored research adapter from a separate checkout at `8d63ebf0661537bea8018a035a618dea747f886c`; do not write to that repository. Use its existing host/dependency locks, toolchain, provisioning steps and bounded process helpers. The local observation extension is a diagnostic only; no stopped-save repair, no claim about a stock host. It is hashed as part of the adapter fingerprint. Checkout must use LF/source-exact bytes (core.autocrlf=false). No reusable cache save/public artifact upload for this diagnostic.

Suggested integration, after existing pinned host provisioning in each job, using fresh absolute directories and the existing Mergedown build+handoff command:

```sh
python tools/desktop_host_qa.py --self-test
python tools/desktop_host_qa.py --research "$RESEARCH_CHECKOUT" --prepare-host
python "$RESEARCH_CHECKOUT/tools/experimental/vst-host-qualification/orchestration/build_host.py" --host element --root "$RUNNER_TEMP/desktop-element" --output "$RUNNER_TEMP/desktop-host-build.json" --jobs 3
python tools/desktop_host_qa.py --research "$RESEARCH_CHECKOUT" --handoff "$RUNNER_TEMP/formant-qa" --host-receipt "$RUNNER_TEMP/desktop-host-build.json" --output "$RUNNER_TEMP/desktop-host-results"
```

On Linux run the last command inside the existing pinned Xvfb + linux_graphical_session.py wrapper (software GL). Windows requires existing Boost and MSVC x64 provisioning. Prepare/build the host before consuming the one native producer handoff, to avoid rebuilding the producer on setup failure. Do not trigger until shared workflow owner has checked this entrypoint and platform wiring. No broad matrix expansion. Public log only compact result; raw local evidence and evaluation packages require authorized private custody. Independent reviewer must assess the actual execution and source before admission.

The native adapter records component export immediately after saving and before any **fixture** parameter replay on restore, and supports a separate fresh-graph native preset import without applying fixture parameters. The harness checks actual native project IComponent bytes before admitting restoration, compares fresh process audio, validates exact module and all package members, and requires four historical adverse controls on the active baseline. Stopped and active are separate. Failure to decode the native project, capture the component, or verify fresh restore is fail-closed. The internal host graph reconstruction sequence is not independently traced: this does not prove absence of all internal controller overlays. The distinct Dot-owned #842 corrective successor remains untouched. Keep any strict internal pre-overlay acceptance and private retrievable package gates open until separately demonstrated.

Source preparation only; no native execution or CI start is claimed at this commit. Historical #888 receipts remain historical, and the original Desktop producer-only run 47540156913 does not qualify this new diagnostic.
