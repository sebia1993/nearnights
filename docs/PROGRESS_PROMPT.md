# NN-A-002 — v0.2.0 Prompt Generation

- Scope: approved A plan, 3 categories, complete development, verified Windows EXE release and completion email.
- Target branch: feature/blender-prompt-generation; base source SHA: 73510cfc0a3135cd18ac487e2c04ea6af23ae569; approved plan SHA: 5c7b15f30c8f610a15eb4de4072a070d9fbc08c3.
- Recorded: 2026-11-29 KST.
- Spec: [approved design](superpowers/specs/2026-11-29-blender-prompt-generation-design.md)
- Plan: [implementation tasks](superpowers/plans/2026-11-29-blender-prompt-generation.md)
- Task 1: RED phase test and branch-only workflow added. No parser implementation yet. Observe RED for missing prompt module before implementation; do not describe intentional RED as a product regression. Baseline existing suite was passed on earlier v0.1.0 candidate, not proof for new HEAD.
- Ruling: no network clone or Blender in current execution container; isolated remote feature branch and GitHub CI serve as worktree/test environment. This does not substitute for real runtime verification.
- Preflight: Task 1 SceneSpec/AnalysisResult consumed by Task 2 common scene, Task 3 registry, Task 4 Batch/export, Task 5 UI, Task 6 smoke and Task 7 package. Strict schema and stable interfaces. Preserve manual mode and use fixed program-owned paths. All future tasks depend on earlier tested contracts.
- Next: check exact test-only commit workflow, confirm expected ModuleNotFoundError, implement Task 1, run green and full regression, then proceed Task 2–7.
- No v0.2.0 build/release/email yet. v0.1.0 remains immutable. User-device/GPU/visual quality separate pending.

## Progress baseline
Same 100-point weights as approved spec; count package implementation only when corresponding source criterion complete; for templates use 8/6/6 subweights. Count verification only with actual current candidate evidence. Tests written are not product implementation. New feature implementation 0/100; verified 0/100; previous comparable implementation 0%, change +0 pp.
| Package | Weight | Implementation points | Verified points | Status |
|---|---:|---:|---:|---|
| Prompt analyzer | 15 | 0 | 0 | RED tests authored, execution pending |
| Common scene | 20 | 0 | 0 | Not started |
| Three generators | 20 | 0 | 0 | Not started |
| GUI | 10 | 0 | 0 | Not started |
| Batch/output | 15 | 0 | 0 | Not started |
| Verification | 15 | 0 | 0 | Not started |
| Package/release | 5 | 0 | 0 | Not started |

## Task 1 — RED observed, implementation candidate
- RED: [CI 46164854128](https://github.com/sebia1993/nearnights/actions/runs/46164854128), exact test-only SHA 24ac33edd3691b48279a3aa462466e4f4162047d. All three OS jobs failed at the intended absent module; Ubuntu log: ModuleNotFoundError: No module named 'studio.prompt'. Existing five legacy tests passed. No failure suppressed.
- Added studio/prompt/{__init__,schema,validator,vocabulary,parser}.py; strict typed schema and bilingual conservative parser. GREEN and full regression pending on resulting commit. Do not count Task 1 verified or complete before CI success. Resume with exact candidate CI and systematic debugging if failures.
