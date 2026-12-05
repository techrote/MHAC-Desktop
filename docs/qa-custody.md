# Same-job QA custody (Refs #1)

Producer baseline d8755116d3dcc1e961c95ee98e3d46b4dbef12c8 / run 47540156913: both Windows and Linux CTest 4/4 and official validator 47/47 passed. No artifacts retained. These results are for the original producer only.

Shared integration adds an opt-in `--handoff` to tools/build_pilot.py. When the independent Host harness is ready, run the existing exact SDK/build command with `--handoff "$RUNNER_TEMP/formant-qa"` in the same native job. The fresh directory contains a local QA HOLD ZIP, qa-receipt.json and scan/MHACFormantInsert.vst3. The scan root contains only the extracted pilot; pass this directory and exact receipt module identity to Host, never scan predecessors sharing the FUIDs. The producer validates the extracted bundle again; this is not a substitute for Host's application acceptance. No uploads, releases, external transfers or access changes. New run/module hashes must replace the old logged identities for this campaign.

Host owns the independent test harness and actual active/stopped-save component byte checks, native render, preset/state, adverse controls and platform adjudication. Mergedown owns workflow wiring; coordinate one targeted run per platform once the harness is ready. The public repository remains unsuitable for private binary delivery. Owner-approved non-public retrieval is still required before any owner distribution. No new catalogue intake.

Local fixture test command: `cd tools && python -m unittest -v test_stage_pilot.py` (Linux Python 3.13.5, five tests passed; synthetic module bytes only, not platform execution). CI intentionally not retriggered on this preparation-only commit: no duplicate green producer run while the independent host harness is absent. Future integrated campaign remains required.
