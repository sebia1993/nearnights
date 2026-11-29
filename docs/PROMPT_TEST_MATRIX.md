# NN-A-002 final verification matrix — v0.2.0

Do not release until all mandatory gates pass on the exact intended candidate SHA. Evidence below is historical, not approval to release. Final GREEN results must be updated with the actual candidate and CI links.

## Prior RED / integration evidence

- Test-only source: `4a86b53562e1e65aa64de12f496d5cbedf103dc8`; [CI 46224500137](https://github.com/sebia1993/nearnights/actions/runs/46224500137) completed failure. All three unit jobs: 32/33 pass, only missing --smoke-prompt test failed. Both actual Blender CLI jobs failed for the same intended missing flag.
- [Windows Blender 5.0.1](https://github.com/sebia1993/nearnights/actions/runs/46224500137/job/141226384808): external queue 4/4 in 474.846 s.
- [Linux Blender 5.0.1](https://github.com/sebia1993/nearnights/actions/runs/46224500137/job/141226384790): external queue 4/4 in 1043.598 s.
- On both systems: real CPU 6000x4000 Technology PNG, Abstract JPEG, Product PNG (1 sample fixture), nonblank images, .blend reopen, bounded thumbnails, actual manual/prompt cancel and selected retry, original settings/seed and success SHA-256 preserved. Low sample is a functional test, not visual acceptance.
- Earlier GUI package GREEN: `77fcafe55a5bfad4dc718e461c2d7d76186129f5`, [CI 46215770381](https://github.com/sebia1993/nearnights/actions/runs/46215770381); not current final proof.

## Mandatory gates for final source and packaged candidate

| Gate | Test/command | Status for final candidate `850986a` |
|---|---|---|
| Compile / cross-platform units | python -m compileall -q studio tests; python -m unittest discover -s tests -v; Windows/macOS/Linux | passed — CI 46242663846 |
| Bilingual, strict schema, unsafe prompts, deterministic variants, retry and legacy unit regression | existing tests/test_prompt*.py and tests/test_studio.py | passed — CI 46242663846 |
| Actual Tk GUI | python -m studio --smoke-gui (Windows/Linux) | passed — CI 46242663846 |
| Actual common scene, templates and original V3 blob | existing Blender component/generator and blob guards | passed — CI 46242663846 |
| Actual external queue, 3 templates, 6000x4000, PNG/JPEG, blend reopen, thumbnail, both modes cancellation/retry | python blender_tests/queue_smoke.py <blender> (Windows/Linux) | passed — CI 46242663846 |
| Actual source CLI | python blender_tests/prompt_cli_smoke.py <blender> (Windows/Linux); internally --smoke-prompt with fixed fixture paths | passed — CI 46242663846 |
| Windows x64 single EXE | version, freeze resources, startup/GUI, manual and actual prompt CLI smoke using EXE with separately installed Blender | passed — CI 46242663846 |
| Release asset verification | exact candidate SHA, filename, size, SHA-256, direct download and byte/hash comparison | passed — publication CI 46247700373 |
| Notification | both approved recipients separately, deduplicate after actual download verification | passed — 2/2 SENT; one matching sent message each |

Physical GPU, user device and subjective image quality: separate user validation pending. No external AI service or arbitrary prompt code execution. v0.2.0 is published; both notifications confirmed in sent folder.

## Task 6 GREEN
- Exact SHA `1efda266de8d65e7114b3386928d76d4bda76b0b` [CI 46225986625](https://github.com/sebia1993/nearnights/actions/runs/46225986625) 5/5; 33/33 full unit tests each OS, GUI Windows/Linux passed, Windows/Linux actual queue 4/4 and CLI 3/3 each. Source-level proof only; packaging and release gates remain pending. Task 7 RED version tests and candidate asset assertion script added; not executed yet.

## Task 7 RED and candidate
- Task 7 actual RED confirmed on aee67df24c25175a364401440e92d5cc7b228c58, CI 46229191110: Windows/macOS/Linux each 33/35, only version and --version expected failures; both actual Blender jobs succeeded. New version and Windows candidate build added, exact candidate source/full packaged runtime pending. [CI](https://github.com/sebia1993/nearnights/actions/runs/46229191110).
- New candidate: complete prior five source jobs then branch-gated Windows x64 single EXE build with exact version resource, raw external Blender modules, GUI/manual/prompt CPU smoke, actual .blend reopen, asset PE/SHA/size validation. Final candidate CI pending, no artifact or release claimed. Publication and download checks remain separate.

## Frozen candidate failure and diagnosis
- Exact SHA `677c9ee8b20fa47bab820c20ed6133992c0c9192`, [CI 46233333272](https://github.com/sebia1993/nearnights/actions/runs/46233333272): all five source jobs GREEN, three OS each 35/35, both actual Blender queues 4/4 and CLI 3/3. Frozen build/version metadata and GUI startup passed; [packaged job](https://github.com/sebia1993/nearnights/actions/runs/46233333272/job/141258235261) manual smoke timed out after 1200 seconds. No internal error evidence; frozen prompt and asset validation skipped; no candidate uploaded. New candidate adds frozen smoke error reporting contract and diagnostics, without removing any gate. Exact new candidate results pending.

- Diagnostic SHA `98b718776c3b9fe72c6c9b89768d6482e6259208` [CI 46238187344](https://github.com/sebia1993/nearnights/actions/runs/46238187344): source 5/5, three OS 35/35, Windows/Linux actual queue 4/4 and CLI 3/3. Frozen manual RED now reports python312.dll ABI conflict importing unicodedata in Blender. Frozen GUI/version and invalid path reporting pass; remaining frozen prompt and asset gates not executed. New candidate isolates raw resources under blender_runtime; full exact-candidate verification pending.

## Exact candidate GREEN (release pending)
- `850986ae031b55259a4cde042638d70a6ed4858f` [CI 46242663846](https://github.com/sebia1993/nearnights/actions/runs/46242663846) 6/6; source unit 35/35 each OS, actual Blender queues 4/4 per Windows/Linux, source CLI 3/3, frozen Windows GUI/manual and prompt CLI 3/3, .blend reopen, PE x64, size and digest. Candidate 18671037 bytes, SHA256 2a852d510cf1ee9b01655fcf5a414702d60d9b56f48635ff68310daf83cdef38. Publication pinned to this candidate; public download and two emails remain pending.


## Final distribution GREEN
- [Release](https://github.com/sebia1993/nearnights/releases/tag/v0.2.0) / [actual public download verification](https://github.com/sebia1993/nearnights/actions/runs/46247700373/job/141298501876): exact tag `850986ae031b55259a4cde042638d70a6ed4858f`, [EXE](https://github.com/sebia1993/nearnights/releases/download/v0.2.0/NearNightsStudio.exe), 18671037 bytes, SHA256 `2a852d510cf1ee9b01655fcf5a414702d60d9b56f48635ff68310daf83cdef38`, byte comparison and checksum PASS. Release and notification gates complete, all seven packages verified; separate user validation remains. Notifications 2/2 sent and deduplicated. Final checkpoint: [PROGRESS_PROMPT.md](PROGRESS_PROMPT.md).
