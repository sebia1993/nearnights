# NN-A-002 — v0.2.0 Prompt Generation

- Scope: approved A plan, 3 categories, complete development, verified Windows EXE release and completion email.
- Target branch: feature/blender-prompt-generation; base source SHA: 73510cfc0a3135cd18ac487e2c04ea6af23ae569; approved plan SHA: 5c7b15f30c8f610a15eb4de4072a070d9fbc08c3.
- Recorded: 2026-11-29 KST.
- Spec: [approved design](superpowers/specs/2026-11-29-blender-prompt-generation-design.md)
- Plan: [implementation tasks](superpowers/plans/2026-11-29-blender-prompt-generation.md)
- Initial Task 1 RED phase (historical): test and branch-only workflow added before parser implementation; intended RED was observed. Baseline existing suite was passed on earlier v0.1.0 candidate, not proof for new HEAD.
- Ruling: no network clone or Blender in current execution container; isolated remote feature branch and GitHub CI serve as worktree/test environment. This does not substitute for real runtime verification.
- Preflight: Task 1 SceneSpec/AnalysisResult consumed by Task 2 common scene, Task 3 registry, Task 4 Batch/export, Task 5 UI, Task 6 smoke and Task 7 package. Strict schema and stable interfaces. Preserve manual mode and use fixed program-owned paths. All future tasks depend on earlier tested contracts.
- Next: Task 2–7, see latest checkpoint below.
- No v0.2.0 build/release/email yet. v0.1.0 remains immutable. User-device/GPU/visual quality separate pending.

## Progress baseline
Same 100-point weights as approved spec; count package implementation only when corresponding source criterion complete; for templates use 8/6/6 subweights. Count verification only with actual current candidate evidence. Tests written are not product implementation. Initial baseline (historical): new feature implementation 0/100; verified 0/100. Current progress: 15/100 implementation and 15/100 verified, +15 pp.
| Package | Weight | Implementation points | Verified points | Status |
|---|---:|---:|---:|---|
| Prompt analyzer | 15 | 15 | 15 | Implemented; exact source CI passed 3/3 |
| Common scene | 20 | 0 | 0 | RED component tests authored; execution pending |
| Three generators | 20 | 0 | 0 | Not started |
| GUI | 10 | 0 | 0 | Not started |
| Batch/output | 15 | 0 | 0 | Not started |
| Verification | 15 | 0 | 0 | Not started |
| Package/release | 5 | 0 | 0 | Not started |

## Task 1 — RED observed, implementation candidate
- RED: [CI 46164854128](https://github.com/sebia1993/nearnights/actions/runs/46164854128), exact test-only SHA 24ac33edd3691b48279a3aa462466e4f4162047d. All three OS jobs failed at the intended absent module; Ubuntu log: ModuleNotFoundError: No module named 'studio.prompt'. Existing five legacy tests passed. No failure suppressed.
- Added studio/prompt/{__init__,schema,validator,vocabulary,parser}.py; strict typed schema and bilingual conservative parser. GREEN and full regression subsequently passed; see latest checkpoint below. Resume with exact candidate CI and systematic debugging if failures.

## Task 1 — GREEN and regression verification
- Source candidate: `0adccf44f4a2622920597b8a0052b2a8821e5bd7`; [CI run 46165015470](https://github.com/sebia1993/nearnights/actions/runs/46165015470) completed successfully on Ubuntu, Windows and macOS (3/3 jobs). Compile, prompt unit tests and complete regression suite passed on each. RED evidence above remains valid. Nine prompt test methods cover bilingual analysis, object/render counts, colors/HEX, defaults, ratio/resolution, properties, unsupported/conflicting prompts and strict schema round-trip. No actual Blender rendering verified for v0.2.0 yet.
- Task 1 implemented and unit-verified according to the approved package criterion; 15/100 implementation and 15/100 package-weighted verification as of the tested source SHA; +15 percentage points relative to initial 0% baseline. Overall release gates remain incomplete. This is not a claim that arbitrary natural-language prompts or images are validated.
- Next: Task 2 common Blender scene components, first write failing bpy scene-attribute tests and observe expected RED, then implement materials, primitives, lighting, background, camera/composition and run actual Blender smoke. Resume according to approved plan. The current source SHA and the following status-only commit are distinct.
- Common development instructions read and applied, project-specific authorized final release and recipient notifications configured in automation (no personal data in repo). No v0.2.0 EXE, release or email yet. Existing v0.1.0 unchanged. Physical GPU/user device/visual acceptance separate.

## Unified scope and selective source transfer
- User approved stopping B-plan scheduled development and consolidating unfinished B scope into v0.2.0. B automation paused; only NN-A-002 continues. Historical B HEAD: `239f9d9a717ddf816271b3a10c48168a8deb0ba8`; [B commit](https://github.com/sebia1993/nearnights/commit/239f9d9a717ddf816271b3a10c48168a8deb0ba8) and [CI 46166317577](https://github.com/sebia1993/nearnights/actions/runs/46166317577), 5/5 passed (three platform unit jobs, Linux Blender CPU and Windows packaged render). This is B evidence only.
- A source before transfer: `087a00f7fda082da4360d1c5d98857bf1898401b`. Verified studio/core.py, studio/gui.py, tests/test_studio.py were identical to common base `73510cfc0a3135cd18ac487e2c04ea6af23ae569`, so reused those three source/test files from B without overriding A prompt code or importing B status/workflow. No changes to original script, main, upstream, frozen B branch or prior release. A-branch regression on resulting source commit pending. Actual Blender cancellation still pending; B test uses a real Python child process.
- Existing 15/100 implementation and last verified 15/100 package score are unchanged because partial Task 4/5 components do not satisfy an entire package. Previous comparable progress +0 pp. Latest combined SHA verification pending; Task 1 evidence is the earlier unchanged parser's CI, not proof of all merged behavior.
- Next: check combined candidate CI, resolve any failures, proceed Task 2 RED and actual Blender common-scene validation. Incorporate the consolidated scope in Tasks 2–7 as described in the spec and implementation plan. v0.2.0 release and email remain pending. Only one future v0.2.0 release; do not repeat v0.1.0 release or email.

### Consolidation regression evidence
- Exact consolidated source SHA `6ecd0f0cc972194627acf36d8450cd21b2eb48ea`: [CI 46168288289](https://github.com/sebia1993/nearnights/actions/runs/46168288289), 3/3 Windows/macOS/Linux jobs passed (compile, prompt and full regression). Reused retry/child-process cancellation tests and existing prompt tests are validated on the combined code. Actual Blender cancellation and full-size render remain pending. No additional package completed; 15/100 implementation and 15/100 verified (+0 pp). Next: Task 2 common scene RED/actual Blender checks. The status-only commit does not change validated product code.

## Task 2 — component RED candidate (2026-11-29 02:23 KST)
- Re-read common guideline, authorized spec/plan/AGENTS and exact consolidation evidence. A source `6ecd0f0cc972194627acf36d8450cd21b2eb48ea`, CI [46168288289](https://github.com/sebia1993/nearnights/actions/runs/46168288289) three jobs passed; starting metadata HEAD `d4448fd643089acc4dc62c54a1ab74000aa5be7b` changed docs/status only. No open PR/issues or active A CI at preflight. B branch and main unchanged.
- Added `blender_tests/scene_smoke.py` first (seven bpy test methods: linear color, metal/glass/matte/emission, deterministic primitives, unsupported kind, 60 camera projections across five ratios/four views/three placements, background and lighting). Tests exercise real bpy, not mocks. Extended the existing branch-only CI workflow with actual Blender 5.0.1 Linux component smoke using the official checksum-verified distribution, preserving existing cross-platform regression checks.
- Ruling: camera `bounds` is a nonempty tuple of world-space corners (vectors), copy-space must reserve the appropriate half of the frame, center and safe edge margins enforced; repeated camera/lighting application must not accumulate objects. `add_primitive` takes 1.0 as nominal size, linked mesh with material and at most 2.0 extent per axis; unsupported kinds raise ValueError. World gradient must use a color ramp, studio creates geometry. These clarify existing interfaces, not new feature scope.
- Container has neither Blender nor bpy. Run command in actual CI: `blender --background --factory-startup --python-exit-code 1 --python blender_tests/scene_smoke.py -- components`. Expected RED: ModuleNotFoundError for studio.scene (not download/checksum or unrelated runtime error). No production scene modules implemented in this commit. Only after observing expected RED, implement Task 2, then verify GREEN and full regression on exact candidate. Do not call this verification completed until that evidence exists.
- Implementation and verification remain 15/100 each; +0 pp. No release, EXE or notification yet. Next: inspect latest actual component CI job log and follow RED→GREEN. User environment/GPU/visual quality remain separate.
