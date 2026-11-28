# NN-B-001 — NearNights Stock Image Studio checkpoint

- Recorded: 2026-11-29 KST
- Branch: feature/stock-image-studio; main and upstream unchanged.
- Released version: v0.1.0 initial milestone; exact candidate SHA: `b18d0724da92cf5fdfd3e7ef15fac28a3b15b097`.
- User confirmed original author's redistribution permission and requested publication of this initial milestone. Do not misrepresent it as full B-plan completion.
- Release ID 461671298; published 2026-11-29 01:00:40 KST; draft=false.
- [Release](https://github.com/sebia1993/nearnights/releases/tag/v0.1.0) · [EXE](https://github.com/sebia1993/nearnights/releases/download/v0.1.0/NearNightsStudio.exe)
- NearNightsStudio.exe: 11,610,451 bytes; SHA-256 `9cbaada68942a89acfe220e95bb5cd07909d8dad65d1cbf8f3afb68f00675a5c`; SHA256SUMS.txt and CANDIDATE_SHA.txt attached.
- [Exact candidate CI](https://github.com/sebia1993/nearnights/actions/runs/46160890364): all five jobs passed, including Windows GUI, real Windows/Linux CPU renders and cross-platform unit tests.
- [Release preparation](https://github.com/sebia1993/nearnights/actions/runs/46162253508) succeeded; [publication](https://github.com/sebia1993/nearnights/actions/runs/46162826821) succeeded including public tag verification, actual unauthenticated EXE download, file size and SHA-256 verification.
- Completion email: v0.1.0, both designated recipients individually sent successfully via Gmail on 2026-11-29 KST. Deduplicate by release/tag/asset/recipient. No personal addresses or message bodies stored here. Do not republish or resend this version.
- New publication infrastructure commit `03a48149d73eb3bed28b11a35e9b2e678db91e15` triggered separate CI run [46162826742](https://github.com/sebia1993/nearnights/actions/runs/46162826742), completed successfully (confirmed 2026-11-29 KST); not needed to establish the released binary's exact SHA evidence.

## Progress methodology
Same initial 100-point weighted rubric. Implementation 95%; previous comparable estimate 90% (+5 percentage points). Retry implementation added; candidate verification pending. Implementation is not validation. Exact released candidate CI 5/5 successful; overall B-plan verification remains unconfirmed until all remaining design and cancellation gates are proven. User-device checks are separate.

| Work package | Weight | Implemented points | Implementation criterion | Verification criterion |
|---|---:|---:|---|---|
| GUI·환경 설정 | 20 | 20 | 독립 UI, Blender/출력/해상도/장치 설정 및 유효성 검사 | EXE GUI 및 설정 테스트 |
| 렌더 엔진 연동 | 20 | 20 | 원본 장면 재사용, CLI 호출, CPU/GPU 선택·파일 생성 | 실제 Blender Linux/Windows CPU 렌더 및 결과 검사 |
| 배치 실행·결과 관리 | 20 | 20 | 1~100장, 취소, 큐, manifest, 로그, 충돌 방지 | 배치 단위 테스트 및 실제 취소 검증 |
| 디자인·UX 고도화 | 20 | 15 | 5점씩: 3색/카메라 변형, 실시간 로그, 추가 파라미터·고해상도 썸네일, 실패 재시도 | 프리셋·재시도·썸네일 검증 |
| 패키징·개발자 검증 기반 | 20 | 20 | 단일 EXE 빌드 스크립트, CI smoke 및 후보 SHA/체크섬 자동 수집 | 후보 정확 SHA CI 완료 및 EXE 아티팩트 검증 |
| Total | 100 | 95 | estimated 95% | released candidate CI 5/5; overall incomplete |

## Next actions
- v0.1.0 release and both notification deliveries are complete. Never rebuild/re-upload or resend it unnecessarily.
- Remaining approved B-plan work: additional design settings, high-resolution thumbnails, retry/cancellation verification, 100% output testing and regression tests. Continue only within approved scope. Keep released candidate immutable; future release must use its own version and exact validated candidate.
- Physical GPU compatibility, user Windows/macOS environment, stock image visual quality and production acceptance remain user validation.
- No release blocker for v0.1.0. No source changes in publication checkpoint.
- [Status dashboard](../status/index.html) (download/open locally; GitHub blob is not hosted).

## 2026-11-29 — retry and live subprocess cancellation checkpoint
- Source base `73510cfc0a3135cd18ac487e2c04ea6af23ae569`. Changes: `studio/core.py` retry planning, seed and settings validation, fresh batch paths and error reporting; `studio/gui.py` retry button with original settings; `tests/test_studio.py` covers retry subsets, unchanged successful files, repeated retry, foreign/duplicate jobs and live child cancellation/partial cleanup.
- Implementation estimate 95/100 (+5 pp); design/UX 15/20. Overall verification rate unconfirmed; this commit's tests have not executed in current environment, no new candidate release. Existing exact v0.1.0 CI remains historical evidence only. Await branch CI, inspect logs and fix failures before additional changes. Actual Blender cancellation and full resolution still require evidence; subprocess test uses real Python child, not Blender.
- Next: once CI passes, add bounded high-resolution thumbnails and design parameter controls, test actual full-size render and cancellation, then package separate version. No new email until verified release.
