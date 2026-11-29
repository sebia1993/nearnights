# NearNights C안 Windows 11 검증 안내 (개발 중)

NN-C-003 · feature/local-ai-generation 전용. 이 문서는 **QA 준비용**이며 실제 CPU/RTX 실행 성공 또는 EXE 배포 완료를 의미하지 않는다. 실제 장비 검증은 사용자가 직접 수행한다. 모델, ComfyUI, Blender는 앱에 동봉되지 않는다. 아래는 소스 CPU smoke 절차이며, EXE 및 GPU 검증 절차는 실제 QA 후보에 연결하여 별도 완성한다.

## 1. 사전 준비

- Windows 11 x64, Git, Python 3.12 x64(앱용). ComfyUI 자체 Python/PyTorch 환경은 별도.
- 공식 ComfyUI 설치 안내: https://docs.comfy.org/installation/comfyui_portable_windows
- 공식 SDXL 모델: https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0
- 모델 라이선스를 직접 확인하고 필요한 파일은 사용자가 별도로 취득한다. 앱/검증 도구는 모델을 다운로드하거나 변경하지 않는다.
- 실제 검증된 ComfyUI/PyTorch 버전은 아직 확정되지 않았다. runtime.lock.json의 미확정 항목을 지원 보증으로 해석하지 않는다.
- 관리형 전용 포트가 비어 있어야 한다. 기존 공유 인스턴스 및 타인 작업을 중단하지 않는다.
- 모델 및 증거 폴더는 기존 로컬 저장장치의 절대 경로로 지정한다. 증거는 소스 체크아웃 외부의 새 폴더에 기록한다.

## 2. 소스 CPU smoke (512×512, 1 step, 1장)

GitHub에서 전달받은 **검증 대상 정확한 40자리 후보 SHA**로 별도 깨끗한 Git 체크아웃을 준비한다. 아래 PowerShell 예시는 경로와 SHA를 사용자가 실제 값으로 바꿔야 한다. 실제 후보 EXE 다운로드 명령이 아니다.

    git clone --branch feature/local-ai-generation https://github.com/sebia1993/nearnights.git NearNights-C-QA
    Set-Location NearNights-C-QA
    $ExpectedSha = 'REPLACE_WITH_FULL_CANDIDATE_SHA'
    git checkout --detach $ExpectedSha
    if ($LASTEXITCODE -ne 0) { throw 'Candidate checkout failed' }
    if ((git rev-parse HEAD) -ne $ExpectedSha) { throw 'Wrong candidate SHA' }
    if (git status --porcelain) { throw 'Checkout not clean' }
    py -3.12 -m venv .venv
    .\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements-local-ai.txt

실제 모델의 라이선스를 검토하여 동의한 경우에만 아래 명령에 --accept-model-license를 포함한다. --model-root는 모델을 별도 폴더에 두었을 때만 사용한다. 런타임 기본 checkpoints 폴더를 사용할 경우 이 인자를 제거한다.

    $RuntimeRoot = 'C:\AI\ComfyUI_windows_portable'
    $ModelRoot = 'E:\AI_Models\SDXL'
    $EvidenceRoot = 'C:\NearNights-QA-Evidence'
    New-Item -ItemType Directory -Force -Path $EvidenceRoot | Out-Null
    .\.venv\Scripts\python.exe -m studio.local_ai.cpu_smoke --source-sha $ExpectedSha --runtime-root $RuntimeRoot --model-root $ModelRoot --evidence-dir $EvidenceRoot --port 8189 --timeout 3600 --accept-model-license

이 CLI는 공식 SDXL Base 1.0 참조 해시 및 크기 검증, 명시적 동의, 관리형 CPU 프로필, 빈 전용 ledger, loopback API, 고정 seed 0 및 PNG 실제 디코딩을 사용한다. 소스 SHA 및 Git 상태를 전후 확인한다. Git 자체 관찰은 서명된 빌드 증명이나 오프라인 검증이 아니다. 실패·타임아웃에서 상태가 불확실하면 자동 재제출 또는 강제 종료하지 않는다. 기존 작업 DB는 사용하지 않는다.

## 3. 사용자 제출 증거

- 성공한 실행이 출력한 cpu-smoke.json 경로. 해당 run 폴더의 JSON, 실제 PNG, 이미지 manifest, jobs.db 보존. JSON에는 실제 모델 해시/참조 revision, 관측 런타임, 소스 SHA/OS 및 Python 정보, 이미지 SHA와 해상도, 관측 시간 포함.
- 실패 또는 타임아웃 시 오류 문구, 실행 폴더 및 관련 로그 보존. 엔진이 남아 있는 경우 사용자 확인 없이 강제 종료하거나 다시 제출하지 않는다.
- 모델 파일 자체, 개인정보, 전체 로컬 경로, 계정명 및 다른 작업의 프롬프트가 공개 저장소에 노출되지 않도록 전달 전 검토한다.
- 실제 설치 release/commit, Python/PyTorch 버전과 backend, Windows 11 OS 빌드, GPU/드라이버/VRAM, 실제 peak RAM/VRAM 등 아직 자동 수집하지 못한 항목은 별도 수동 관측 증거로 남긴다.

## 4. 사용자 검증 체크리스트 (미실행)

| 항목 | 필요 증거 | 현재 상태 |
|---|---|---|
| CPU smoke 512px/1 step | 정확한 후보 SHA, JSON, 모델 해시, 실제 PNG | 사용자 검증 대기 |
| Windows 11 x64 RTX 1024px/20 steps | 모델 및 설치 버전, GPU/드라이버, PNG/manifest, 실행 결과 | 사용자 검증 대기 |
| 4장 순차 생성/seed 및 재시도 | 작업별 상태, seed, PNG/manifest, 작업 DB | 사용자 검증 대기 |
| 네트워크 차단 후 로컬 생성 | 외부 네트워크 차단 조건 및 실제 생성 결과(loopback 유지) | 사용자 검증 대기 |
| 외장 HDD/SSD 실제 모델 로딩·분리/재연결 | 안전한 테스트 결과 및 데이터 보존 여부 | 사용자 검증 대기 |
| QA EXE 기동·기존 Blender 모드 | 실제 EXE 파일 SHA256, 정확한 후보 SHA, Windows 빌드, 기동 결과 | QA 후보 미제작 |

GPU 또는 오프라인 검증을 CPU smoke/CI로 대체하지 않는다. 실제 검증이 없는 상태의 배포는 정책상 허용되는 QA 후보까지만 가능하며, 정식 지원/릴리스로 표시하지 않는다.
