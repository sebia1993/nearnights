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
| QA EXE 기동·기존 Blender 모드 | 실제 EXE 파일 SHA256, 정확한 후보 SHA, Windows 빌드, 기동 결과 | 호스팅 빌드·기동 성공, 공개 다운로드 미제공 |

GPU 또는 오프라인 검증을 CPU smoke/CI로 대체하지 않는다. 실제 검증이 없는 상태의 배포는 정책상 허용되는 QA 후보까지만 가능하며, 정식 지원/릴리스로 표시하지 않는다.


## 5. 개발자용 Windows x64 QA 빌드 (배포 전 검증)

이 절차는 **앱 단일 EXE 제작과 호스팅 CI의 실행 검증** 전용이다. 실제 RTX/CPU/오프라인/사용자 PC 검증 또는 배포 승인과는 다르다. 배포 파일이나 다운로드 링크가 아직 없는 상태에서 사용자에게 빌드를 요구하지 않는다.

깨끗한 정확한 후보 SHA의 Windows AMD64 호스팅 개발 환경에서만 보안 수정 후보 빌드 도구를 준비하고 소스 밖 기존 디렉터리를 지정한다. 기존 Python 3.12는 다운로드 검증용 부트스트랩으로만 사용한다. Astral Python Build Standalone 20261201 (CPython 3.12.16 x64, OpenSSL 3.5.10, SQLite 3.54.1, Tcl 8.6.15 기대값)은 정확한 공개 아카이브 크기·SHA-256 확인 후 별도 디렉터리에서 실행한다. 공식 CPython Windows installer가 아닌 제3자 빌드 후보이며 실제 호스팅 검증과 포함 native notice 검토 전에는 배포 적합성을 주장하지 않는다. 이전 런타임으로 자동 전환하지 않는다. 최초 호스팅 관측은 PyInstaller 6.11.1이었으며, 현재 고정 빌드 요구사항은 PyInstaller 6.22.1 / Pillow 13.0.0 / websockets 16.0이다. 정확한 최종 후보의 보안·라이선스 검토 및 빌드는 별도 필요하다. 실제 엔진 및 물리 Windows 11 호환성은 미확정이다. 직접 의존성 핀은 전체 전이 의존성/라이선스 검증을 대신하지 않는다.

    $QaPython = python -m studio.local_ai.qa_toolchain --output-parent $EvidenceRoot
    if ($LASTEXITCODE -ne 0) { throw 'QA toolchain preparation failed' }
    & $QaPython -m pip install --only-binary=:all: -r requirements-local-ai-build.txt
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
    & $QaPython -m unittest discover -s tests -v
    if ($LASTEXITCODE -ne 0) { throw 'Regression failed' }
    & $QaPython -m studio --smoke-local-ai-resources
    if ($LASTEXITCODE -ne 0) { throw 'Resource smoke failed' }
    .\scripts\build-local-ai.ps1 -SourceSha $ExpectedSha -OutputParent $EvidenceRoot -PythonExe $QaPython

새 빌드 폴더의 dist에 NearNightsStudio-LocalAI.exe, CANDIDATE_SHA.txt, SHA256SUMS.txt, QA_BUILD.json이 생성된다. 실제 Windows PE32+ AMD64 헤더 및 파일 SHA256/크기를 관측하고 Git 상태를 전후 확인한다. 모델 파일, ComfyUI, PyTorch, Blender 실행 파일은 명시적 데이터 리소스에 포함하지 않는다. 원래 Blender 스크립트와 고정 SDXL JSON/런타임 잠금 참조 파일만 앱 리소스로 포함한다.

CI의 QA 빌드는 전체 회귀 성공 후 명시적 후보 빌드 마커가 붙은 C 커밋 또는 C 수동 실행에서만 수행한다. 패키지 리소스 smoke와 GUI 시작 smoke는 외부 엔진에 접속하지 않는다. 공개 저장소 및 원본에 명시 라이선스가 없는 점과 C 재배포 조건을 별도 확인하기 전에는 EXE 아티팩트 업로드, GitHub Release 게시, 직접 링크 안내 또는 이메일 발송을 하지 않는다. 실제 모델 및 RTX/오프라인/Blender 렌더는 별도 게이트다.


## 6. 호스팅 QA 빌드 결과 (2026-11-30)

[CI 46329703911](https://github.com/sebia1993/nearnights/actions/runs/46329703911)에서 소스 `c91c19de17171e40bf78997d7ba5bad073269659`의 전체 194개 테스트, Windows x64 EXE 빌드, 패키징 리소스/GUI 기동, 실행 전후 파일 SHA-256 검사가 성공했다. **실제 배포 파일은 업로드하지 않았으며 다운로드 가능한 후보는 없다.** 현재 EXE 사용 검증을 시작할 필요는 없다. 향후 권한/정책에 맞는 정확한 QA 후보 파일과 해시를 전달한 뒤 본 체크리스트를 수행한다. 상세: [호환성 기록](LOCAL_AI_COMPATIBILITY.md).


## 7. CPU smoke 결과 파일 대조 (읽기 전용)
실제 CPU smoke 실행 후 출력된 run 폴더와 해당 실행에 사용한 정확한 후보 SHA를 지정한다. 이 도구는 엔진을 시작하지 않고 파일을 변경하지 않는다.

    .\.venv\Scripts\python.exe -m studio.local_ai.smoke_review --run-dir $RunDir --source-sha $ExpectedSha

`files_consistent_only`는 cpu-smoke.json, 해당 작업의 manifest.json, image.png의 식별자·설정·관측값·SHA-256·PNG 해상도가 일치한다는 의미다. 보고서 진위, 실제 모델 로딩/추론, DB 및 로그 일치, GPU/오프라인 검증이나 릴리스 성공 증명이 아니다. 원본 DB와 로그를 함께 보존하고 사용자가 실제 실행 결과를 별도로 확인한다. 실패 시 증거 파일을 임의 수정하거나 재생성하지 말고 원본을 보존한다.


## 8. RTX 사용자 검증용 소스 CLI (1024×1024, 20 steps, 1장)

실제 검증 후보의 정확한 SHA 및 위 사전 준비를 사용한다. 모델 사용권에 동의한 경우에만 실행한다. RTX 프로필은 CPU와 별도의 새 실행 폴더/DB를 사용한다.

    .\.venv\Scripts\python.exe -m studio.local_ai.cpu_smoke --rtx --source-sha $ExpectedSha --runtime-root $RuntimeRoot --model-root $ModelRoot --evidence-dir $EvidenceRoot --port 8189 --timeout 3600 --accept-model-license

보고된 NVIDIA RTX CUDA 장치가 없으면 작업 등록 전 실패한다. 성공 시 rtx-smoke.json, 실제 PNG, manifest 및 jobs.db를 보존한다. GPU/오프라인 검증 플래그는 자동 통과 처리하지 않는다. 실제 Windows 11/RTX, 드라이버, GPU 사용률 및 peak RAM/VRAM, 실행 중 네트워크 차단 조건은 사용자가 별도로 확인한다. 오프라인 검증을 위해 OS 네트워크 설정을 자동 변경하지 않는다. CPU 증거 대조 도구는 RTX 보고서에 적용하지 않는다. 실제 실행 및 최종 QA 후보 연결은 아직 검증 대기다.


## 9. RTX smoke 결과 파일 대조 (읽기 전용)

RTX 실행의 run 폴더와 정확한 소스 SHA를 지정한다. CPU 검증과 달리 명시적으로 --rtx를 사용한다.

    .\.venv\Scripts\python.exe -m studio.local_ai.smoke_review --rtx --run-dir $RunDir --source-sha $ExpectedSha

rtx-smoke.json, manifest 및 실제 PNG의 SHA-256, 1024×1024 해상도, 20 steps, 보고된 NVIDIA RTX CUDA 장치 등의 일치를 검사한다. 파일 일치 결과는 실제 장치 사용, 모델 로딩, 실제 추론, 오프라인, 릴리즈 통과를 의미하지 않는다. 원본 DB와 로그 및 수동 검증 증거를 별도로 보존한다.


## 10. 공식 검사 이력 작업 재시도
실패/취소된 작업을 선택하여 기존 재시도 버튼을 누르면 원 작업의 프롬프트, 모델 ID, 설정과 seed를 유지하고 새 작업 ID를 발급한다. 공식 검사 관측값이 있는 원 작업은 관리형 모드에서 미완료 작업이 없는 상태로 모델 파일 및 런타임을 다시 검사한 뒤 새 작업의 DB에 관측값을 원자적으로 저장한다. 검사 실패 시 자동으로 일반 재시도로 전환하지 않는다. 원래 검사 이력이 없는 작업은 기존 일반 재시도 경로를 유지하며 검증 성공으로 표시하지 않는다. 재시도는 새 작업의 실제 모델 로딩을 증명하지 않는다.


## 11. 공식 검사 후 다중 이미지 등록
관리형 모드에서 미완료 작업 없이 SDXL 모델과 사용권을 확인하고 수량(1~100)을 설정한 뒤 '공식 검사 후 등록'을 누른다. 2장 이상은 배치 등록 직전 파일 해시 및 런타임 관측값을 한 번 수집하고 전체 작업과 함께 원자적으로 저장한다. 각 작업의 batch ID, 순번, 고유 job/client ID와 증가 seed가 유지되며 각 manifest에 before_batch_enqueue 관측값이 연결된다. 이는 배치 등록 시점의 공통 관측값이지 이미지별 재검사 또는 실제 로딩/추론 증거가 아니다. 검사 실패/DB 기록 실패 시 부분 배치나 일반 작업으로 자동 등록되지 않는다. 검증 이력이 있는 실패/취소 작업은 새 단일 작업 검사를 수행하여 재시도한다. 사용자 실제 4장 순차 생성 및 외장 모델 로딩 시험은 별도 수행한다.


## 12. CPU/RTX smoke DB 교차 대조 (선택적 추가 검사)
실제 smoke 실행이 정상 종료되고 해당 run 폴더의 원래 jobs.db가 닫힌 뒤 실행한다. 제출 증거 검토에는 기존 파일 검사에 --ledger를 추가한다. CPU 예시:

    .\.venv\Scripts\python.exe -m studio.local_ai.smoke_review --run-dir $RunDir --source-sha $ExpectedSha --ledger

RTX는 위 명령에 --rtx를 추가한다. 검사 결과 ledger_consistent=true는 단일 completed 작업, batch/job/prompt ID, 생성 시각, 설정, 관측값, 출력 경로의 상대 식별자, SQLite quick_check가 기존 검사 manifest와 맞는다는 뜻이다. 실제 추론/장치/네트워크/모델 로딩 증명은 아니며 files_consistent_only와 기존 false 검증 플래그를 유지한다. DB 원본을 SQLite로 열지 않고 제한 크기의 임시 복사본을 읽기 전용으로 검사한다. 폴더 이동 시 이전 드라이브 문자는 강제하지 않는다. WAL/SHM/journal이 남아 있거나 파일 검사 실패 시 원본과 보조 파일을 삭제하지 말고 전체 run을 보존하여 검토한다. 사용자 실제 실행 증거는 별도로 필요하다.


## QA EXE 소스 식별 확인 (새 후보부터)

Windows PowerShell에서 후보 파일 및 CI 기록의 정확한 40자리 SHA를 사용한다. 예시 경로/값은 실제 후보 정보로 바꾼다. 

```powershell
$sha = '실제 후보의 40자리 소스 SHA'
$p = Start-Process -FilePath '.\NearNightsStudio-LocalAI.exe' -ArgumentList @('--smoke-local-ai-resources','--expected-source-sha',$sha) -Wait -PassThru
$p.ExitCode
Get-FileHash -LiteralPath '.\NearNightsStudio-LocalAI.exe' -Algorithm SHA256
```

종료코드 0 및 배포 기록의 EXE SHA-256 일치를 각각 확인한다. 이 식별값은 빌드에 포함된 자체 선언으로 서명된 증명이 아니며 실제 GPU/CPU 추론, 오프라인, 모델 로딩 또는 배포 권한을 인증하지 않는다. 기존 호스팅 EXE에는 새 식별 기능이 없으며 현재 다운로드 가능한 후보는 없다.


## 작업 ID 충돌 또는 unknown 상태 안내

POST 응답 또는 복구 중 다른 로컬 작업에 이미 연결된 Prompt ID가 관측되면 unknown으로 유지한다. 기존 완료 작업·원본 이미지·DB는 보존하며, 충돌한 작업의 삭제·완료·재시도 및 다음 작업 실행을 차단한다. ComfyUI의 작업 큐와 이력을 확인하고 로그/DB를 보존한다. 자동 재전송, DB 직접 수정, 전체 큐 삭제 또는 공유 서버 interrupt를 하지 않는다. 유일하고 일치하는 엔진 증거가 확보되면 정상 복구를 시도한다. 증거가 사라진 경우 unknown 상태만으로 취소/실패가 확정되지 않으므로 사용자 확인 및 안전한 복구 절차가 필요하다.


## 13. 최신 호스팅 후보 관측 및 실제 사용자 시험 준비
[CI 46450750336](https://github.com/sebia1993/nearnights/actions/runs/46450750336)에서 `344fd5bf7afa590fcdeb0e42d299ebb70b79a2eb` 소스의 전체 294개 회귀 및 x64 EXE 리소스/GUI 기동/잘못된 SHA 종료코드 3/실행 전후 해시 확인을 모두 통과했다. 해당 호스팅 EXE는 20,531,429 bytes, SHA-256 `c6d1d50d6dd2426e3f42d40fb2344d5d7e811a025d6a7fa5e223186f2eaa1d5c`였으나 업로드하지 않았으므로 다운로드하거나 사용자 검증할 파일이 아니다. 실제 전달 후보의 SHA와 해시를 다시 확인해야 한다. 관리자 권한 실행을 피한다. 보안 및 재배포 검토 미완료.

실제 사용자 환경에서 시험 시 위 CPU/RTX CLI 및 파일 대조 방법을 각각 적용하고, 별도의 테스트 폴더/전용 인스턴스만 사용한다.
- 4장: 1024px/20 steps 등 선택한 설정과 고정 시작 seed를 기록, 4개 고유 job ID 및 증가 seed, 한 번에 한 이미지 처리, PNG/manifest/DB 일치 확인. 동일 seed 재실행은 이미지 비교용이며 bitwise 동일성을 요구하지 않는다.
- 취소/재시작: 전용 테스트 큐에서 대기 취소, 실행 중 취소 요청, 안전한 종료/재접속 및 작업 상태 대조. 관리형 선택 작업 취소는 검토된 v0.46.0 소스와 소유권 확인 경로만 지원하며 실제 장비 시험 전 성공으로 기입하지 않는다. 공유 서버/타인 작업은 강제 종료하지 않는다.
- 오프라인: 런타임/모델을 공식 출처에서 미리 준비한 뒤 외부 네트워크만 차단하고 loopback 유지. 실제 생성, 파일 저장, 시간대와 외부 네트워크 차단 방법을 기록하고 복구한다. 앱에서 네트워크 설정을 변경하지 않는다.
- 외장 저장장치: 테스트 전 데이터 백업. 작업과 런타임을 정상 종료하고 파일 핸들이 닫힌 후 안전 제거/재연결, 드라이브 문자가 변경되면 설정을 재확인한다. 누락 시 자동 경로 생성/기존 파일 덮어쓰기 없이 실패하는지와 정상 재연결 후 모델 로딩/생성을 별도 기록한다. 실제 쓰기 중 물리 분리는 데이터 손상 위험이 있으므로 하지 않는다.
- 제출: 해당 run 전체의 JSON, PNG, manifest, jobs.db 및 종료 후 보조 파일, 로그, 실제 장치/드라이버/VRAM, 모델 SHA 및 공식 runtime release/commit, OS 빌드, 성능 관측. 원본은 보존하고 개인정보가 없는 사본을 전달한다. 실패·미실행·통과를 구분한다. 현재 다운로드 후보가 없으므로 이 절차는 시험 준비용이다.

### 관리형 실행 중 취소 — QA 소스 후보
공식 ComfyUI v0.46.0의 검토된 소스와 실행 프로세스/127.0.0.1 포트 PID가 모두 일치하는 직접 소유 관리형 인스턴스에서만 실행 중 단일 작업 취소 요청을 시도합니다. 공유 서버, 버전/소스 불일치, 런처 래퍼로 PID 확인이 안 되는 경우에는 종전처럼 완료 이력을 기다립니다. 응답이 왔다고 즉시 취소 완료로 표시하지 않습니다. 실제 검증 시 취소 요청 후 작업 상태와 서버 history, 다른 작업이 영향받지 않았는지, 후속 작업 및 원본 출력/DB가 보존되는지를 기록하십시오. 이 경로는 현재 실제 ComfyUI/물리 Windows 11에서 미검증이며 런타임 지원 확정이 아닙니다. 글로벌 interrupt나 강제 종료를 사용하지 않습니다.

### 불확실 작업 재확인
작업 목록에서 unknown 작업을 선택하면 원인별 안내와 '불확실 작업 재확인' 버튼이 표시됩니다. 기존 ComfyUI 서버의 연결/큐/이력 및 원래 저장 경로를 복구한 후 해당 버튼을 사용합니다. 기존 작업에 대한 정상 증거가 확인되면 상태를 복구하며, 새 이미지 생성 요청을 보내지 않습니다. 취소 요청의 최종 이력이 없거나 서버에서 작업이 사라진 경우에는 unknown 상태로 유지합니다. DB 삭제, 강제 상태 변경, 자동 재전송, 공유 엔진 종료는 하지 마세요. 복구가 불가능하면 작업 ID, 로그, 기존 엔진 상태와 증거를 보존하여 별도 검토하세요.


### 일반 생성 작업의 런타임 관측
일반 생성 및 재시도는 작업 등록 전 엔진의 런타임 자체 보고를 수집합니다. 배치에서는 한 시점의 공통 관측값을 저장합니다. 모델 해시를 공식 검사하지 않은 작업의 model.status는 not_verified이고 해시, 크기, 리비전, 라이선스는 null로 기록됩니다. 공식 파일명과 같아도 실제 엔진 로딩이나 사용권 증거가 아닙니다. 공식 검사 후 등록은 별도 경로를 사용하며, 기존 공식 검사 작업의 재시도에서는 새 검사 없이 일반 등록으로 전환하지 않습니다. 런타임 관측에 실패하면 연결/실행 프로필을 확인하고 직접 재등록하세요. 기존 이미지/작업 이력은 변경하지 않습니다.

### CPU/RTX 검증 증거 — 썸네일 필수 대조
사용자 검증 결과를 보낼 때 각 작업의 image.png, thumbnail.png, manifest.json, smoke JSON, jobs.db, 로그를 함께 보존합니다. 기존 CPU/RTX 증거 리뷰 명령은 원본과 썸네일의 PNG 구조 및 실제 디코딩, 320×320 썸네일 크기와 manifest.thumbnail_sha256 일치를 검사합니다. 누락·변조·잘못된 크기·PNG 뒤 추가 데이터는 거부합니다. 검토 결과의 thumbnail_sha256은 파일 대조 증거일 뿐 실제 추론 또는 오프라인 검증이 아닙니다. 기존 files_consistent_only 상태 및 실제 검증 플래그는 유지됩니다. 현재 QA EXE 다운로드는 제공되지 않습니다.

### 4장 배치 증거 검토 (격리 QA 테스트 전용)
별도 테스트용 데이터/출력 폴더에서 작업이 정확히 4개만 존재하도록 준비하고 공식 검사 후 등록을 사용합니다. 1024×1024, 20 steps, CFG 7, 시작 seed 42 등 지정된 고정값으로 4장을 생성하고 앱과 엔진을 정상 종료합니다. 기존 운영 jobs.db를 삭제하거나 덮어쓰지 마세요. 앱이 닫힌 상태의 jobs.db가 있는 테스트 폴더와 4개 job 폴더가 있는 출력 루트를 지정합니다. WAL/SHM/journal이 남아 있으면 원본을 보존하고 정상 종료 상태를 확인하세요.

    .\.venv\Scripts\python.exe -m studio.local_ai.batch_review --ledger-dir $LedgerDir --output-root $OutputRoot --first-seed 42

출력 JSON의 `batch_files_consistent_only`는 정확히 네 개 completed 원작업, 증가 seed, 동일 배치 설정/공식 파일 관측, manifest/PNG/썸네일 해시와 실제 디코딩의 일치만 의미합니다. 실제 엔진 직렬 실행·RTX/CPU 추론·오프라인·후보 SHA·릴리스 검증 증거는 별도로 제출합니다. 출력 JSON과 원래 작업 DB, 로그, 각 이미지/manifest/썸네일을 보존하며 원본을 변경하지 않습니다. 현재 다운로드 가능한 QA EXE가 없으므로 실제 사용자 검증은 아직 대기입니다.

### 닫힌 CPU/RTX 작업 DB 검토 보강
검토 도구는 manifest와 DB JSON의 데이터 타입까지 대조하고 비유한 숫자를 거부하며 검사 직후 DB의 닫힌 스냅샷을 다시 확인합니다. 검토 중 DB 변경 또는 보조 파일이 생기면 성공으로 처리하지 않습니다. 원본과 로그를 보존하고 정상 종료한 테스트 폴더에서 다시 검사합니다. 이는 파일 일치 검사이며 실제 생성 검증은 별도입니다.


### GUI 시험 데이터 격리 (개발자 QA 파일 전달 후에만)
실제 다운로드 가능한 후보가 생긴 후, 기존 NearNights 앱과 테스트 인스턴스를 모두 정상 종료한 상태에서 PowerShell의 자식 프로세스 환경만 분리합니다. 아래는 예시이며 QA 전용으로 새 빈 폴더를 사용하고 실제 후보 경로/SHA를 대조하세요. 운영 jobs.db를 이동하거나 삭제하지 않습니다. 기존 Blender 설정도 해당 프로세스에서는 새 사용자 설정으로 초기화될 수 있습니다.

```powershell
$qa = Join-Path $env:TEMP ('NearNights-QA-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $qa | Out-Null
$oldLocal = $env:LOCALAPPDATA
try {
    $env:LOCALAPPDATA = $qa
    Start-Process -FilePath '.\\NearNightsStudio-LocalAI.exe' -Wait
} finally {
    $env:LOCALAPPDATA = $oldLocal
}
$LedgerDir = Join-Path $qa 'NearNights\\LocalAI'
```
별도로 새 로컬 출력 폴더와 사용하지 않는 loopback 포트를 선택합니다. $LedgerDir 아래 설정/DB/로그를 보존하며, 4장 시험 후 기존 batch_review 명령을 실행합니다. 실제 GUI·장치 및 EXE 동작은 미검증. 현재 공개 다운로드 가능한 QA EXE 없음.

### 관리형 엔진 진단 로그 (R05)
관리형 실행은 `%LOCALAPPDATA%/NearNights/LocalAI/logs/runtime-events.log`에 UTC 시각, 실행 ID, 고정 이벤트(starting/ready/start_failed/process_exited/startup_timeout/device_mismatch/ownership_lost/stopped/stop_failed)만 기록합니다. 원시 ComfyUI stdout/stderr에는 프롬프트·경로가 포함될 수 있어 앱에서는 저장하지 않습니다. 파일은 최대 16 KiB로 제한하며 한도 도달 시 현재 파일을 비우고 새 이벤트부터 보존합니다. 동시 기록은 잠금으로 직렬화하고 기록 실패는 작업 DB/이미지·소유 프로세스 정리를 변경하지 않습니다. 기존 comfyui-*.log는 사용자 증거일 수 있어 자동 삭제하지 않으므로 과거 버전의 로그는 직접 보존·정리하세요. 문제가 발생하면 회전 전에 진단 파일과 작업 DB/오류 화면을 별도 보존하고, 상세 엔진 오류는 사용자가 직접 실행한 공식 ComfyUI 콘솔에서 확인한 뒤 민감 정보 제거 사본만 제출하세요.


### 불확실 작업 보존 종료 (G06)
큐/이력의 증거가 없어 unknown이 남으면 일반 종료는 계속 차단됩니다. Local AI 연결 종료 또는 앱 닫기에서 **불확실 작업 보존 종료**를 명시적으로 선택할 수 있습니다(unknown 한 건과 로컬 대기/완료 작업만 존재하는 경우). 먼저 기존 엔진 큐/이력을 재확인하고 가능한 증거를 보존하세요. 동의하면 앱 소유 관리형 프로세스만 정지하며 메모리 이력이 소실될 수 있습니다. 공유 서버에는 종료 명령을 보내지 않습니다. DB와 원본, 취소 요청, 대기 작업을 그대로 보존하고 워커 종료 및 lease 해제를 확인한 뒤 창을 닫습니다. 다시 연결할 때 동일 설정/저장 위치를 사용하세요. unknown 작업부터 기존 증거를 대조하고, 증거가 없으면 계속 unknown으로 남으며 후속 생성과 동일 작업 재시도는 차단됩니다. 보존 종료는 실제 취소/실패/완료 판정 또는 증거 소실 상태에서의 큐 재개가 아닙니다(Q04/Q05 별도 잔여). 실제 엔진 및 사용자 환경은 U06에서 검증합니다.


### 관리형 엔진에서 미확인 작업 보존 후 대기 큐 재개 (Q05 후보)
먼저 기존 작업 재확인 및 엔진 로그/큐/이력/원본 파일을 보존하세요. 결과를 찾을 수 없는 작업을 선택하고 **미확인 보존·큐 재개**를 명시적으로 선택합니다. 앱 소유 관리형 엔진, 현재 unknown 한 건, 빈 엔진 큐, 충돌 없는 증거 부재 및 동일 DB/설정이 확인될 때만 엔진을 정지·재시작합니다. 새로운 엔진의 큐/이력과 소유권 확인이 완료된 뒤 기존 DB에 별도 보존 기록을 저장합니다. 원래 작업은 성공·실패·취소로 변경하지 않으며, UI에는 미확인 보존으로 표시하고 해당 작업 재시도는 금지합니다. 기존 대기 작업만 새로운 작업 ID로 처리합니다. 공유 엔진, 확인 가능한 기존 작업 이력, 활성 작업, 재시작/저장 실패는 계속 차단하며 원래 unknown을 유지합니다. 실제 엔진 재시작/저장장치 시험 U06은 사용자 검증 대기이며 Windows 통합 및 QA 후보 다운로드도 아직 미확정입니다.

### D10 — 업데이트 전 백업 및 수동 롤백 (QA 격리 우선)

- 첫 C QA는 앞서 안내한 별도 LOCALAPPDATA와 별도 출력 폴더를 사용한다. 기존 A/B 설치 파일과 실제 작업 데이터를 C 후보로 열거나 변경하지 않는다.
- 백업은 로컬 대기/전송/실행/미확인 작업이 모두 없는 때만 수행한다. 기존 앱을 정상 종료하고 워커/DB 핸들이 해제됐는지 확인한다. 앱 소유 관리형 엔진만 정상 종료하며 공유 엔진은 종료하지 않는다. 작업 결과가 미확인이면 DB 복원이나 재시작으로 덮지 않는다.
- `%LOCALAPPDATA%\NearNights` 전체(설정, DB, 로그 포함)를 별도 새 로컬 폴더로 복사하고 기존 출력 경로의 이미지/manifest/thumbnail도 별도 보존한다. 실제 사용자 경로는 비공개 유지한다. `jobs.db-wal`, `jobs.db-shm`, `jobs.db-journal`이 남아 있으면 삭제하거나 DB 본체만 복사하지 말고 중단하여 정상 종료 및 SQLite 복구 여부를 확인한다. 복사본의 파일 수/크기/해시를 원본과 대조한다. 이전 앱의 실행 파일·버전·SHA도 함께 기록한다.
- 롤백이 필요하면 현재 앱과 소유 작업을 다시 안전하게 끝내고 현재 데이터/출력물을 별도 이름으로 보존한다. 엔진에 업데이트 이후 제출한 작업이 남거나 불확실하면 롤백하지 않는다. 사전 백업 복사본만 원래 데이터 위치에 복원하고 당시의 실행 파일을 사용한다. 현재 DB를 이전 버전으로 바로 열지 않는다. 이전 버전은 `job_retirements`의 미확인 보존 상태를 해석하지 못할 수 있다. 호환성이 입증되지 않은 구버전과 C DB는 격리한다.
- 바인딩된 런타임/모델/출력 경로 및 폴더 식별자가 달라졌으면 자동 재바인딩이나 DB 수정을 하지 않는다. 원본과 새 생성 파일을 삭제·덮어쓰지 않고 별도 보존한다. 복원 후 저장된 ID/seed/상태/출력 경로와 설정이 사전 백업과 일치하는지 확인하고 작업이 자동 제출되지 않는지 확인한다. 이상 시 즉시 종료하고 복원 전 보존본을 유지한다.
- 개발자 검증은 기존 JobStore 테스트의 종료된 WAL DB 복사/복원 및 무결성 검사로 진행한다. 실제 Windows/사용자 설정/EXE 교체 및 물리 저장장치 시험은 별도이며 이 절차만으로 검증 완료를 의미하지 않는다.
