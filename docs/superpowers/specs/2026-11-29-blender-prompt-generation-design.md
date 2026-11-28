# NearNights v0.2.0 — Blender 프롬프트 생성 설계 명세
- 작업 ID NN-A-002 / 사용자 승인: 2026-11-29 KST (A안, 3개 카테고리 확정)
- 기준 브랜치: feature/stock-image-studio, 기준 HEAD 73510cfc0a3135cd18ac487e2c04ea6af23ae569; 기존 공개 v0.1.0 유지
- 개발 브랜치: feature/blender-prompt-generation
- 현 단계: 설계 승인 및 구현 계획 작성. 신규 제품 코드 구현/검증 전.

## 목적 및 방식 결정
한국어/영어 자연어 프롬프트를 입력하면 지원되는 시각적 요구를 구조화된 장면 설정으로 변환해 Blender를 백그라운드 실행하고 이미지로 저장한다. 기존 수동 생성 기능은 유지한다.
검토한 대안: (1) Blender 자연어 제어(선택): 오프라인/비용/재현성 유리, 지원되는 장면 라이브러리 범위 한정. (2) 클라우드 이미지 API: 주제 다양성이 높지만 별도 키·비용·인터넷 필요. (3) 로컬 이미지 생성 AI: 자유도 높지만 모델 및 하드웨어 부담. (4) 통합 하이브리드: 장기 확장성 높지만 이번 범위에 불필요.
Blender 방식 내부에서는 규칙·사전 분석을 먼저 구현한다. 로컬 LLM과 클라우드 LLM은 향후 별도 승인 대상이며 자동으로 생성된 Python 코드나 외부 자산을 실행하지 않는다.

## 최초 범위 (세부 구현 기본값은 제안자의 결정)
- Technology: 기존 AI chip/PCB, 회로/데이터 라인 스타일. 원본 V3 파일 수정 금지. 신규 래퍼 및 장면 조정 코드만 작성.
- Abstract: 구체, 큐브, 원통, 링을 조합한 절차적 장면. 개수/크기/색상/재질/조명/구도 설정.
- Product Background: 제품 촬영용 원형/사각 받침대, 스튜디오 바닥, 배경 및 조명. 브랜드·실제 상품 모델을 임의 생성하지 않는다.
- 다음 단계: 서버랙, 복잡한 실물 상품, 풍경, 사람/동물, 금융·보안·시즌 카테고리, Photoshop 및 외부 AI. v0.2.0에서 등록되지 않은 사물은 생성 성공으로 간주하지 않는다.
- 색상은 역할별(배경, 주요 사물, 발광)로 구분한다. HEX 색상 또는 한/영 사전. 금속/유리/플라스틱/세라믹/무광 재질, 스튜디오/네온/자연광 스타일/역광, 정면/측면/상단/아이소메트릭, 좌/중앙/우 배치 및 copy space. 단색/그라데이션/스튜디오 배경, 미니멀/미래지향적/사실적/고급 스타일은 지원되는 설정 조합으로 표현하고 시각적 품질은 별도 확인한다.
- 기본값: 3:2, 25% 프리뷰, 32 samples, 1장, AUTO 장치, PNG, Seed 117, 색상 고정. 50% 일반 64 samples, 100% 최종 96 samples. 명시값 우선, 분석 결과 사용자 수정 가능. 출력 비율: 1:1=4000x4000, 3:2=6000x4000, 2:3=4000x6000, 16:9=6000x3375, 9:16=3375x6000. preview floor(base*percent/100) 규칙과 실제 Blender 크기 일치 확인. 직접 지정 256~8192px, 32MP 이내, 1~100장, samples 1~4096. PNG/JPEG(품질 95), .blend 별도 선택.
- 프롬프트 명시 조건(예: 파란색, 우측 여백)은 모든 변형에 유지. 지정되지 않은 카메라/조명 등에 Seed 기반 제한된 변화 허용. 동일 입력·Seed·엔진 버전에서 동일 scene spec과 장면 재현; GPU/OS 간 픽셀 완전 일치 보장하지 않음.
- 원문 보존. 인식된 항목/기본값/경고/미지원 문구 표시. 예: "고양이" 단독, "AI 칩과 고양이", "파랑 말고 빨강", "오른쪽/왼쪽에 여백" 충돌, 지나친 해상도/수량, 지원 밖 동작은 자동 생성하지 않고 사용자 수정 요구. 접속사/조사/일상적 요청 표현은 무해한 문법으로 처리. 알 수 없는 의미를 임의로 버리지 않는다.
- 프롬프트 분석과 렌더링 분리: 분석 → SceneSpec(JSON schema_version 1) → 검증/확인 → 등록된 Generator → 렌더링. 데이터만 받으며 eval/exec/subprocess shell/사용자 지정 스크립트 경로 금지. 프로그램 소유 allowlist만 실행. JSON 필드/enum/범위 엄격 검사, 경로는 별도 UI 출력 폴더와 고유 파일명으로 제한. 원문/개인정보는 로컬 결과에만 저장.
- 생성 화면: 프롬프트, 분석, 분석 결과 수정/확인, 카테고리, 비율/품질/수량/장치, 출력 폴더, .blend 옵션, 생성 버튼. 기존 수동 모드 유지. 백그라운드 큐/상태/취소/재시도/로그/미리보기(모든 해상도에서 안전한 썸네일), 파일 열기, 이력. 취소 시 완료 이미지는 유지하고 불완전 결과 삭제.
- 배치마다 원문, 정규화된 장면 설정, Seed, 결과 파일, 상태, 실패 사유와 엔진 버전 기록. 재시도는 실패/취소된 작업만 원래 설정·Seed로 재계획, 기존 성공 파일 덮어쓰기 금지.
- Windows x64 단일 EXE; Blender 4.2+ 대상, 5.0.1 실제 CI 우선. Python 3.10+, Tkinter, 표준 라이브러리 우선. JPEG 검증 및 제한된 썸네일을 위한 Pillow는 빌드 시 명시 버전/라이선스 검토 후 포함. Blender, LLM/모델, 외부 자산 번들하지 않는다.
- 사용자 환경/물리 GPU/주관적 스톡 이미지 품질은 별도 검증. 개발자 필수: parser/validator 단위, 3개 generator 실제 CPU 렌더, 프롬프트 의미 대응, 6000x4000 최종 해상도 실제 렌더, PNG/JPEG, .blend 저장 및 재열기, 취소/재시도, 기존 기능 회귀, Windows EXE 실행 및 실제 프롬프트 렌더, 정확 후보 SHA/해시/파일 크기, 공개 다운로드 검증. 블렌더 4.2 호환은 별도 테스트 근거 없이 보장하지 않는다.

## 승인된 범위의 산정 기준 (신규 기능만; 기존 B안 90%와 합산하지 않음)
| 패키지 | 가중치 | 구현 완료 기준 | 검증 완료 기준 |
|---|---:|---|---|
| 프롬프트 분석 | 15 | 한/영 사전, 파서/스키마, 경고·실패 안전 처리 | 일치·오류 테스트 |
| 동적 장면 공통 모듈 | 20 | 색상/재질/조명/카메라/배경/구도/primitive | Blender 실측 속성·scene 검사 |
| 3개 생성 템플릿 | 20 | technology 8, abstract 6, product 6 | 3종 실제 렌더 및 장면 요구 검사 |
| GUI | 10 | 분석·수정·확인·생성 및 수동 모드 | GUI/입력 및 패키지 smoke |
| 배치/출력 | 15 | 변형·이력·재시도·썸네일·내보내기 | 출력/Seed/취소/재시도 검증 |
| 검증 | 15 | 자동 검증 스크립트/CI 구성 | 실제 정확 SHA 필수 검증 모두 통과 |
| 패키징/배포 | 5 | 빌드·후보 준비 | 실제 Release Asset·다운로드·통지 확인 |
| 합계 | 100 | 신규 기능만 | 검증 근거 기반 |
상세 기준은 구현 계획 체크박스 및 결과 증거로 산정. 개별 패키지 미검증은 통과 처리 금지. CI 성공과 전체 검증률 구분. 이전 v0.1.0는 변경하지 않음. 공개 릴리즈 및 자동 이메일은 후보 검증과 원본 재배포 허락의 적용 범위 확인 후 진행. 수신자 등 개인정보는 공개 레포에 기재하지 않는다.

## 결정 및 범위 경계
3개 카테고리와 A안, 오프라인 규칙 기반 초기 개발은 확정. 상세 기본값, 지원 객체 범위, 검증 인터페이스는 개발 제안으로 명시하며 구현 계획 검토 후 조정 가능하다. 이 명세는 개발 계획용이고 실제 프로그램 구현·테스트·신규 릴리즈는 아직 수행하지 않았다.

## Consolidated B-plan handover (user approved 2026-11-29 KST)
- The separate B-plan automation NN-B-001 is paused. All unfinished B-plan scope now belongs to NN-A-002 and must ship through v0.2.0, not a separate release. Preserve the frozen B branch, main, upstream, original V3 and v0.1.0 assets. Do not restart B automatically.
- Reuse B branch commit 239f9d9a717ddf816271b3a10c48168a8deb0ba8 (source diff against 73510cfc0a3135cd18ac487e2c04ea6af23ae569; CI 46166317577 succeeded 5/5). Selectively transferred studio/core.py, studio/gui.py and tests/test_studio.py because the v0.2.0 copies matched the common base exactly; no wholesale merge of status documents or workflows. Revalidate transferred behavior on this branch; B CI alone is not A CI evidence.
- Retain existing manual mode, including original settings/seed retry, failure/cancelled-only retry, new output folders, successful output preservation and real child-process cancellation/cleanup. Extend the shared queue to prompt mode without duplicate retry implementations. Verify manual and prompt retry (including selected failed/cancelled jobs), preserve the resolved spec and seed.
- Complete additional design controls (camera, material, lighting, colors and technology circuit/trace variations), safe bounded high-resolution thumbnails in both modes, live render log/progress, full-size output and actual Blender cancellation (not only a Python subprocess) with regression tests. Use the approved shared scene modules, generators, queue and GUI, not a second product. Explicit prompt constraints remain locked. User-device/GPU/subjective quality remain separate. Photoshop and additional categories stay out of scope.
- Mapping: Tasks 2–3 cover shared design/technology controls, Task 4 covers retry, cancellation, thumbnail/export, Task 5 covers GUI/manual parity and live progress, Task 6 covers integration/full-size/actual Blender cancellation, Task 7 covers one verified v0.2.0 release and recipient-specific notification. Existing 7-stage weights unchanged; partial reused implementation is not a completed package. No duplicate CI or release. Do not count historic v0.1.0 or B CI as verification of the final v0.2.0 candidate.
