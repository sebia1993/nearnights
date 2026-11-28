# NearNights Blender Prompt Generation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** v0.2.0에서 한국어/영어 프롬프트를 검증 가능한 장면 JSON으로 변환하고 Technology / Abstract / Product Background를 실제 Blender로 생성한다.

**Architecture:** 순수 Python 파서 및 스키마와 Blender 전용 장면 생성기를 분리하고 기존 Settings/Batch를 호환 확장한다. 사용자 입력은 실행 코드가 아닌 검증된 데이터로 전달한다. 출력 관리와 UI는 기존 엔진을 재사용하며 정확한 후보의 검증 결과를 배포 게이트로 삼는다.

**Tech Stack:** Python 3.10+, Tkinter, Blender 4.2+ 대상 (5.0.1 CI), Cycles, Pillow(검토 후 고정), PyInstaller, unittest, GitHub Actions.

**Spec:** [docs/superpowers/specs/2026-11-29-blender-prompt-generation-design.md](../specs/2026-11-29-blender-prompt-generation-design.md)

## Global Constraints
- 작업 브랜치 feature/blender-prompt-generation; 기준 SHA 73510cfc0a3135cd18ac487e2c04ea6af23ae569. 기존 feature/stock-image-studio 자동 작업과 충돌 방지. main, upstream, 원본 Blender V3, v0.1.0 릴리즈 불변. 병합 시 최신 HEAD 확인.
- 한국어/영어 규칙 기반, 오프라인 기본, 외부 API/LLM 및 임의 코드 실행 없음.
- 3개 카테고리만. 미지원 사물/문구/상충 조건은 오류 또는 사용자 확인 필요로 처리. 조용히 무시하지 않는다.
- 명시된 조건과 잠금 값은 변형에서 유지. Seed 기반 장면 재현, 픽셀 일치는 보장하지 않음.
- PNG/JPEG(95), .blend 선택, 1~100장, 256~8192px 및 32MP 상한, samples 1~4096, 25/50/100% 프리뷰. 3:2 기본 6000×4000. 기존 manual mode API/파일 호환.
- Python/Blender/패키지 테스트 결과는 실제 해당 SHA 증거만 사용한다. v0.1.0에 쓰인 일회성 workflow의 재실행 금지. 공개 릴리즈는 권한 범위, 실제 후보, 다운로드, 해시 검증 후 진행; 개인정보 레포 금지.
- TDD 각 작업: 실패 테스트 → 실패 확인 → 최소 구현 → 통과 확인 → 검토 및 작은 커밋. 실행 불가 시 미검증 표시, 우회 금지.

## Review Focus
1. 같은 문장에 지원 사물과 미지원 사물이 섞인 경우 생성 차단 (Task 1).
2. 배경/사물/발광 색상 혼동, 부정 표현, 모순된 copy space와 출력 수량 (Task 1, 2).
3. 조작된 JSON의 스크립트 경로/알 수 없는 필드, 범위 초과 입력 (Task 1, 4).
4. 동일 Seed, 명시색 잠금, 실패 재시도시 성공 파일 유지, 취소 후 잔류 프로세스/부분 파일 (Task 4).
5. 고해상도 이미지 메모리 및 EXE 내부 경로와 Blender 별도 프로세스, 구버전 manual 회귀 (Task 5–7).

## File map
- studio/prompt/{schema,parser,vocabulary,validator}.py: bpy 없는 데이터 모델, 어휘, 해석, 검증.
- studio/scene/{materials,lighting,camera,composition,primitives}.py: Blender 내 공통 scene 구성.
- studio/generators/{registry,technology,abstract,product}.py: allowlist 및 장면 생성.
- studio/core.py, studio/blender_runner.py, studio/rendering/{variation,export,thumbnails}.py: queue 호환, 렌더/결과/재시도.
- studio/gui.py, studio/prompt/panel.py: prompt UI 및 manual UI 유지.
- tests/test_prompt.py, test_prompt_jobs.py, test_prompt_ui.py, test_studio.py, blender_tests/scene_smoke.py: 단계별 검증.
- .github/workflows/studio-prompt-checks.yml, studio/__main__.py, studio/__init__.py, docs/PROGRESS_PROMPT.md: 검증/배포/상태. 공통 기존 현황판과 혼동 금지.

---

### Task 1: Schema 및 한국어/영어 Prompt Analyzer (15%)
**Files:** Create studio/prompt/{__init__,schema,parser,vocabulary,validator}.py; tests/test_prompt.py
**Interfaces:** `parse_prompt(text: str) -> AnalysisResult`; `SceneSpec.from_dict(data: dict) -> SceneSpec`; `SceneSpec.to_dict() -> dict`; `validate_spec(spec: SceneSpec) -> None` (ValueError). AnalysisResult fields: spec: SceneSpec|None, recognized: list[str], defaults: list[str], warnings: list[str], unsupported: list[str], errors: list[str]; ready = spec is not None and not unsupported and not errors. SceneSpec v1 fields: schema_version, template (technology/abstract/product), object_kind, object_count, object_scale, rotation_deg, background_color, background_style, object_color, emission_color, material, lighting, camera, subject_position, copy_space, style, width, height, percent, samples, count, seed, vary, locked_fields, image_format, save_blend. Prompt raw text stored separately in job metadata, never executable.
- [ ] Write failing tests with assertions:
```python
r = parse_prompt("검은색 배경에 금속 AI 반도체 칩, 파란색 네온, 오른쪽 여백, 6000×4000, 4장")
assert r.ready and r.spec.template == "technology"
assert r.spec.background_color == "#000000"
assert r.spec.emission_color == "#008CFF"
assert r.spec.material == "metal"
assert r.spec.subject_position == "left" and r.spec.copy_space == "right"
assert (r.spec.width,r.spec.height,r.spec.count) == (6000,4000,4)
assert "emission_color" in r.spec.locked_fields
assert parse_prompt("black background, metal AI chip, blue neon, right copy space, 6000x4000, 4 images").spec.to_dict() == r.spec.to_dict()
assert parse_prompt("구체 3개, 무광, 보라색").spec.object_count == 3
assert parse_prompt("원형 제품 전시대, 스튜디오 조명").spec.template == "product"
assert not parse_prompt("AI 칩과 고양이").ready
assert not parse_prompt("파랑 말고 빨강 AI 칩").ready
assert not parse_prompt("AI 칩, 왼쪽 여백, 오른쪽 여백").ready
assert not parse_prompt("AI 칩 10000장").ready
assert not parse_prompt("AI 칩 8192x8192").ready
```
Also test empty text, case/Unicode punctuation, object count vs render count, HEX color, distinct background/object/emission, unknown field including source or script, impossible copy-space conflict, unsupported term in a known category, explicit resolution vs ratio and defaults. Unknown fields raise ValueError. Test input length cap 4096 characters.
- [ ] Run `python -m unittest discover -s tests -p test_prompt.py -v` and record expected failure due to unimplemented module.
- [ ] Implement dataclass schema and strict decoding (reject unknown keys/types, bool as int, non-finite floats, enum mismatch, invalid fields); normalize phrase vocabulary with longest match, contextual color roles, conservative residual/negation detection. Defaults from spec; unresolved conflicting or unsupported terms remain visible. Add tests for round-trip and schema version mismatch.
- [ ] Run command again; all test cases pass. Commit schema/parser independently.

### Task 2: Common Blender scene components (20%)
**Files:** Create studio/scene/{__init__,materials,lighting,camera,composition,primitives}.py; blender_tests/scene_smoke.py.
**Consumes:** validated SceneSpec.
**Produces:** `make_material(name: str, color: str, material: str, emission: bool=False) -> bpy.types.Material`; `add_primitive(scene, kind: str, name: str, location: tuple, size: float, material) -> bpy.types.Object`; `apply_lighting(scene, spec) -> None`; `apply_background(scene, spec) -> None`; `apply_camera(scene, spec, bounds) -> None`.
- [ ] Write Blender failing assertions for material metal/roughness, RGB conversion from hex (sRGB→linear), object placement, camera projection with margin for left/right subject, supported background and light configuration; assert right-copy-space subject bounds projected into left portion, no clipped subject at chosen ratio. For each of 5 ratios use world_to_camera_view.
- [ ] Run `blender --background --factory-startup --python-exit-code 1 --python blender_tests/scene_smoke.py -- components`; expect import failure before implementation.
- [ ] Implement deterministic primitives (sphere/cube/cylinder/ring), bounded scale/count, background, lighting presets; camera focus and framing based on bounds and aspect ratio; convert color correctly; no arbitrary script path. Preserve object material locks.
- [ ] Run components smoke again, all assertions pass; commit. Use headless bpy only in tests for this layer.

### Task 3: Three generators and allowlist (20%)
**Files:** Create studio/generators/{__init__,registry,technology,abstract,product}.py; extend blender_tests/scene_smoke.py.
**Produces:** `generate_scene(spec: SceneSpec) -> bpy.types.Scene` via registry mapping; technology builds on unchanged original V3 through a fixed app-owned path, abstract/product create new scenes.
- [ ] Write failing Blender tests: technology scene retains processor/PCB, exact requested color and camera placement; abstract 3 sphere objects with matte purple; product one cylindrical podium plus studio backdrop; invalid template rejected before execution. Check requested objects, material and camera properties, not just file presence; check original script blob matches v0.1.0.
- [ ] Run `blender --background --factory-startup --python-exit-code 1 --python blender_tests/scene_smoke.py -- generators` expecting failure.
- [ ] Implement registry strict allowlist and three generators. Technology: apply role-specific materials/emission, trace accents, controlled transforms without modifying source script. Abstract: deterministic layout for 1–24 primitives; product: one or grouped round/square podiums, no unsupported physical product. Validated template-specific object options; reject incompatible values.
- [ ] Render 3 fixtures at 25%, CPU samples 4; verify nonblank outputs plus requested scene property assertions. Run generator smoke, commit.

### Task 4: Render queue, variations, export and retry (15%)
**Files:** Modify studio/core.py, studio/blender_runner.py; create studio/rendering/{__init__,variation,export,thumbnails}.py; tests/test_prompt_jobs.py; tests/test_studio.py.
**Consumes:** SceneSpec, generate_scene. **Produces:** extend Settings with `scene_spec: dict|None=None` and `prompt_text: str=""` without breaking existing manual constructor; `variant_spec(spec: SceneSpec, index: int) -> SceneSpec`; `plan_retry(settings: Settings, prior_jobs: list[dict]) -> tuple[Path,list[dict]]`; `inspect_output(path: Path, width: int, height: int, image_format: str) -> None`; `make_thumbnail(path: Path, destination: Path, max_size: int=512) -> Path`.
- [ ] Write failing tests for deterministic variation, locked emission, count/resolution, identical retry Seed/spec, unique batch folder; prior completed files never modified; unknown source/script rejected before subprocess. Add invalid/partial PNG/JPEG test, thumbnail bounds, pre-cancel and live subprocess cancellation test with real short-lived fixture process. Check manifest carries original prompt and resolved spec/seed and no arbitrary paths. Assert manual settings still generate legacy 3:2 jobs.
- [ ] Run `python -m unittest discover -s tests -p test_prompt_jobs.py -v`; expect missing modules/signature.
- [ ] Implement safe handoff, JSON validation in both processes, runner dispatch using known modules; protect frozen app imports with fixed root, no shell or user-specified source; output dimensions use floor and actual Blender resolution. Write PNG/JPEG with correct extension, optional .blend, per-job log, manifest atomic update; bounded thumbnail decoding with Pillow pin; preserve successful assets, delete partial results on failure, retry only failed/cancelled jobs in new directory. Cancel process and verify exit; queue remains responsive.
- [ ] Run full unit suite, then actual Blender 3 prompt smoke, optional .blend reopen check, 6000×4000 low-sample smoke, JPEG and cancellation test; record duration/limits. Commit.

### Task 5: Prompt GUI and gallery (10%)
**Files:** Modify studio/gui.py, studio/__main__.py; create studio/prompt/panel.py, tests/test_prompt_ui.py.
**Interfaces:** `PromptPanel(parent, on_generate)`; `analysis_to_settings(result: AnalysisResult, blender: str, output: str, device: str) -> Settings`; only ready result can start. Editable structured fields revalidate and update locks; changing prompt invalidates previous analysis.
- [ ] Write failing tests: analysis invalidation, invalid inputs never call Batch.start, category/ratio/quality/output selections, explicit 4 count not overwritten by default, manual mode unchanged, chosen .blend option, failed retry uses selected jobs only.
- [ ] Run `python -m unittest discover -s tests -p test_prompt_ui.py -v`; expect missing controller.
- [ ] Implement separate prompt/manual tabs, analysis details and warnings, explicit generate confirmation, live queue/log, cancel, retry, thumbnails for all sizes, image/result folder open, readable Korean labels. Disable generate when invalid or active, controls responsive during rendering. Preserve old interface.
- [ ] Run unit suite and actual GUI smoke on Windows; Linux use xvfb if available; record macOS interactive verification separately. Commit.

### Task 6: Cross-platform integration and quality gates (15%)
**Files:** Modify tests/test_studio.py, studio/__main__.py, blender_tests/scene_smoke.py; create .github/workflows/studio-prompt-checks.yml, docs/PROMPT_TEST_MATRIX.md.
- [ ] Write expected smoke fixture assertions for Korean/English equivalent settings, 3 templates, exact output size, JPEG/PNG/.blend reopen, unsupported prompts reject without subprocess, batch retry/real cancellation, fixed Seed scene reproducibility. Verify old manual renderer and original V3 unchanged.
- [ ] Run locally/CI to detect missing smoke cases. Do not remove or skip a failing gate.
- [ ] Implement `python -m studio --smoke-prompt --blender <path> --output <folder>` to exercise same parser/Settings/Batch path as GUI; verify manifests/images; no network dependency except CI installation. CI uses tested Blender 5.0.1 official checksum; unit matrix windows/macOS/Linux; actual Blender CPU Linux and Windows; full 6000×4000 CPU low sample fixture and output format checks; smoke GUI/packaged executable. Status docs only changes excluded from CI. Record current run link, SHA and actual results.
- [ ] Run `python -m compileall -q studio tests`; `python -m unittest discover -s tests -v`; verify all CI jobs on exact candidate SHA. Commit corrections and rerun exact candidate as needed.

### Task 7: Version, EXE candidate, release (5%)
**Files:** Modify studio/__init__.py, README.md; add version-specific build/release workflow and docs/PROGRESS_PROMPT.md. Existing v0.1.0 one-shot workflows remain inert.
- [ ] Write failing packaging checklist and smoke assertions: app version v0.2.0, frozen modules/resources loaded, manual and prompt flows open and render, EXE independent of Python install, Blender separately installed, exact candidate SHA text, SHA256 digest and asset size. Check public repo has no private keys or recipients in files.
- [ ] Build candidate using PyInstaller with pinned Python/Pillow, include original script and fixed generator/runner resources, validate frozen Python import path inside external Blender and Windows DLL search cleanup. Run EXE smoke tests via subprocess with actual Blender; record filename, digest, candidate SHA and output fixtures.
- [ ] Confirm all previous tasks actually pass and redistribution permission covers new release; publish v0.2.0 only using verified candidate artifact, never re-upload v0.1.0. Use explicit branch/version gate, tag exact candidate SHA, check existing release before mutation. Verify download by fetching public asset, comparing actual hash and size. Notify approved recipients individually via Gmail only after validated release; deduplicate version/asset/recipient and record non-sensitive result. If permissions/validation block, report and keep draft only.
- [ ] Update progress and the approved single dashboard with separated project weights, exact SHA, CI and release links, remaining physical GPU/user device/visual quality checks; preserve old release records. Do not auto merge to main/upstream without separate permission.

## Self-review and acceptance
Every task consumes earlier documented interfaces; each feature has tests; no product code is implemented by this plan. Spec scope/constraints, old manual compatibility and release security gates are preserved. Progress estimates cannot be counted as runtime success. Initial implementation progress: no new product changes yet. Execution method: native sequential implementation is suggested due to shared scene/schema interfaces; actual separate agent capability not assumed. Begin only after plan review/confirmation; use executing-plans and TDD at execution time.

## Consolidated B-plan handover (user approved 2026-11-29 KST)
- The separate B-plan automation NN-B-001 is paused. All unfinished B-plan scope now belongs to NN-A-002 and must ship through v0.2.0, not a separate release. Preserve the frozen B branch, main, upstream, original V3 and v0.1.0 assets. Do not restart B automatically.
- Reuse B branch commit 239f9d9a717ddf816271b3a10c48168a8deb0ba8 (source diff against 73510cfc0a3135cd18ac487e2c04ea6af23ae569; CI 46166317577 succeeded 5/5). Selectively transferred studio/core.py, studio/gui.py and tests/test_studio.py because the v0.2.0 copies matched the common base exactly; no wholesale merge of status documents or workflows. Revalidate transferred behavior on this branch; B CI alone is not A CI evidence.
- Retain existing manual mode, including original settings/seed retry, failure/cancelled-only retry, new output folders, successful output preservation and real child-process cancellation/cleanup. Extend the shared queue to prompt mode without duplicate retry implementations. Verify manual and prompt retry (including selected failed/cancelled jobs), preserve the resolved spec and seed.
- Complete additional design controls (camera, material, lighting, colors and technology circuit/trace variations), safe bounded high-resolution thumbnails in both modes, live render log/progress, full-size output and actual Blender cancellation (not only a Python subprocess) with regression tests. Use the approved shared scene modules, generators, queue and GUI, not a second product. Explicit prompt constraints remain locked. User-device/GPU/subjective quality remain separate. Photoshop and additional categories stay out of scope.
- Mapping: Tasks 2–3 cover shared design/technology controls, Task 4 covers retry, cancellation, thumbnail/export, Task 5 covers GUI/manual parity and live progress, Task 6 covers integration/full-size/actual Blender cancellation, Task 7 covers one verified v0.2.0 release and recipient-specific notification. Existing 7-stage weights unchanged; partial reused implementation is not a completed package. No duplicate CI or release. Do not count historic v0.1.0 or B CI as verification of the final v0.2.0 candidate.
