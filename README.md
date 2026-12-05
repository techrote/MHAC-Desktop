# MHAC Desktop

Curated Windows and Linux VST3 software derived from [MHAC](https://github.com/techrote/MachineHumanAudioCybersemiotics), which remains an experimental reference library. This repository is not a mirror.

## Scope
The first and only intake is Formant Insert. Harmonic Aperture is held for a later owner decision. Mergedown owns shared build, catalogue, CI and package integration; Foundry owns plugin source preparation and corrective engineering; Host owns independent runtime qualification. Use one tracking issue and one draft pilot PR. Original MHAC is read-only for this pilot.

## Qualification and release policy
- Exact source and dependency pins, including Steinberg VST3 SDK 3.8.0; preserve class and parameter IDs, state and preset compatibility.
- Verify source rights and notices before transferring files. No implied new license, proprietary assets, prebuilt binaries or uncleared redistribution. Public repository visibility does not imply permission to publish binaries.
- Require real Windows x64 and Linux x86_64 builds, SDK/host execution, state and automation, active and stopped save/restore with actual serialized component bytes, audio and adverse controls, clean extracted-package execution, manifest/checksums and retrievable evidence.
- Record exact source, toolchain, build/run and package identities; distinguish author evidence, independent scoped acceptance and physical owner acceptance. Preserve negative evidence. No self-approval or gate waiver.
- Draft/HOLD until both platforms and independent review pass. No automatic merge, tag, release, deployment or physical actions. Owner evaluation only after qualification, with delivery/access boundary checked; no public binary publication. Owner decides next catalogue intake.

This initial commit contains policy only, not a plugin, license grant or qualified build.
