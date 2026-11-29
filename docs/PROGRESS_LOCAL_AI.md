# NN-C-003 — C안 진행 현황

- 2026-11-29 KST: user approved C design and implementation plan, instructed development. Branch feature/local-ai-generation; initial base 239f9d9a717ddf816271b3a10c48168a8deb0ba8 (B CI 46166317577 historical only). Main/upstream/A/B and v0.1.0 unchanged.
- Design [spec](superpowers/specs/2026-11-29-local-ai-windows-design.md), [implementation plan](superpowers/plans/2026-11-29-local-ai-windows.md).
- Ruling: local execution container cannot resolve github.com; use isolated remote branch and branch-scoped Windows CI for RED/GREEN. No local Windows/ComfyUI/GPU available. No synthetic pass claims.
- Interface preflight: Task 1 RuntimeConfig/controller -> Task 2 ComfyClient, Task 3 queue/controller, Task 5 setup; Task 2 GenerationRequest/client -> Task 3 job records and Task 4 output metadata; Task 3/4 -> Task 5 UI; all -> Task 6 packaging/integration. No conflicting public interfaces found. External/shared servers never stopped/interrupt; later ownership proof is required for global interrupt.
- Task 1 RED: add tests/test_local_ai_runtime.py and .github/workflows/local-ai-checks.yml before production implementation. Await exact test-only candidate CI; expected missing studio.local_ai import. Existing B regression included. Need verify failure cause before GREEN.
- Implementation 0/100; verification 0/100 (+0 pp each). Tasks: runtime 15, API/workflow 20, queue 20, output 15, GUI 15, verification/package 15. New tests are not implementation. No C release/EXE/email.
- Next: inspect RED result, implement config/runtime and tests, run GREEN/full regression, official CPU probe and physical Win11 RTX separately. Pin runtime only after actual evidence.

## Task 1 — exact RED run and continuation
- Test-only candidate: `d7806fd1e504310996b3cf1b268277f36d9fce87`. [Windows CI run 46220295096](https://github.com/sebia1993/nearnights/actions/runs/46220295096) observed queued; expected import failure, not yet observed. Do not implement before checking the expected RED; do not trigger duplicate runs.
- Hourly C-specific continuation task registered successfully. It does not alter A/B automations. Continue by inspecting the exact test run; if expected failure, implement Task 1 and verify. Physical runtime/GPU and C-specific mail approval remain pending. No C release or mail.
