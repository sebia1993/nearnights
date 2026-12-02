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


## 최신 호스팅 QA 검증 — 2026-12-01 KST
| 항목 | 정확한 관측값 |
|---|---|
| 소스 후보 | `344fd5bf7afa590fcdeb0e42d299ebb70b79a2eb` |
| CI | [46450750336](https://github.com/sebia1993/nearnights/actions/runs/46450750336) — success |
| 전체 회귀 | 294/294, 41.491s, unit job 141960293657 |
| 호스팅 환경 | Windows Server 2025 AMD64 10.0.26100, Python 3.12.10 |
| EXE | NearNightsStudio-LocalAI.exe, 20,531,429 bytes |
| SHA-256 | `c6d1d50d6dd2426e3f42d40fb2344d5d7e811a025d6a7fa5e223186f2eaa1d5c` |
| 리소스 / GUI / SHA 불일치 | 모두 통과; 불일치 종료코드 3, 실행 전후 해시 일치 |
| 빌드 의존성 | 고정 9개 버전 및 선언 메타데이터 관측 성공 |
| 배포 | artifact 0개, C Release Asset 없음; 실제 다운로드 미검증 |

이전 SHA의 음성 검사 정체는 위 정확한 호스팅 후보에서 해결 확인. 빌드 JSON의 gui_smoke_verified=false는 빌드 시점 관측이며 이후 호스팅 기동 로그와 구분한다. 물리 Windows 11, 엔진 추론 및 실제 배포는 미확인. 해당 호스팅 바이너리는 보존되지 않았으므로 권한이 충족되고 실제 배포 후보가 확정된 경우에만 새 빌드 및 전 검증을 수행한다.

### 승인 명세·계획 대조 (동일 SHA)
| 패키지 | 구현 점수 / 가중치 | 검증 점수 | 남은 조건 |
|---|---:|---:|---|
| 1 실행 환경 | 0/15 | 0/15 | runtime.lock.json 실제 버전·장치 고정; 실제 관리형 런타임 확인 |
| 2 API/SDXL | 20/20 | 0/20 | 고정 템플릿, 범위, inventory, loopback HTTP/오류 처리는 구현 및 회귀 통과. 실제 CPU 생성 미실행 |
| 3 영속 큐 | 0/20 | 0/20 | 안전한 관리형 실행 중 취소와 unknown 복구 완성; 실제 4장/취소 |
| 4 출력/모델 | 0/15 | 0/15 | 일반 작업의 모델/런타임 관측 및 모델 사용권·호환성 정책 대조, 실제 외장 경로 검증 |
| 5 GUI | 0/15 | 0/15 | 닫기/관리형 작업 취소 흐름 보완 및 실제 Windows 11/오프라인 사용자 흐름 |
| 6 실제 검증/EXE | 0/15 | 0/15 | 호스팅 QA 통과, 의존성/재배포/실제 검증 및 다운로드 미완료 |

전체 구현 20/100 (+20pp, 기존 소스 완료 기준의 재평가이며 신규 코드 작성량이 아님), 검증 0/100 (+0pp). Task 2의 API 구현 완료는 임의 safetensors의 SDXL 호환성, 실제 모델 로딩·생성을 인증하지 않는다. 실제 필수 검증은 유지한다.

### 필수 수락 조건별 증거 (그룹 집계 2/12)
| 승인 명세/계획 조건 | 담당 및 현재 상태 |
|---|---|
| 기존 B 및 C 전체 회귀/모의 계약 | 개발자, 위 정확한 CI 통과 |
| 호스팅 x64 패키징/리소스/기동/해시 | 개발자, 위 정확한 CI 통과 |
| 실제 공식 런타임·모델 버전/해시 및 장치 고정 | 사용자 관측 + 개발자 lock 확인, 대기 |
| 실제 CPU 512px 1 step | 사용자 대기 |
| 실제 RTX Windows 11 1024px 20 steps | 사용자 대기 |
| 실제 4장 순차/seed/갤러리/재시도 | 사용자 대기 |
| 관리형/공유 취소 및 재시작/unknown 복구 | 개발자 미완료 및 사용자 실제 시험 대기 |
| 외장 드라이브/모델 로딩/경로/장애 복구 | 사용자 대기; 개발자 모의 검증 일부 |
| 네트워크 차단 생성 및 로컬 정책 | 사용자 대기 |
| 실제 Windows 11 최초 실행·종료/Blender 및 업데이트/복구 | 사용자 시험 및 개발자 복구 시험 미완료 |
| 의존성 보안·라이선스/동봉 바이너리/재배포 범위 | 개발자 및 권리 확인 미완료 |
| 정책 허용 QA/정식 자산 다운로드 및 무결성 | 미실행 |

그룹 집계는 기존 승인 조건을 추적하기 위한 보조 지표로, 일부 하위 테스트 통과를 그룹 전체 통과로 표시하지 않는다. 실제 환경 검증 대기로 독립 개발을 중단하지 않는다.

### 의존성 선언 메타데이터 및 보안 1차 확인
정확한 QA_BUILD.json에서 확인한 값: Pillow 12.3.0 MIT-CMU; websockets 16.0 BSD-3-Clause; PyInstaller 6.11.1 GPLv2-or-later 및 배포 예외 선언; altgraph 0.17.5 MIT; packaging 26.4 Apache-2.0 OR BSD-2-Clause; pefile 2023.2.7 MIT; pyinstaller-hooks-contrib 2026.10 미기재; pywin32-ctypes 0.2.3 BSD-3-Clause; setuptools 84.2.1 MIT. 이는 선언 관측만으로, 라이선스 원문/고지 또는 동봉 DLL별 재배포 확인이 아니다.

- [GHSA-9fxf-4qw3-ghmr](https://github.com/pyinstaller/pyinstaller/security/advisories/GHSA-9fxf-4qw3-ghmr): 2026-08-15 공개, PyInstaller <6.22.1 권한 상승 advisory. 현재 6.11.1은 영향 버전 범위이나 조건은 privileged executable (Windows UAC-enabled 등). 현재 qa_build.py argv에는 UAC elevation flag가 없으며 실제 앱에서의 악용 가능성은 아직 미확정. 관리자 권한 실행을 피하고 수정 버전의 공식 배포/호환성, 정확한 새 핀 및 회귀·EXE 재검증을 우선 검토한다.
- [Pillow upstream advisories](https://github.com/python-pillow/Pillow/security/advisories): native libopenjp2 관련 GHSA-78g4-xqwv-q3g8 등 검토 필요. 상세 버전 범위 및 실제 동봉 DLL은 미확인. PNG 제한만으로 모든 native 취약점이 해소되었다고 판단하지 않는다.
- OSV API DNS 해석 실패; 자동 전체 SCA 및 동봉 바이너리 인벤토리 미실행. 보안/라이선스 완료 플래그 false 유지. 포크/원본 GitHub license metadata null 재확인; 공개 재배포 권한은 입증되지 않음. 정식/QA 공개 게시 및 메일 없음.


### PyInstaller security update candidate — 2026-12-01 KST
Build-only pin changes from 6.11.1 to 6.22.1 (first patched release for GHSA-9fxf-4qw3-ghmr). Other eight pins unchanged; official v6.22.1 pyproject constraints checked against them, not an actual dependency resolution test. Windows AMD64 wheel reference SHA-256 `9fe5d028023073b63c3e396e145c68a9c3382ab59889c749c4c248126d313945` from [PyPI](https://pypi.org/project/pyinstaller/6.22.1/); actual wheel download/hash not performed. Exact new Windows regression and app-only EXE build/positive/negative smoke required; old candidate cannot be reused for this change. No full dependency audit, native inventory, actual hardware or redistribution approval inferred.

### Managed running cancellation source candidate — 2026-12-01 KST
Official ComfyUI [v0.46.0](https://github.com/Comfy-Org/ComfyUI/releases/tag/v0.46.0), source [a277b5bf](https://github.com/Comfy-Org/ComfyUI/commit/a277b5bf213e8a44fa34817b7770b54f86ef4cea). Reviewed server.py, execution.py, comfy_execution/jobs.py, nodes.py and comfy/model_management.py. The single-job POST /api/jobs/{job_id}/cancel uses a mutex-protected prompt identity check and returns a boolean dispatch ACK. Legacy /interrupt has a separate check and global interrupt flag; it is not used. Microsoft [MIB_TCPROW_OWNER_PID](https://learn.microsoft.com/en-us/windows/win32/api/tcpmib/ns-tcpmib-mib_tcprow_owner_pid) provides listener PID evidence; strict direct ownership is required, and a wrapper/child PID mismatch is unsupported for active cancellation. Source Git blob identity and listener snapshots are compatibility observations, not code signing or physical inference proof. No arbitrary API fallback. runtime.lock.json remains pending actual verification; do not advertise v0.46.0 as tested. Exact Windows CI for the integration and physical dedicated engine cancellation still required. Prior pending-delete absence remains unknown.


### Native archive inventory candidate — 2026-12-01 KST
Latest baseline `ca2f30e468bd69930d0930bead46f25c9d44a7ab`: [CI 46536403822](https://github.com/sebia1993/nearnights/actions/runs/46536403822), 338/338 in 42.831s, hosted QA skipped. New QA build records native_archive_members (relative name, uncompressed size, SHA-256) from our trusted fresh PyInstaller 6.22.1 onefile CArchive; verifies EXE identity again after inspection. No new runtime, model or third-party weights. This is an outer archive byte inventory only, not an SBOM of all nested/native components, version mapping, advisory scan or redistribution license review. Unit tests 4/4 on mock archive; exact Windows build observation pending. Do not use this reader on arbitrary untrusted executables. Security/license/actual CPU/RTX/offline/release flags remain false. Existing releases untouched.

### Native archive empty-member contract — 2026-12-01 KST
Exact `fb3ae7723832c116648e0aafaa1c918684802580` [CI 46545957336](https://github.com/sebia1993/nearnights/actions/runs/46545957336): 342/342 regression passed, QA build failed after PyInstaller generated the executable; native inventory raised invalid size. No frozen launch or candidate hash acceptance, no artifact. Actual entry not identified in logs. Official PyInstaller v6.22.1 [assembly](https://github.com/pyinstaller/pyinstaller/blob/v6.22.1/PyInstaller/building/api.py) uses b for executable-permission DATA too; [writer](https://github.com/pyinstaller/pyinstaller/blob/v6.22.1/PyInstaller/archive/writers.py) supports empty content. Candidate records validated zero-byte b entries without native suffix as empty_non_native_suffix_member, including empty-content SHA-256; actual zero-length native suffixes, inconsistent empty compression, missing nonempty evidence, invalid size and all prior protections remain failures. Diagnostic includes safe relative name and size metadata. Isolated mock tests 9/9 (5 new), actual Windows archive still pending. No security, license, inference or redistribution claim.

### Hosted native inventory result and security update — 2026-12-01 KST
Exact source `2a201112069b88f4f87a31983bc8ddeda7039859` [CI 46553471796](https://github.com/sebia1993/nearnights/actions/runs/46553471796) passed 347/347 (44.355s), hosted QA job 142323414051 success. Windows Server 2025 AMD64/Python 3.12.10. EXE 20,567,260 bytes, SHA-256 `bc65168f053d0faab8c4e0cc9d9a04c03ed7a1ca8844091ed7fb5f8903d858d8`, positive resource/GUI, wrong-SHA exit 3, final checksum all passed. 1,019 selected outer archive members; 79 DLL/PYD/EXE/OCX suffix members; one empty non-native b member websockets-16.0.dist-info/REQUESTED. No artifacts retained. This is not the new Pillow candidate.

| Observed archive component family | Evidence and remaining review |
|---|---|
| python312.dll, standard CPython .pyd extensions | Python 3.12.10 host observed; actual per-binary version fields not captured; [Python license and bundled notices](https://docs.python.org/3.12/license.html) review required |
| libcrypto-3.dll, libssl-3.dll, libffi-8.dll, sqlite3.dll, zlib1.dll | filenames and hashes observed; exact library patch versions and license/security review pending |
| tcl86t.dll, tk86t.dll, _tcl_data and _tk_data | Tcl/Tk 8.6 family inferred from names, patch level not established; notice and version review pending |
| PIL/_imaging, _avif, _webp, _imagingcms, _imagingmath, _imagingtk .pyd | Pillow 12.3.0 installed and archived extensions observed; nested/static codec versions not proved by outer inventory |
| websockets/speedups.cp312-win_amd64.pyd and dist-info/licenses/LICENSE | websockets 16.0 installed, BSD-3-Clause declaration observed; license text/compliance review pending |
| api-ms-win-*.dll, ucrtbase.dll, VCRUNTIME140*.dll | Windows redistribution and exact component version mapping pending |
| PyInstaller 6.22.1 | package version observed; [distribution exception](https://pyinstaller.org/en/v6.22.2/license.html) does not waive other dependency or app rights |

Pillow 12.3.0 is affected by [critical GHSA-v9pv-5gc8-w2m6](https://github.com/python-pillow/Pillow/security/advisories/GHSA-v9pv-5gc8-w2m6), [high GHSA-78g4-xqwv-q3g8](https://github.com/python-pillow/Pillow/security/advisories/GHSA-78g4-xqwv-q3g8), and [moderate GHSA-wqgw-9xfh-qf2g](https://github.com/python-pillow/Pillow/security/advisories/GHSA-wqgw-9xfh-qf2g). Patched baseline 13.0.0, published 2026-10-16; [official release notes](https://pillow.readthedocs.io/en/stable/releasenotes/13.0.0.html), [PyPI CPython 3.12 Windows AMD64 wheel](https://pypi.org/project/pillow/13.0.0/) SHA-256 ff3fe9eb621fbb9db4c4be33ab946f6bac5f98ab50ca8d3260503653656c961b reference only. Actual app exploitability unconfirmed. Change all three Pillow pins to 13.0.0; unchanged other eight pins; exact new install, full regression and actual hosted EXE QA needed. No assurance of full SCA or licenses. Both public repos license metadata null; C redistribution not established. No actual CPU/RTX/offline or release claim.


### Pillow 13.0.0 hosted QA and numeric PE resource evidence — 2026-12-01 KST
Exact source 68489197ede618f6462689f74ff6dda148f536e8, [CI 46561949455](https://github.com/sebia1993/nearnights/actions/runs/46561949455): 350/350 in 45.575s (unit 142351359659), hosted QA 142352211883 success; Windows Server 2025 AMD64/Python 3.12.10, Pillow 13.0.0, PyInstaller 6.22.1, websockets 16.0 installed. EXE 20,573,325 bytes, SHA-256 0e9f44636fab15cea59d7edc41f2e2a8c22c5d0398fb38ecaeefed53752df418. Resource/GUI, wrong-SHA exit 3, final checksum passed. Outer inventory 1,018 members; one empty websockets REQUESTED entry; zero retained artifacts. No download or release.

New build candidate extends native_inventory with pe_version_resource (status, file_version, product_version) from existing pinned pefile 2023.2.7; only Windows PE suffixes, exact same bytes as recorded hash, resource directory only. Version resources can be absent or inaccurate; no inference from filenames, no DLL execution, no nested static-codec claims. Explicit missing/invalid/conflicting/unparseable observations remain unresolved for security review. Local 7/7 fixture tests, real Windows parser and QA verification pending. See [pefile usage](https://pefile.readthedocs.io/en/latest/usage/UsageExamples.html). No license/security-complete flag, physical hardware, distribution or download claim.

### Actual PE resource observations and native runtime probe candidate — 2026-12-01 KST
Exact `cfaa1f9eb928d4023de3dd42a16a9e9a3bfd2c5e`, [CI 46569710140](https://github.com/sebia1993/nearnights/actions/runs/46569710140): 357/357 regression, hosted QA 142378283910 success, EXE 20,572,459 bytes SHA-256 05906a6e4b2178e8143061c697f341bfdafba12d1a2745376a4b36b864b71f72; 78 PE resources examined, 71 observed, 7 missing. No retained artifact. Selected fixed-file observations (not upstream provenance):
| Member | File version observation |
|---|---|
| python312.dll, _sqlite3.pyd | 3.12.10150.1013; host Python 3.12.10 |
| libcrypto-3.dll, libssl-3.dll | 3.0.16.0 |
| sqlite3.dll | 3.49.1.0 |
| zlib1.dll | 1.3.1.0 |
| tcl86t.dll, tk86t.dll | 8.6.2.15; upstream patch level not inferred |
| ucrtbase.dll | 10.0.26100.1742 |
| VCRUNTIME140.dll, VCRUNTIME140_1.dll | 14.42.34438.0 |
| libffi-8.dll, selected PIL extensions, websockets speedups | missing; unresolved |

[OpenSSL 3.0 release notes](https://www.openssl-library.org/news/openssl-3.0-notes/) report CVE-2025-9230/9232 addressed in 3.0.18; [SQLite CVEs](https://www.sqlite.org/cves.html) report CVE-2025-6965 fixed in 3.50.2 and CVE-2025-7709 in 3.50.3. Resource-observed versions precede fixes; applicability to this app and any downstream backports remain unverified. [Python 3.12.16 official release](https://www.python.org/downloads/release/python-31216/) documents security-only source releases and last Windows installers at 3.12.10; [3.12.11](https://www.python.org/downloads/release/python-31211/) documents subsequent fixes. Current approved app Python 3.12 retained; trusted same-series patched build/compatibility and license evaluation required, no unofficial downloads or major/minor upgrade. [Python bundled notices](https://docs.python.org/3.12/license.html) remain to be mapped to actual binaries. No public QA/production distribution until gates satisfied.

New build-only observation captures OpenSSL, SQLite, zlib, Tcl patchlevel, Pillow supported feature/codec versions using their runtime APIs, distinguishing null version from an observed value, comparing pre/post build. It does not prove frozen module identity or a complete SBOM; no security/license verified flag change. Isolated 5/5 tests, exact Windows integration pending.

## Exact hosted QA and native runtime observations — 2026-12-01 14:30 KST
`68959d3f8dc8df762151bf4697208478ba126f5f`, [CI 46575611989](https://github.com/sebia1993/nearnights/actions/runs/46575611989): 362/362 (45.021 s), QA 142398010396 success, EXE 20,573,361 bytes, SHA-256 e92f24917262ec023f699de116ca58a709cbea740ee5c3755a746cd0d1e5115b. Resource/GUI/wrong-SHA/recheck succeeded. Zero retained artifacts, no download.
Build-host native observations only: OpenSSL 3.0.16, SQLite 3.49.1, zlib 1.3.1, Tcl 8.6.15; Pillow 13.0.0, AVIF 1.4.2, FreeType 2.14.3, jpg 8.0, OpenJPEG 2.5.4, libjpeg turbo 3.2.0, libtiff 4.7.2, lcms2 2.19, WebP 1.6.0, zlib-ng 2.3.3. These do not establish frozen-library identity, security clearance, backports or redistribution permission. Earlier OpenSSL/SQLite findings remain open. No publication.

### Installed license evidence and patched build options — 2026-12-01 22:28 KST
Exact baseline `36ea2fa70cf74564421499f9f4bf30358e5d847c`, [CI 46646551943](https://github.com/sebia1993/nearnights/actions/runs/46646551943): 400/400 (43.395 s); prior GUI/session queue diagnostic integrations passed; QA skipped. New build dependency evidence hashes actual installed dist-info licenses and legacy notice files with bounded reads and relative names; missing inventory/no matching files are not proof of clearance. Existing build pre/post comparison includes file hashes. Local isolated tests 5/5 new, 10/10 related, exact Windows QA requested. This is not complete license text review, not frozen archive coverage, not a grant of app redistribution rights. No change to security/license flags.
- Official [CPython v3.12.16 PCbuild instructions](https://github.com/python/cpython/blob/v3.12.16/PCbuild/readme.txt) and [external dependency script](https://github.com/python/cpython/blob/v3.12.16/PCbuild/get_externals.bat) provide a same-series source-build route. Review exact toolchain, external dependency source revisions, hashes/signatures, OpenSSL/SQLite fixes, Tcl/Tk and PyInstaller compatibility before any build-environment change.
- [Astral Python Build Standalone](https://github.com/astral-sh/python-build-standalone) provides third-party Windows builds; [release list](https://github.com/astral-sh/python-build-standalone/releases) and [signed DLL issue](https://github.com/astral-sh/python-build-standalone/issues/855) show provenance and redistribution considerations. No specific archive digest/signature or actual Windows install checked; do not substitute automatically. No provider or version switch; official-source route is preferred pending exact dependency and packaging audit. No license grant, app/runtime distribution, download, or hardware inference claim.

### Exact hosted QA and frozen package notice coverage — 2026-12-01 23:29 KST
`6a300612f4f065a900ce7ec68e192a2bf3a3c868`, [CI 46657497860](https://github.com/sebia1993/nearnights/actions/runs/46657497860): 405/405 (46.318 s), QA job 142679068076 success, EXE 20,576,061 bytes SHA-256 454233584be2ff8fccf4b85706c574a2b60ee176bc1b1ed39457d4f4b9d93bbb. Installed nine pinned packages: 11 notice files observed, including Pillow LICENSE 78,481 bytes and SHA-256 988ffe8ab3480b0f4e9a0ab2702bffd73d9fb6b47198043fb3ba101a62fac236; websockets LICENSE 1,538 bytes SHA-256 0f44514998aca209d3482d10204a8adf2aa4296ff157a36a5c0922f2280632d3; packaging three notice files; other six packages one each. Outer inventory (1,018 members) lists Tk license.terms and matching websockets notice only; this does not establish absence from nested/other archive entries. New build stages all 11 observed package notices to a dedicated namespace and compares actual archive paths and hashes before recording frozen_package_notices. Scope does not cover all native notices, legal review, or redistribution authorization. Security review remains unresolved. No binary upload or actual download. New exact Windows QA required; no release/physical inference claim.

### Exact frozen notice coverage and CPython build feasibility — 2026-12-02 00:29 KST
Exact `17cefddc22687a62be5b5eff19bd3e0187d163a7`, [CI 46668797636](https://github.com/sebia1993/nearnights/actions/runs/46668797636): 410/410 (41.851 s), QA job 142719550685 success, EXE 20,625,655 bytes SHA-256 ec6815124856ba450b9fa69d7c83c20bcd172ad4d44e69c524ac790157584abf. Resource/GUI/wrong-SHA/final checksum passed. QA_BUILD.json lists exact SHA-256 for all 11 installed package notices under third_party_notices; native inventory includes Python 3.12 DLL and Tk license.terms. No retained artifact. New code includes installed interpreter LICENSE.txt from sys.base_prefix, separate archive member/hash, and before/after check; 4/4 isolated fixture tests, actual new Windows QA pending. [Installer source](https://github.com/python/cpython/blob/v3.12.10/Tools/msi/exe/exe_files.wxs) confirms InstallDirectory LICENSE.txt. [PSF license](https://docs.python.org/3.12/license.html) requires retaining notices and distinguishes incorporated software. This does not cover all native notices or satisfy all distribution obligations.
- Compared official [v3.12.10](https://github.com/python/cpython/blob/v3.12.10/PCbuild/get_externals.bat) and [v3.12.16](https://github.com/python/cpython/blob/v3.12.16/PCbuild/get_externals.bat) external dependency scripts: both pin openssl-3.0.16, openssl-bin-3.0.16.2, sqlite-3.49.1.0, tcl-core-8.6.15.0, tk-8.6.15.0, tcltk-8.6.15.2, zlib-1.3.1 and libffi-3.4.4. Default security-only CPython source rebuild therefore is NOT sufficient evidence of OpenSSL/SQLite fixes. No dependency substitution; evaluate exact patched sources, provenance, license/notice and compatibility, plus applicability of previously recorded CVEs. No new binary or actual user hardware validation. Full legal/security gates remain false.


### Exact CPython notice and frozen native runtime observation — 2026-12-02 01:29 KST
`ab75798073d347b5da7d9b3238b89315e0d45961`, [CI 46680645826](https://github.com/sebia1993/nearnights/actions/runs/46680645826): 414/414 (48.734 s), QA job 142762255075 success. EXE 20,637,871 bytes, SHA-256 `39e43100ffaf963d37d3df55b843eaa7e1d2fd71bab7575cc87e2bb15995f08d`; no retained artifacts. Frozen CPython LICENSE.txt SHA-256 `e502c6b880ff58d614901495a9009c136539cd0b1e2a2abb8fc00b934c203419`, 11 package notices retained. Build host OpenSSL 3.0.16, SQLite 3.49.1 remain open security observations; no remediation or redistribution clearance. New code captures the versions reported by the exact fresh EXE (source-identity smoke, fresh local JSON, bounded read, core version equality, explicit Pillow feature differences, file hash recheck). Local isolated helper tests 6/6; actual Windows frozen report pending. This is still a version observation, not a complete SBOM, signed attestation, vulnerability scan, model/engine verification or publication authority.

### Exact frozen native runtime — 2026-12-02 KST
`fcc43283feb8f7ad91904a27eef306df9a266bc6`, [CI 46692880400](https://github.com/sebia1993/nearnights/actions/runs/46692880400): 422/422 (49.513 s), QA 142806347694 passed; app EXE 20,643,843 bytes SHA-256 `fb570527f5938d73aee187f0e6b9f0dd9bb4689517b71b564506a71e2ba8130e`. Frozen process reported OpenSSL 3.0.16, SQLite 3.49.1, zlib 1.3.1, Tcl 8.6.15; core host equality passed. Pillow feature differences: freetype2 and tkinter not reported in frozen process, no claim of functional impact. Native security concerns remain open, no retained artifacts or download. User hardware and release not verified.

### Patched native toolchain actual Windows QA — 2026-12-02 18 KST
- NN-C-003 only. Read common guide v2.7, AGENTS, approved spec/plan, fixed checklist, HEAD/diff, latest Actions, PR/issues (none), releases v0.1.0/v0.2.0 only. Initial RED 46220295096 startup_failure, not a test pass. Exact baseline `95280feae753a21a893aa2d1e6162c7de4d1ad36`: [CI 46841243293](https://github.com/sebia1993/nearnights/actions/runs/46841243293), ordinary unit 143322113763 success 503/503 in 53.379s, QA 143323266788 success pinned interpreter full regression 503/503 in 58.816s. Windows Server 2025 AMD64 (not physical Win11), source smoke, actual build, frozen GUI/resource/core native runtime, wrong SHA exit 3 and final checksum all passed. EXE NearNightsStudio-LocalAI.exe 20,837,831 bytes SHA256 edc81c50d3f9cda554290d75607013467263d57acca3964a392fef8b9f4de54f. Host/frozen OpenSSL 3.5.10, SQLite 3.54.1, zlib 1.4, Tcl 8.6.15. PE OpenSSL DLLs 3.5.10.0, SQLite DLL 3.54.1.0. Python 3.12.16. No retained artifacts, no download. D07 exact baseline pass; D08/D10 not complete. QA manifest explicitly false for security/license/actual hardware/release. New native notices do not change dependency versions or runtime behavior.
- P06 substantive remaining notice gap: exact outer archive includes CPython extensions for bzip2, libffi, lzma, decimal, expat, SSL, SQLite, Tcl/Tk and zlib. Existing package notices and CPython LICENSE.txt did not establish separate publisher native notices. Vendor nine unmodified notice blobs from pinned Astral publisher commit f629dd15aab2fc16cfaf0ac089b620702e08d379, whose Windows build.py and downloads.json enumerate library/license metadata. OpenSSL notice blob also equals official OpenSSL 3.5.10 LICENSE.txt. Build now stages canonical exact publisher bytes under third_party_notices/native-python, requires complete fixed set, checks actual frozen bytes with existing archive verifier and re-observes after build. LF normalization only if exact blob match; no new download during build. Source mapping in third_party/native-python-20261201/README.md. Microsoft CRT redistributable rights, Pillow native coverage, complete security review and original app redistribution still unresolved; do not label P06 closed yet.
