# NearNights C안 호환성·검증 기록 (NN-C-003)

이 문서는 승인된 Task 6의 호환성 증거를 관리한다. 실제 ComfyUI/SDXL/물리 Windows 11 검증 전에는 지원 버전을 확정하지 않는다.

## 호스팅 Windows QA 빌드 관측 — 2026-11-30 KST

| 항목 | 확인된 값 |
|---|---|
| 소스 후보 | `c91c19de17171e40bf78997d7ba5bad073269659` |
| Windows CI | [46329703911](https://github.com/sebia1993/nearnights/actions/runs/46329703911) |
| Windows 전체 회귀 | 194/194, 30.261초 (unit job 141556441032) |
| QA 빌드 | 성공 (qa-build job 141556912414) |
| 호스트 | Windows Server 2025, 10.0.26100, AMD64 (물리 Windows 11 아님) |
| 앱 Python / PyInstaller | 3.12.10 / 6.11.1 |
| Pillow / websockets | 12.3.0 / 16.0 |
| EXE | NearNightsStudio-LocalAI.exe |
| 파일 크기 | 20,520,484 bytes |
| SHA-256 | `9fb3e10b1b5db3c2f3d97ca7d0600eba1dc8d1f4a6533eecd4acdd2d4318a805` |
| 패키지 리소스 및 GUI 기동 | --smoke-local-ai-resources / --smoke-gui 성공, 실행 전후 해시 일치 |
| 배포 | 업로드된 Actions artifact 0개, C Release Asset 없음. 다운로드 검증 미실시. |

빌드 시점의 QA_BUILD.json은 qa_build_only이며 gui_smoke_verified=false를 유지한다. 별도 이후 CI 로그에서 동일 SHA/EXE의 두 기동 명령과 해시 재검사가 성공한 것을 확인했다. 빌드 JSON을 사후 실제 추론 또는 배포 성공으로 해석하지 않는다. 호스팅 작업 종료 후 해당 바이너리 바이트에 접근할 수 없으므로 나중에 배포가 승인되면 정확한 후보에 대해 새 빌드 및 검증이 필요하다. 기존 성공 SHA의 중복 빌드는 지금 실행하지 않는다.

## 실제 엔진/장치 검증 현황

| 환경 | 현재 상태 | 필요한 증거 |
|---|---|---|
| 실제 ComfyUI CPU | 사용자 검증 대기 | 512px, 1 step, 실제 PNG 및 CPU smoke JSON, 실제 runtime release/commit |
| Windows 11 RTX CUDA | 사용자 검증 대기 | 1024px, 20 steps, GPU/드라이버/VRAM, 정확한 후보·실제 PNG |
| AMD / Intel / 구형 4GB GPU | 지원 미확정 | 별도 실제 호환성·메모리 검증 |
| 오프라인 및 외장 HDD/SSD | 사용자 검증 대기 | 네트워크 차단(루프백 유지), 저장장치 경로/재연결, 실제 모델 로딩·생성 |
| 기존 Blender | 호스팅 앱 기동 및 기존 회귀만 통과 | 실제 외부 Blender 렌더 및 물리 Windows 11 확인 |
| 모델 | SDXL Base 1.0 출처/공식 참조 해시 확인, 실제 파일 미검증 | 실제 파일 해시·라이선스 동의·로딩 및 생성 |
| 의존성 및 재배포 | 보류 | 전체 전이 의존성/라이선스 및 C 앱 재배포 범위 확인 |

runtime.lock.json은 실제 검증 전 null/미확정 상태를 유지한다. 모델이나 런타임을 동봉/자동 다운로드하지 않는다. 포크와 원본 GitHub metadata의 license는 null이며, v0.1.0의 기존 배포 승인 기록이 C 배포 범위를 자동으로 증명하지 않는다. C QA 공개 배포 권한과 라이선스 확인 전 Release Asset을 게시하지 않는다.

사용자 절차: [LOCAL_AI_WINDOWS_SETUP_KO.md](LOCAL_AI_WINDOWS_SETUP_KO.md). 상세 개발 기록: [PROGRESS_LOCAL_AI.md](PROGRESS_LOCAL_AI.md).

## Windows QA 빌드 의존성 기준선 — 2026-11-30 KST

이전 실제 성공 QA job [141556912414](https://github.com/sebia1993/nearnights/actions/runs/46329703911/job/141556912414)의 pip 설치 로그에서 아래 정확한 버전을 확인했다. packaging은 설치 환경에 이미 존재했다. 기존 직접 의존성 3개 외에 전이/빌드 의존성 6개를 동일 버전으로 고정하고 QA 빌드 전후 메타데이터 및 버전을 비교한다.

| 패키지 | 관측 버전 |
|---|---|
| Pillow | 12.3.0 |
| websockets | 16.0 |
| PyInstaller | 6.11.1 |
| altgraph | 0.17.5 |
| packaging | 26.4 |
| pefile | 2023.2.7 |
| pyinstaller-hooks-contrib | 2026.10 |
| pywin32-ctypes | 0.2.3 |
| setuptools | 84.2.1 |

새 QA_BUILD.json의 build_dependency_metadata는 설치 패키지의 버전, 선언된 License-Expression 및 제한 길이의 License 메타데이터를 기록한다. 이는 실제 동봉 바이너리 구성, 라이선스 원문/고지 의무, 취약점 검사, 공급망 해시 또는 재배포 권한 증명이 아니다. dependency_license_review_complete 및 dependency_security_review_complete는 false를 유지한다. Windows에서 새 고정 목록 설치 및 실제 빌드는 아직 미실행. 포크/원본 license metadata null 재확인. 배포 조건 및 공식 runtime/model 실측 게이트 유지. 실제 검증은 사용자 담당.
