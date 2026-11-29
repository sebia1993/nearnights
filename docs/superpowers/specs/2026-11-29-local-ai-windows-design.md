# NearNights C안 — Windows 11 로컬 AI 이미지 생성 설계서 (승인 검토용)

작업 ID NN-C-003. 2026-11-29 KST.
사용자 선택: C안(로컬 이미지 생성), 별도 브랜치, Windows 11 PC 전용. 제품 구현 전 설계 승인 대기.
저장소 sebia1993/nearnights, 브랜치 feature/local-ai-generation, 기준 SHA 239f9d9a717ddf816271b3a10c48168a8deb0ba8.
B 기준 CI https://github.com/sebia1993/nearnights/actions/runs/46166317577 성공. A 브랜치 feature/blender-prompt-generation의 개발 중인 코드는 포함하지 않는다. 향후 통합은 별도 승인. main, 원본 저장소, 기존 A/B 브랜치, v0.1.0 릴리즈 및 기존 자동화 변경 금지.

## 목적
사용자는 자연어 프롬프트를 입력해 ComfyUI 노드 편집 없이 실제 AI 이미지를 로컬에서 생성, 확인, 보관한다. 기존 Blender 수동 생성 기능 유지. 초기 설치/모델 취득 이후 오프라인 동작; 유료 API, 클라우드 fallback, 임의 코드/노드 실행, 자동 프롬프트 외부 전송 금지. 스톡 판매 적합성/상업적 이용은 모델 및 판매처별 별도 검토.

## 대안
A안 Blender 자연어 파라미터 생성: 기존 별도 개발 중, 임의 주제 한계.
B안 클라우드 생성 API: 인터넷/비용 필요.
C안 선택: ComfyUI 로컬 이미지 생성. 기존 설치 연결과 독립 런타임 제어를 함께 지원하되, 자체 PyTorch/모델 번들링은 의존성·용량·라이선스·GPU 호환 부담 때문에 제외. 기본은 사용자 설치 Portable/Manual 런타임 선택, 연결 마법사와 공식 설치 안내; 다운로드/설치는 명시적 사용자 조작. 실행/정지 관리는 앱이 직접 실행한 전용 인스턴스만. 내장된 검증된 템플릿만 사용, 외부/커스텀 노드 없음.

## 설계 기준 (제안)
- Windows 11 x64, 앱 Python 3.12/Tkinter/PyInstaller. ComfyUI의 Python/PyTorch는 별도 환경; Windows ARM64/macOS/Linux는 신규 C 기능의 지원 범위 외. 기존 B 기능 회귀 테스트 유지. 소스 설치 경로와 동봉 EXE 모두 지원.
- 첫 구현: SDXL base safetensors 단일 체크포인트와 core nodes. SDXL 호환 모델은 모델 라이선스/검증 확인 후 사용. SD 1.5 경량 프로필은 후속 호환성 검증 후보, FLUX.1 Schnell은 별도 템플릿과 모델/인코더/VAE 확인 뒤 확장. SDXL/FLUX 템플릿, 메모리 요구 및 CFG를 섞지 않는다. FLUX는 MVP 필수 출시조건이 아니라 후속 검증 범위로 분리. 모델 무단 번들링 금지.
- 공식 ComfyUI Windows Portable은 NVIDIA/AMD/Intel 패키지를 구분; 실제 지원 GPU/드라이버/버전에 따라 선택. NVIDIA RTX CUDA 우선 검증, CPU 실제 생성은 저성능 경로 검증용. AMD ROCm/Intel/4GB 구형 GPU는 실제 환경 확인 전 지원 보장 금지. RAM/VRAM 추천치는 목표이며 최소 지원 보증 아님. GPU 실패 시 명시적으로 안내하고 사용자 선택으로만 CPU 전환. 자동 대량 생성 중단.
- 기본 1024x1024, SDXL 1장, 20 steps, CFG 7, euler, normal, seed unsigned 64-bit; UI preset 512x512 (저메모리/테스트), 1024x1024, 1216x832, 832x1216, 1344x768, 768x1344, 직접 입력은 64의 배수, 512~1536 각 변, 전체 픽셀 2,359,296 이하. 1~100장 직렬 (서버 batch_size=1), 각 이미지 seed 증가 또는 난수(실제 값 기록); seed overflow 사전 차단. Steps 1~50, CFG 1~15; 모델별 검증된 sampler/scheduler. 원문 한국어/영어 모두 입력 가능, 실제 영어 프롬프트 권장; 임의 자동 번역 없음, 사용자가 편집한 전달 텍스트 별도 보존. 한국어 이해 품질 보장하지 않음.
- 첫 실행 마법사: ComfyUI 설치 폴더와 로컬 전용 포트, 실행 프로필(지원 GPU 또는 CPU), 출력 경로 지정. 기본 127.0.0.1:8188 연결, 다른 서비스/포트 충돌은 오류. 사용자 제공 기존 ComfyUI 서버는 loopback 주소만 허용; 관리형 인스턴스는 전용 loopback 포트를 사용. HTTP/WS 로컬만 허용, 프록시/redirect 차단, URL 사용자정보 금지. 관리형 인스턴스만 종료·interrupt 허용; 공유 서버에서는 앱 소유 queued prompt_id만 삭제, 실행 중 취소 요청은 완료까지 기다리고 결과를 취소 처리하거나 서버 UI 안내. 외부 LAN/cloud 서버, 커스텀 노드 자동설치 금지. 관리형 프로세스 실행은 고정 Python executable/ComfyUI main.py argument list, shell=False, 절대경로/존재 확인; 사용자 선택 폴더만. 인스턴스 시작 전 health/identity/port 확인, timeouts, 소유 프로세스만 종료. 설치/업데이트는 승인된 버전으로 고정(개발 단계 실제 검증 뒤 runtime.lock.json에 exact upstream release/commit, Python/Torch/backend와 모델 파일명/해시 기록).
- API: GET /system_stats, /object_info, /queue, /history/{prompt_id}; POST /prompt, /queue(삭제는 소유 ID), /interrupt(전용 서버+실행 ID 확인); GET /view; WS /ws clientId, prompt_id별 필터링; reconnect 시 history 및 queue로 reconcile. POST /prompt timeout 시 무조건 재전송 금지(unknown 상태, 기존 client/job 식별 확인). 완료 이벤트만으로 성공 판정 금지. /history success와 기대 출력 및 PNG 확인. API node validation error/OOM/서버 중단/취소/디스크 부족/모델 누락을 구분.
- 데이터: %LOCALAPPDATA%/NearNights/LocalAI/에 runtime 설정, jobs.db(SQLite WAL), 로그; 이미지/모델은 사용자 지정 경로. 모델 경로는 ComfyUI extra_model_paths.yaml 안내/관리형 별도 설정 파일로 구성; 사용자의 기존 설정을 덮어쓰지 않는다. 외장 HDD/SSD, 드라이브 문자 변경/분리, 경로 공백/한글/권한 문제 감지. 모델 파일은 읽기 전용 취급, safetensors만 초기 허용, 사용자 동의 없이 삭제/이동/대량 다운로드 금지.
- 갤러리: 원본 PNG, 썸네일, PNG/JPEG 내보내기(원본 유지, JPEG 품질 95 기본), 개별 JSON manifest 및 작업 DB. prompt original/effective, negative, model relative identifier/hash, version/backend, seed, resolution, steps, cfg, sampler, status, timestamps, file SHA, output path 기록. 개인정보는 로컬 저장만. 새 batch/job UUID 경로, 경로 순회/절대 서버 제공 filename 방지, PNG 제한 크기/디코딩 검사/원자적 저장. 파일이 없거나 부분 출력은 완료 처리 금지. 재시도는 실패/취소 작업만 새 job ID, 원 설정과 seed 유지, 원본 손대지 않음. 결과 비교는 gallery, 동일 시드/환경 재현성은 best effort (bitwise 동일 보장 아님).
- 작업 상태: queued -> submitted -> running -> completed/failed/cancelled/unknown; restart reconcile, 서버 종료 후 결과 미확정은 unknown, 수동 확인 후 재시도. 실행 중 앱 닫기 시 사용자가 기다림/관리형 작업 취소를 선택; 공유 서버 강제 종료 금지. 실제 진행률은 샘플러 이벤트 기준, 전체는 완료 장수/총 장수, 근거 없는 ETA 금지.
- 보안/품질: 프롬프트는 문자열 데이터만, 임의 JSON workflow import/custom node 실행 금지. API URL loopback만, 파일 이름은 서버 제공 값으로 직접 로컬 경로 구성하지 않음. 로그/오류에 토큰·프롬프트 원문 불필요하게 노출하지 않음. 외부 이미지 생성 API 없음. .safetensors는 허용하되 모델 출처/라이선스/해시 검토 필수. CI는 trusted pinned dependencies, 공개 repo에 사용자/메일/키/모델 가중치 저장 금지.
- 배포: 기존 EXE 빌드 방식을 이어받아 NearNightsStudio-LocalAI.exe (Windows x64) 단일 앱 실행 파일; ComfyUI/Blender/모델 별도 설치. 독립 C 브랜치 첫 후보 태그 v0.3.0-local-ai.1 (제안, prerelease). A안 통합 없이 일반 v0.3.0을 대체하지 않는다. 승인 후 실제 GitHub Releases로 파일+SHA256+후보 SHA+실행 안내. 검증된 직접 다운로드 URL만 전달; 이메일 발송은 C안 승인 범위에 포함되는 경우 기존 지정 수신자 개별 발송, 개인정보 repo 금지. 기존 v0.1.0 변경 금지.

## 승인 기준
1. Windows 11 clean environment에서 EXE 시작, 기존 Blender 모드 정상 진입, 관리형 ComfyUI 시작/종료, 기존 loopback 인스턴스 연결 및 포트 충돌 오류.
2. 실제 ComfyUI + 실제 SDXL 또는 지정된 승인 SDXL-compatible 모델로 CPU smoke (512x512, steps=1, 1장; 품질 테스트 아님)와 NVIDIA RTX 실제 1024x1024 이미지 생성(steps=20) 검증. GPU가 없으면 물리 장비 검증 대기로 분리, CPU smoke 및 가짜 서버 테스트만으로 GPU 지원이나 최종 release 승인 주장 금지. Windows CI runner와 실제 Windows 11 물리 PC 구분. 승인된 실제 Windows 11 x64 테스트 환경과 GPU 결과 확보 전에는 명확한 QA 후보까지만 배포.
3. 고정 seed 반복, 4장 순차 생성, 이미지 저장/썸네일/manifest/재시도, 재시작 복구, 취소 동작, 메모리 부족/잘못된 모델/서버 오류, 한글/공백/외장 드라이브 경로, 네트워크 차단 후 로컬 생성. GPU별 실제 지원 표 및 모델 라이선스 기록.
4. 기존 B 테스트 전체, C 단위 및 HTTP/WS 모의 서버 테스트, 실제 CPU 및 GPU 결과를 정확한 source SHA와 연결, EXE 실행 및 실제 생성 검증. 모델 라이선스/의존성/재배포 범위 확인 후 정식 공개. 스톡 사이트 등록/상업 사용 적합성 및 결과 미학은 별도 사용자 검증.
5. GitHub에 단계별 구현/검증률, 테스트 로그/CI, 변경 SHA, 차단 사유, 다음 작업, 릴리즈 URL 및 메일 상태(필요 시)를 기록. 중복 빌드·재게시·재발송 금지.

## 참고
- https://docs.comfy.org/installation/comfyui_portable_windows
- https://docs.comfy.org/development/comfyui-server/comms_routes
- https://docs.comfy.org/development/core-concepts/models
- https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0
- https://huggingface.co/black-forest-labs/FLUX.1-schnell
- 공통 개발 지침은 기존 Google Docs 원문을 수정하지 않고 개발 시 읽어 적용한다.

## 사용자 승인 필요
C 방향 및 Win11/독립 브랜치 요청은 확정. 나머지 모델/하드웨어 우선순위, Portable 외부 설치, 세부 파라미터, 초기 후보 버전, 테스트 게이트는 설계 제안. 제품 코드 구현 및 자동화 생성은 이 문서 승인 이후.
