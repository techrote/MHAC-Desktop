# Formant Insert — selected producer intake (Refs #1)

Draft/HOLD. Creative spectral effect, not a human-evidence claim. Research source 594fc95e2bab9f84fb583c2408a3ef4223994083, producer execution 566e1f603acd1a038c50f5791a20264a6c53ce0b, recipe blob ac6e6c79b283d9fdaca8c11e72358004070e8e13. Historical Windows run 47487653590, package 15919386198, evidence 15918957326 (expiry 2026-12-12 06:13 UTC). Historical only; no Desktop acceptance inferred.

Reconstructed the pinned six-input live/curve transformations, rate correction, host ingress quantization and SDK test linkage from the original recipe. Verified intermediate and final Git blob identities, including wrapper 460f9806715ca9f09ccc432fd2af499072f34b8a, generated core c61a8602730d108057bce0029527ead32ee1e03e and SDK test 311256dcfec2e772938130c5b8d47924ca9fc1b6. Source-manifest.json enumerates all read inputs and staged source hashes; configure verifies staged inputs and generated core. CMake delta: standalone donor paths and verification hook only, plus exact historical test targets. LF checkout enforced. Historical tests passed original 1 MiB Windows stack; no speculative stack change. All DSP and ABI preserved.

SDK root 9fad9770f2ae8542ab1a548a68c1ad1ac690abe0 and seven direct gitlinks are retained in SDK-LOCK.txt; CMake also checks recursive status. No SDK source vendored. Fresh Desktop Windows/Linux CI and independent host qualification outstanding. Isolate from #880/#881 bundles with identical class IDs. Stereo float32, default bypass on, params 3100–3105; FM01 36-byte parameter state, not DSP history. Extreme rates are numerical tests, not real-time guarantees. Historical stopped-save failures remain open; do not infer acceptance from active save.

AI-assisted engineering; original research refs remain immutable.

## Prospective Desktop derivative — rejected setup recovery (Refs #1)

Base `92ecd4cebb96c5198afc6896a2a5b3c0267beb54`. The historical intake above remains frozen. This donor changes only `Processor::prepare` to preserve the previous valid core preparation flag on refusal, and adds core and direct SDK lifecycle regressions to the existing CTest targets. See the manifest's `desktop_derivative.previous_file_blobs` for exact lineage. Wrapper, generated core, FM01, class/parameter IDs and SDK lock unchanged. Prior-config continuation is an adverse diagnostic; ordinary retry requires successful setup while disabled. Prior local core witness: 70/70 corrected, 0/70 original recovery across two compilers; the new committed regression and SDK lifecycle test require fresh execution. No stopped-save correction, native candidate PASS or distribution authorization inferred.

### Cold SDK refusal follow-up (Refs #1)

On top of `ce76b93790b1c5f1a8e0f67b1d701b0305ad6ed4`, extend the existing nine-scenario direct SDK test with adverse `setProcessing(true)`, zero-frame parameter flush and positive-frame processing calls before any successful setup; require refusal and unchanged serialized state/output, followed by the existing valid retry. No production code changes, no new CTest target. These are defensive observations, not normal host lifecycle conformance. Native SDK execution remains pending; prior core evidence is unchanged. The manifest retains both historical and intermediate test blob identities.

### Cold output oracle correction (Refs #1)

On top of `ba0e30f06cbc7a6c5acd952f224359f1fe59b8bd`, consume [Independent Host's false-accept finding](https://github.com/techrote/MHAC-Desktop/issues/1#issuecomment-7476175488). Seed both output channels with distinct nonzero values before the cold refusal comparisons, then clear the candidate output before the valid twin sequence. A local C++17 predicate-only mutation witness (GCC 14.2 and Clang 17) detects whole-buffer, single-channel, active-frame and unused-tail clearing and confirms twin initial equality after reset. This demonstrates the oracle, not actual SDK behavior. No production change; SDK execution remains pending in the combined campaign.

### Direct SDK stopped-flush boundary regression (Refs #1)

On top of `2d7f4d004457b62ea9f046c6445773950fff2927`, add one direct SDK case at the actual historical 48 kHz fixture: separate controller-only updates, stale no-flush control, malformed all-four queue refusal, exact host-rounded all-four offset-zero flush, immediate raw FM01 save, independently initialized fresh component restore, and bit-identical resumed audio versus the treated instance. Retain historical stale/target raw state SHA256 e7267e7f52707a978ace01b4a13b79ef884e5a9c187ee6162ab51d1044ee63b0 / 1c928e88c306d00dc53a5dbfef161db46f59343ec7ac533313c866061ae2d503. The prior source-authenticated native core witness [7468667771](https://github.com/techrote/MHAC-Desktop/issues/1#issuecomment-7468667771) is distinct; this new direct SDK fixture has not been built or executed. Stopped process is an adverse diagnostic, not a supported ordinary-host save procedure. No production or SDK-pin change, no new target or standalone CI. Dot retains stopped-save host correction; Mergedown may incorporate this finite test-only donor after review.

### Stopped-flush audio oracle follow-up (Refs #1)

On top of `b38aac385a703192c945c5e87d8a144bfb6bf40e`, address [Independent Host's scoped review](https://github.com/techrote/MHAC-Desktop/issues/1#issuecomment-7483615250). Before the unchanged bitwise parity and dry-control comparisons, require finite samples and nonzero signal independently in each channel of both treated and fresh output. A standalone C++17 comparator mutation witness under GCC 14.2 and Clang 17 passed 13/13 observations each, including unilateral silence, a single terminal NaN or signed infinity, mismatch, unchanged dry and stale-control failures. This is predicate evidence only; actual SDK execution remains pending. No production or SDK pin change, no added case marker or separate campaign.

### Build-time intake verification (Refs #1)

On top of `9f60cbe5717e5cfcf0a1a940eabcbc87858b5328`, verify both generated headers against the existing pins and refuse source-root generated-header shadows. All existing precise producer/test targets depend on the always-run verification target, including incremental builds. No SDK, DSP, wrapper or class/parameter/state identity change. Local synthetic CMake fixture demonstrates prior false acceptance and corrected refusal; not a native VST3 build. Out-of-source builds required. No separate CI or promotion. Mergedown may adopt after independent scoped review.
