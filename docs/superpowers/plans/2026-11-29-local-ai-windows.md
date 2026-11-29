# NearNights Windows 11 Local AI Generation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Run real offline prompt-to-image generation through ComfyUI in the existing Windows 11 x64 NearNights desktop app, without requiring users to edit ComfyUI nodes.

**Architecture:** Preserve Blender manual mode and isolate local AI behind `studio/local_ai`. A loopback-only API client and runtime controller feed a versioned allowlisted SDXL workflow to an app-owned persistent sequential queue, then validate/store results and expose them in a Tkinter tab. Release the app EXE separately from external runtimes/model weights.

**Tech Stack:** Python 3.12, Tkinter, SQLite, HTTP/WS client (pin tested version), Pillow (pin tested version), PyInstaller, official ComfyUI Windows Portable/Manual, SDXL safetensors.

**Spec:** [Windows 11 local AI design](../specs/2026-11-29-local-ai-windows-design.md). Approved by user 2026-11-29 KST; implementation authorized on separate C branch.

## Global constraints
- Branch `feature/local-ai-generation` only, base 239f9d9a717ddf816271b3a10c48168a8deb0ba8. No edits to A/B/main/upstream or existing Release. First milestone proposed `v0.3.0-local-ai.1`, separate prerelease until integration/approval.
- Windows 11 x64 target. Preserve existing Blender workflow and tests. Localhost only, no cloud fallback, external ComfyUI and models (no weights, untrusted custom nodes or arbitrary workflow import).
- Immutable exact tested versions, SHA/digest evidence, no duplicate build. TDD RED -> GREEN -> full regression -> commit for each implementation package. For each package, verify prior inputs and record source SHA, CI link, failure/next step, implementation and verification scores.
- Default 1024x1024, 20 steps, CFG 7, euler/normal, batch_size=1; resolution 512–1536 and multiple of 64, total pixels <=2,359,296, steps 1–50, CFG 1–15, count 1–100, unsigned 64-bit seed. Other exact spec settings in linked design.
- No GPU support claim or final release on mock evidence; record CPU smoke, physical Win11 RTX, offline generation, model license independently. No automatic mail unless separately approved for this C milestone.

## Review focus
1. Unknown POST submission due to timeout → reconcile; no duplicate jobs.
2. Shared engine cancellation and wrong prompt IDs → never interrupt foreign job.
3. Missing/remounted external model/output drive, UTF-8 paths and insufficient space → explicit actionable error, no partial success.
4. Corrupted/truncated image, server-supplied path traversal, invalid remote API address → fail safely and no unwanted writes/network.
5. Frozen EXE working directory/packaged resources/child process and memory cleanup → correct absolute paths, only terminate owned process.

## Task 1 — Runtime compatibility and local configuration (15 points)
Files: create `studio/local_ai/__init__.py`, `config.py`, `runtime.py`, `runtime.lock.json`, `tests/test_local_ai_runtime.py`; new branch-only CI workflow.
Interfaces: `RuntimeConfig(root: Path, port: int, profile: str, managed: bool, output: Path)`; `validate_runtime(config)->RuntimeConfig`; `RuntimeController.start()->None`, `stop()->None`, `owns_process()->bool`; `probe()->dict`.
- [ ] Write tests for missing runtime, existing port, unicode paths, subprocess argv/no shell, external process stop prohibited, loopback bind and restart.
- [ ] Verify RED `python -m unittest discover -s tests -p test_local_ai_runtime.py -v`.
- [ ] Implement configuration and engine detection/launch with fixed argv; pin exact runtime only after official install and actual probe. Record compatible device info. Use LOCALAPPDATA for config.
- [ ] GREEN tests and official CPU runtime probe; manually test Win11 RTX and list AMD/Intel as conditional. Existing B tests pass.
- [ ] Commit `feat: add isolated local AI runtime management`.

## Task 2 — API client and SDXL workflow (20 points)
Files: create `studio/local_ai/client.py`, `workflow.py`, `models.py`, `workflows/sdxl-text-to-image.json`, `tests/test_local_ai_client.py`, `tests/test_local_ai_workflow.py`.
Interfaces: `GenerationRequest(prompt_original: str, prompt_effective: str, negative: str, model_id: str, width: int, height: int, steps: int, cfg: float, seed: int, count: int)`; `validate_request(request)->GenerationRequest`; `build_workflow(request, job_id: str, seed: int)->dict`; `ComfyClient.system_stats()`, `object_info()`, `submit(workflow: dict, client_id: str)->str`, `history(prompt_id: str)->dict`, `queue()->dict`, `fetch_image(image_ref: dict)->bytes`.
- [ ] Tests: canonical workflow core nodes, correct positive/negative text and seed, checkpoint exists in engine options, dimensions/steps/seed limits, injection as text only, non-loopback/redirect rejected, malformed JSON/timeouts/HTTP errors, missing nodes, unknown model, unsupported extension rejected.
- [ ] RED for test_local_ai_client.py and test_local_ai_workflow.py.
- [ ] Implement pinned HTTP requests, bounded timeouts, core-node JSON template (CheckpointLoaderSimple, CLIPTextEncode, EmptyLatentImage, KSampler, VAEDecode, SaveImage), local path checks and validated parameters. Do not accept arbitrary workflow JSON. Keep SDXL and future FLUX/SD1.5 workflows separate.
- [ ] GREEN against loopback fake HTTP server, then real ComfyUI CPU 512x512 1-step smoke with pinned approved model. Confirm image dimensions and decode; one real sample retained as evidence.
- [ ] Commit `feat: add validated SDXL workflow and ComfyUI client`.

## Task 3 — Persistent queue, progress, cancel/retry (20 points)
Files: create `studio/local_ai/jobs.py`, `events.py`, `tests/test_local_ai_jobs.py`, `tests/test_local_ai_events.py`.
Interfaces: `JobStore(db: Path)`; `enqueue(request)->list[str]`; `JobController(client, store, runtime, output_store).run_pending()`; `cancel(job_id: str)`; `retry(job_id: str)->str`; `reconcile()`; `events` thread-safe queue, job_id + state + confirmed step counters.
- [ ] RED tests for 4-image serial queue and incrementing seeds, valid state transitions, unique job IDs, resume after app/server restart, WS reconnect/history reconciliation, unknown submit no resubmission, foreign events ignored, own queued delete only, shared active cancellation no global interrupt, managed active ID check before interrupt, retry preserves settings and seed.
- [ ] Implement SQLite WAL and transaction-bound state changes, per-job client ID and WS progress (poll fallback), single active job, cancellation restrictions, explicit unknown.
- [ ] GREEN mock server, actual 4-image sequential CPU/RTX test, cancel queued/active dedicated engine and inspect foreign-job safety. Actual hardware test result separate.
- [ ] Commit `feat: add durable generation queue and safe cancellation`.

## Task 4 — Output, thumbnails and model inventory (15 points)
Files: create `studio/local_ai/outputs.py`, `gallery.py`, `tests/test_local_ai_outputs.py`, `tests/test_local_ai_models.py`; modify `models.py` as needed.
Interfaces: `OutputStore.save(job_id: str, png: bytes, metadata: dict)->Path`; `thumbnail(path: Path)->Path`; `export_jpeg(path: Path, dest: Path, quality: int=95)->Path`; `inventory(client, runtime_config)->list[ModelInfo]`.
- [ ] RED tests for PNG header/dimensions/real decode/bounds, invalid image, atomic replacement, path traversal, output collision, unicode/spaces, missing drive, permission/low disk, checksum/manifest; thumbnails of high-resolution original; JPEG export retains original; model directory not overwritten.
- [ ] Implement bounded Pillow decode, unique local generated filenames, metadata and PNG SHA256, atomic writes, persistent preview/cache, supported model inventory/extra_model_paths read-only/user-authorized separate settings. No weights bundled. Complete metadata from spec.
- [ ] GREEN output tests and generation output on real external path (user machine when available); validate gallery against persisted DB.
- [ ] Commit `feat: add local image store and gallery metadata`.

## Task 5 — Windows GUI and offline setup (15 points)
Files: create `studio/local_ai/panel.py`, `setup_wizard.py`, `tests/test_local_ai_ui.py`; modify `studio/gui.py`, `studio/__main__.py`, `README.md`. Keep B manual mode regression.
Interfaces: `LocalAIPanel(parent, controller, config)`; runtime setup/control, model dropdown, prompts/resolution/count/seed/steps/CFG controls, start/cancel/retry/progress, result gallery and export.
- [ ] RED GUI smoke/test adapter for missing engine, missing checkpoint, first-use config, unavailable device, UI remains responsive during job, close behavior, original/effective prompt unchanged, completed image display and retry, offline error guidance.
- [ ] Implement separate tabs and first-use guided installation path; source + frozen app startup. UI events consumed on Tk main thread. Do not launch unapproved downloads/automatic external translation, show model and license information.
- [ ] GREEN tests; Windows 11 manual workflow smoke (no installed runtime, existing runtime, generated output, close/cancel). Simulate offline (block external network but retain loopback).
- [ ] Commit `feat: add Local AI generation UI and setup wizard`.

## Task 6 — Actual engine validation, packaging and release gates (15 points)
Files: create `tests/integration/test_local_ai_actual.py`, `scripts/build-local-ai.ps1`, `docs/LOCAL_AI_WINDOWS_SETUP_KO.md`, `docs/LOCAL_AI_COMPATIBILITY.md`, `.github/workflows/local-ai-checks.yml`; modify `studio/__main__.py` for smoke CLI, dependency locks.
- [ ] Add/execute fail-first full test for source and EXE startup, actual CPU 512px one-step image, actual RTX 1024px 20-step, 4-job queue, no-network run, safe cancel, real output decode; mock server only for failure cases. Mark missing actual evidence pending rather than skip and pass.
- [ ] Build single EXE with fixed data paths and only app dependencies. CI Windows x64 tests and baseline B regression; pin known official ComfyUI revision and model source/hash. Real Windows 11 RTX user/self-hosted test if hosted runner lacks GPU. Record OS version, GPU driver, VRAM, runtime versions, peak RAM/VRAM, latency, exact source/asset SHA. Distinguish CPU smoke from image-quality proof; no fabricated ETA.
- [ ] Verify downloaded EXE checksum/size, known runtime install instructions and offline launch. Verify licenses of app, runtime/dependencies and any model used; no redistribution of weights. Test 4GB unsupported/low VRAM and memory errors separately; do not promise unsupported hardware. Final stage needs physical Win11 test for final supported claim; if missing label candidate only.
- [ ] Prepare approved prerelease/tag v0.3.0-local-ai.1 only after validation. Real GitHub Release Asset and actual download verification, no overwrite v0.1.0/A release. If C release/email approved send direct link once to approved recipients via private mail workflow, verify sent. Document blockers and status; no public exposure/permissions changes.
- [ ] Commit `test: validate and package Windows local AI milestone`.

## Subsequent scope (not first-milestone blockers)
- FLUX.1 Schnell workflow and separate loader/encoder/VAE, explicit 1–4-step sampler parameters per model, memory profiling and verified license.
- SD1.5 lightweight profile, optional local prompt translation/LLM enhancement, LoRA, img2img/inpaint, upscalers, expanded GPU coverage, optional integration of approved A branch.
- For each extension, new spec/plan/tests/version. No arbitrary custom node auto-install.

## Verification and progress
Task weights 15+20+20+15+15+15=100. At baseline implementation 0%, verification 0% for C (B CI not C evidence). Count a task only when its source criterion met, verified only when exact candidate's required evidence is available. In Task 6 distinguish real Windows 11 RTX validation, hosted CI, user visual acceptance and release status. Initial baseline was 0%; current evidence is recorded in docs/PROGRESS_LOCAL_AI.md.
