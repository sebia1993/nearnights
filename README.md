# nearnights

스톡 이미지 제작 자동화 스크립트 관리 저장소.

## Blender

- [AI 데이터칩 V3](blender/ai-chip/blender_blue_neon_ai_chip_v3.py): Blender 5.x 대상 테스트 스크립트. 실제 렌더링 검증은 아직 진행되지 않았습니다.
- Blender Text Editor에서 파일을 열고 Alt+P로 실행합니다. 새 장면을 생성하며 F12로 렌더링합니다.
- 기본 해상도 25% (1500 × 1000), 최종 100% (6000 × 4000).
- 자동 저장 없음. 작업 파일은 File > Save As, 렌더 이미지는 Image > Save As로 저장합니다.

향후 Photoshop JSX, Python 및 하이브리드 디자인 스크립트를 별도 폴더로 관리할 예정입니다.

## NearNights Stock Image Studio v0.2.0

Windows x64 단일 EXE 후보 개발 브랜치입니다. 정식 릴리즈 및 실제 다운로드 검증 전에는 배포 완료로 간주하지 않습니다. Blender는 별도 설치해야 하며, 실제 CI 검증 대상은 Blender 5.0.1입니다(4.2+ 대상이나 다른 버전의 호환성을 보장하지 않습니다).

- 수동 모드: 기존 AI 칩 프리셋 및 색상/카메라 변형.
- 프롬프트 모드: 한국어/영어 오프라인 규칙 기반 분석. Technology(AI chip), Abstract(구체·큐브·원통·링), Product Background(원형·사각 받침대).
- 입력 → 분석 → 장면 설정 수정 → 분석 결과 확인 → 생성. Blender 실행 파일, 출력 폴더, CPU/GPU 장치를 선택합니다. 명시된 장면 설정은 변형 시 고정됩니다. 미지원/충돌 입력은 수정해야 합니다.
- PNG/JPEG, 선택적 .blend 저장, 썸네일, 배치 상태·로그·이력, 취소 및 실패/취소 작업 선택 재시도. 성공한 출력은 덮어쓰지 않습니다. 기본 프리뷰 25%, 최종 100%는 6000×4000(3:2).
- 예시: `검은색 배경에 금속 AI 반도체 칩, 파란색 네온, 오른쪽 여백, 6000×4000, 4장`, `sphere, matte`, `원형 제품 전시대, 스튜디오 조명`.
- 외부 AI API, 임의 실행 코드, 프롬프트로 출력 경로 지정 기능은 없습니다. 자유 주제 이미지 생성 모델이 아니라 승인된 장면 템플릿 기반입니다.

소스 실행: Python 3.12에서 `python -m pip install -r requirements.txt` 후 `python -m studio`. 버전: `python -m studio --version`.

[검증표](docs/PROMPT_TEST_MATRIX.md) · [개발 체크포인트](docs/PROGRESS_PROMPT.md). 물리 GPU, 사용자 PC, 주관적 스톡 이미지 품질은 별도 사용자 확인 사항입니다. 기존 v0.1.0 릴리즈는 변경하지 않습니다.
