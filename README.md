# MeDIAuto Studio SaaS

Current version: **4.9.1**. See [CHANGELOG.md](CHANGELOG.md) and [docs/VERSIONING.md](docs/VERSIONING.md).

> **3.x에서 업그레이드할 때** 위암 PD-L1의 기존 7클래스 모델은 4.0.0부터 지원하지 않습니다. 같은 파일명의 5클래스 가중치와 기존 세포 라벨의 변환 필요 여부를 [업그레이드 안내](docs/VERSIONING.md#version-policy)에서 확인하세요.

디지털 병리 AI 모델을 프로젝트 단위로 검토하는 웹 플랫폼입니다. 개발팀이 준비한 모델을 검토자가 실제 슬라이드에서 사용하고, 결과와 사용성에 대한 의견을 남겨 다음 모델 개선에 활용합니다.

## AI 프로젝트 검토 흐름

1. **프로젝트 준비** — Admin 또는 Doctor가 AI Products에서 검토할 모델과 슬라이드를 준비합니다. 프로젝트 설명에 검토할 모델 버전과 확인할 작업을 적습니다.
2. **결과 확인** — 검토자는 AI Viewer에서 슬라이드를 열어 결과를 확인합니다. 비교할 때는 영역, 모델, Confidence를 기록합니다.
3. **피드백** — Home의 Share feedback으로 의견을 제출하면 관리자가 Admin → Feedback에서 확인합니다. 편집 권한이 있는 검토자는 Tissue Annotation의 슬라이드·영역 메모 또는 Cell Annotation의 패치 메모에 구체적인 관찰 내용을 남깁니다. [메모 작성 예시](docs/PAGE_FEATURE_GUIDE.md#12-ai-프로젝트-검토-의견-남기기)를 참고하세요.
4. **재검토** — 개발팀은 이전에 지적된 위치에서 같은 조건으로 결과를 비교하고 개선 여부를 기록합니다.

현재 프로젝트 목록 API는 로그인한 사용자에게 프로젝트 목록을 반환합니다. 외부 검토자에게 공개할 데이터의 범위는 배포 전에 확인하세요. 프로젝트 선택 화면 자체는 접근 권한을 제한하지 않습니다.

PyQt5 기반 데스크톱 앱(MeDICus Studio)의 코어 로직을 FastAPI 백엔드 + Vanilla JS 프론트엔드로 포팅한 웹 버전. 단일 프로세스에서 멀티 사용자, 멀티 AI 모델, 대용량 WSI(최대 20 GB)를 다루기 위해 CPU 파티셔닝·뷰어 우선순위 게이팅·idle-aware 자동 추론·HMAC 체인 감사 로그까지 담고 있다.

## 주요 기능

| 기능 | 설명 |
|------|------|
| WSI 뷰어 | OpenSlide 기반 3-stage 타일 피라미드 (downsample 1/4/8). 1024 px JPEG 타일을 `<img src>` 로 서빙. SVS/NDPI/TIFF/VMS/VMU/SCN/MRXS 지원 |
| Annotation | Canvas 기반 polygon-lasso / rectangle / point. 슬라이드별 JSON 업서트, viewer 역할은 저장 불가 |
| Quanti HE | H&E 슬라이드 세포 검출 (YOLOv11-M, 8 class). Stomach·Breast 는 Tumor/Benign epithelial 재분류 |
| Quanti PD-L1 | PD-L1 IHC scoring — Stomach CPS / Lung TPS 자동 계산 |
| Quanti IHC | HER2 / ER·PR Allred / Ki-67 Labeling Index — 염색 강도 0+~3+ 분류 |
| VS IHC | Virtual Staining (H&E → IHC membrane/nucleus). 타일 스트리머로 큰 SVS 도 ~100 MB 메모리 |
| 폴더 자동 AI | `folder_ai_configs` 기반, 60초 주기로 미완 (model, variant) 자동 추론. idle 600초·업로드·뷰어 활동 시 양보 |
| 사용자 편집본 | 셀 수정·저장본을 사용자별로 분리 저장 (`user_ai_edits`). 원본 추론 캐시는 보존 |
| 인증·인가 | PostgreSQL + JWT (Access 15분 + Refresh 7일). RBAC 3단계 + 가입 승인 워크플로 + 5회 실패 30분 잠금 |
| 2차 인증 (MFA) | RFC 6238 TOTP 자체 구현. AES-256-GCM 으로 시드 암호화 저장 |
| 미디어 URL 서명 | `<img src>` 타일·썸네일에 단기(10분) HMAC 티켓 (`?mt=`) — JWT URL 노출 제거 |
| 감사 로그 | 로그인·슬라이드 뷰·AI 분석·관리자 작업을 HMAC 체인으로 기록. IP geo enrichment + before/after 변경 추적 |
| 파일 무결성 | 업로드 시 스트리밍 SHA-256 계산, `verify-integrity` API 로 재계산·비교 |

## 기술 스택

- **Backend**: Python 3.12, FastAPI, Uvicorn (ASGI)
- **Frontend**: Vanilla JS (ES Modules), HTML5 Canvas — 빌드 도구 없음
- **Database**: PostgreSQL 18(인증·감사·임상정보·프로젝트·슬라이드·AI 상태·annotation)
- **인증**: JWT HS256 + bcrypt(cost=12) + pepper, RFC 6238 TOTP, AES-256-GCM, HMAC-SHA256 미디어 티켓
- **슬라이드**: OpenSlide, Pillow, ICC profile 지원, Hamamatsu NDP.view2 색 매칭
- **AI**: PyTorch (CUDA AMP), YOLOv11-M (Quanti HE / Quanti PD-L1 / Quanti IHC), pix2pix U-Net (VS IHC)

## 프로젝트 구조

```text
├── backend/
│   ├── main.py                    # FastAPI 진입점 (Uvicorn, port 8091)
│   ├── requirements.txt           # Python 의존성
│   ├── .secrets.json              # 0600, JWT/암호화/pepper 영속화 (gitignore)
│   ├── app/
│   │   ├── frontend.py            # 페이지 경로, 이전 주소 리디렉션, 정적 파일 캐시
│   │   ├── config.py              # 시크릿 로딩, 디렉토리, JWT, 업로드 한계
│   │   ├── database.py            # PostgreSQL 연결 상태와 document API 제공
│   │   ├── models.py              # User 모델, bcrypt + pepper, UserRole / ApprovalStatus
│   │   ├── auth.py                # JWT 생성/검증, get_current_user, RBAC, 30s 캐시
│   │   ├── totp.py                # RFC 6238 TOTP MFA (의존성 0)
│   │   ├── audit.py               # HMAC 체인 감사 로그
│   │   ├── geo.py                 # IP → 국가/도시 geolocation 캐시 (TTL 30일)
│   │   ├── encryption.py          # AES-256-GCM 필드 암호화 (TOTP 시드)
│   │   ├── url_signer.py          # 단기 HMAC 미디어 티켓
│   │   ├── csrf.py                # Pure ASGI CSRF 미들웨어 (X-Requested-With)
│   │   ├── rate_limit.py          # Pure ASGI Rate Limiting (고정 윈도우)
│   │   ├── cpu_layout.py          # viewer/bg/ai 코어 파티셔닝 (Linux affinity)
│   │   ├── slide_manager.py       # OpenSlide 핸들 캐시 + generation counter
│   │   ├── slide_store.py         # slides/user_ai_edits 저장 helper + 대시보드 집계
│   │   ├── tile_generator.py      # 3-stage 타일 프리젠 (69 tile / 1 read)
│   │   ├── tile_worker.py         # 백그라운드 타일 워커 + startup 마커 검증
│   │   ├── tile_janitor.py        # LRU 디스크 쿼터 eviction
│   │   ├── thread_slide_pool.py   # thread-local OpenSlide 핸들 풀 (LRU + stale 감지)
│   │   ├── auto_ai.py             # 폴더별 AI 자동 추론 워커 (idle-aware)
│   │   ├── priority.py            # 뷰어 활동 → AI 양보 게이팅
│   │   ├── ndp_color_match.py     # Hamamatsu NDP.view2 톤 매칭 LUT
│   │   ├── svs_to_hamamatsu.py    # SVS → Hamamatsu 색공간 역변환 (VS IHC 입력)
│   │   ├── ai_pipelines/
│   │   │   ├── detection.py       # Quanti HE 워커 (조직마스크, 멀티스레드 I/O, 배치 GPU)
│   │   │   ├── marker_pipeline.py # Quanti PD-L1 / Quanti IHC 공용 파이프라인
│   │   │   ├── virtual_stain.py   # VS IHC + VSTileStreamer (메모리 상한)
│   │   │   ├── scoring.py         # CPS / TPS / HER2 / Allred / Ki-67 수식
│   │   │   ├── tissue_mask.py     # H-DAB color deconvolution + Otsu
│   │   │   ├── cache_paths.py     # ai_results/ 경로 헬퍼
│   │   │   └── task_state.py      # task dict + cancel 협의
│   │   └── routers/
│   │       ├── auth.py            # 회원가입/로그인/refresh/logout/MFA/media-ticket
│   │       ├── users.py           # 관리자 사용자/역할/잠금/감사 로그/체인 검증
│   │       ├── slides.py          # 슬라이드 업로드/열기/이동/삭제/annotation/folder-config
│   │       ├── tiles.py           # 타일·NDP 변형 타일 서빙
│   │       ├── ai.py              # AI 4종 트리거 + task 상태/취소
│   │       └── ai_user_edits.py   # 사용자별 셀 편집본 저장/조회/삭제
│   ├── uploads/                   # WSI 원본 (UPLOAD_DIR)
│   ├── tiles/                     # 프리생성 JPEG 타일 + ndpmatch 변형 (TILES_DIR)
│   ├── ai_results/                # AI 결과 캐시 + user_edits/ (AI_RESULTS_DIR)
│   └── model/                     # PyTorch 가중치 (.pt / .pth)
├── frontend/
│   ├── index.html                 # 토큰 확인 → 리다이렉트
│   ├── login.html                 # 로그인 / 회원가입 / MFA
│   ├── home.html                  # 대시보드
│   ├── project.html               # AI 프로젝트 목록 및 설정
│   ├── upload.html                # 청크 업로드 다이얼로그
│   ├── app.html                   # 메인 뷰어
│   ├── admin.html                 # 관리자 페이지 (승인/사용자/활동 로그)
│   ├── version.html               # 검색 가능한 전체 릴리스 이력
│   ├── css/
│   │   ├── style.css              # 메인 + 반응형 (≤900px drawer)
│   │   ├── home.css               # 대시보드와 AI 프로젝트
│   │   ├── admin.css              # 관리자 전용
│   │   └── version.css            # 버전 이력 페이지
│   └── js/
│       ├── api.js                 # REST 클라이언트 + JWT 자동 관리 + 미디어 티켓
│       ├── home.js                # 제품별 원본·AI 비교 및 대시보드
│       ├── project-charts.js      # 프로젝트·병원별 슬라이드 차트
│       ├── project-session.js     # Home과 AI Products의 세션 및 API 요청
│       ├── projects.js            # 프로젝트 목록, 편집, 작업공간 선택
│       ├── project-ai.js          # 프로젝트 모델 설정, 저장 필드 및 요약
│       ├── project-gate.js        # AI와 Annotation의 공통 프로젝트 선택기
│       ├── slide-selection.js     # 슬라이드 목록 드래그 선택
│       ├── app.js                 # 메인 앱 (뷰어 + AI + annotation + UX)
│       ├── tile-viewer.js         # Canvas 타일 렌더러 (3-stage, fallback, fade-in)
│       ├── visualization.js       # AI 결과 다이얼로그 (4탭) + PDF export
│       ├── color-correction.js    # NDP 색보정 토글
│       ├── version.js             # CHANGELOG 검색·필터·점진 렌더링
│       └── admin.js               # 관리자 페이지 로직
├── docs/
│   ├── README.md                 # 문서 목차와 읽는 순서
│   ├── PRODUCT_BROCHURE.md       # 제품 소개서
│   ├── USER_GUIDE.md             # 사용자 가이드 + IFU 초안
│   ├── DATABASE.md                # PostgreSQL 테이블·인덱스·저장 범위
│   ├── SECURITY.md                # 인증·인가·암호화·감사 로그·운영 가이드
│   ├── FEATURES.md                # 사용자/내부 동작 관점 전체 기능 명세
│   ├── COMPLIANCE_STATUS.md       # IEC 62304 / ISO 14971 / 21 CFR Part 11 충족 현황
│   └── color_match_analysis.md    # NDP 색 매칭 분석
├── install.bat / install.sh       # 의존성 설치
├── start.bat / start.sh           # 서버 시작
└── claudy_log.md                  # 작업 로그
```

## 데이터베이스

전체 스키마·인덱스·관계는 [docs/DATABASE.md](docs/DATABASE.md) 참조. 주요 테이블:

| 테이블 | 목적 |
| ----- | ---- |
| `users` | 인증 계정·권한·승인 상태·MFA 시드(암호화) |
| `sessions` | Refresh Token 세션 (rotation + reuse 탐지, TTL 자동 삭제) |
| `audit_logs` | 모든 보안·행위 이벤트 + HMAC 체인 + IP 위치 |
| `ip_geo_cache` | IP → 국가/도시 (TTL 30일) |
| `case_clinical_info` | 케이스별 임상정보 |
| `application_documents` | 프로젝트·슬라이드·AI 상태·annotation JSONB 문서 |

## 설치 및 실행

### GitHub clone만으로 준비되는 범위

소스 코드와 프론트엔드는 저장소에 포함되지만 아래 항목은 보안·용량 문제로 Git에 포함되지 않는다.

- `backend/model/`의 AI 가중치(현재 전체 약 3.4 GB)
- PostgreSQL 운영 데이터
- `backend/.secrets.json`의 영구 암호화 키
- 업로드 WSI, 타일 캐시, AI 결과
- 선택 기능인 Philips SDK

따라서 코드만 clone한 상태에서는 AI 전체 기능을 바로 실행할 수 없다. 다만 설치 스크립트가 런타임 폴더와 신규 보안키를 자동 생성하고, 모델 번들을 지정하면 필요한 파일을 자동 배치한다. 기존 운영 DB를 이전할 때는 새 키를 만들지 말고 기존 `backend/.secrets.json`도 반드시 함께 복원해야 한다.

### 사전 요구사항

- Miniconda/Anaconda
- PostgreSQL 배포 방식에 따라 Docker Engine + Compose 또는 Linux native 설치
- OpenSlide와 libvips 시스템 라이브러리
- (선택) NVIDIA GPU + CUDA 11.8+ — AI 추론 가속

### 1. 자동 초기 설정

모델 파일이 담긴 디렉터리, ZIP, TAR 또는 TAR.GZ 경로를 `MEDIAUTO_MODEL_SOURCE`로 지정할 수 있다. 번들 내부의 파일명은 [model_manifest.json](backend/model_manifest.json)과 일치해야 한다.

Quanti PD-L1의 위암 및 유방암 CPS 테스트는 V5 전용이다. 사용할 모델 파일을 기존 모델 폴더(`MODEL_DIR`, 기본값 `backend/model`)에 추가한다. 기존 모델만 사용하는 설치에서는 생략할 수 있다.

| 선택 항목 | 가중치 출처 | 파일명 |
| --- | --- | --- |
| Stomach (CPS)_Test A | AI | `PDL1_ST_CPS_Test_A_V5.pt` |
| Stomach (CPS)_Test B | AI_manual | `PDL1_ST_CPS_Test_B_V5.pt` |
| Stomach (CPS)_Test C | Manual | `PDL1_ST_CPS_Test_C_V5.pt` |
| Breast (CPS)_Test A | AI | `PDL1_BR_CPS_Test_A_V5.pt` |
| Breast (CPS)_Test B | AI2 | `PDL1_BR_CPS_Test_B_V5.pt` |
| Breast (CPS)_Test C | Manual | `PDL1_BR_CPS_Test_C_V5.pt` |

기존 Stomach (CPS)는 계속 `PDL1_ST_CPS_detection.pt`를 사용한다. 위암 V5는 현재 Test C만 설치용 체크섬이 등록되어 있다. Test A와 B는 학습 후 각 파일의 SHA-256을 host와 native의 `model-checksums.json`에 등록하고 배포한다. 프로젝트에는 가중치를 설치한 항목만 활성화한다. 같은 장기의 테스트 모델을 두 개 이상 활성화하면 Multi View에서 비교할 수 있다.

모델 로딩 시 장기, V5 버전, 출처와 클래스 순서를 검사한다. 각 항목은 Quanti PD-L1의 패치 처리, NMS, 중복 제거, CPS 계산을 공유하며 결과 캐시는 각각 저장한다.

Linux:

```bash
export MEDIAUTO_MODEL_SOURCE=/secure/mediauto-models.tar.gz
./install.sh
```

Windows PowerShell:

```powershell
$env:MEDIAUTO_MODEL_SOURCE = "D:\deploy\mediauto-models.zip"
.\install.bat
```

설치 스크립트는 다음을 자동 처리한다.

- `medicus-saas` Conda 환경과 Python 의존성 설치
- CUDA PyTorch 설치 실패 시 CPU 빌드 fallback
- 런타임 디렉터리와 신규 `.secrets.json` 생성
- 선택적으로 모델 번들 배치
- OpenSlide/libvips/DICOM/PyTorch 및 필수 모델 사전 점검
- 소유자 전용 `.env.postgres`와 임의 DB 비밀번호 자동 생성
- 선택한 PostgreSQL 영구 서비스 시작, Alembic 스키마 적용 및 연결 점검
- 기존 환경에 남아 있는 Motor/PyMongo 제거
- 요청 시 Philips 전용 Conda 환경 생성과 SDK smoke test

Linux에서 Docker 없이 PostgreSQL 18을 직접 설치하려면 다음처럼 native 모드를 선택한다.
별도 `mediauto-postgres` Conda 환경, `postgres_data/` 데이터 디렉터리와
`mediauto-postgresql.service` 사용자 systemd 서비스가 자동 구성된다.

```bash
export MEDIAUTO_POSTGRES_MODE=native
./install.sh
```

기본값은 `docker`이며 외부 DB는 `external`을 사용한다. Windows의 자동 native 관리는
지원하지 않으므로 Docker 또는 별도로 설치한 PostgreSQL의 외부 연결을 사용한다.

Philips iSyntax 지원은 메인 환경과 분리된다. Linux SDK는 `philips-sdk-py38`(Python 3.8), Windows SDK는 `philips-sdk-py37`(Python 3.7)을 사용한다. SDK는 Git에 포함되지 않으며, 라이선스 문서를 직접 확인한 후에만 다음처럼 설치한다.

```bash
export MEDIAUTO_ENABLE_PHILIPS=1
export MEDIAUTO_PHILIPS_SDK_SOURCE=/secure/Philips_SDK
export MEDIAUTO_ACCEPT_PHILIPS_EULA=1
./install.sh
```

`MEDIAUTO_ACCEPT_PHILIPS_EULA=1`은 사용자가 해당 SDK EULA를 검토하고 동의했다는 명시적 표시이며 설치 스크립트가 임의로 설정하지 않는다.

운영 자동화에서 누락된 DB나 모델을 오류로 처리하려면 다음 변수를 사용한다.

```bash
export MEDIAUTO_STRICT_DB=1
export MEDIAUTO_STRICT_MODELS=1
```

빈 PostgreSQL에는 설치 과정에서 아래 기본 관리자가 자동 생성된다. 운영 환경에서는 최초 로그인 직후 비밀번호를 변경해야 한다. 환경변수를 지정하면 기본 관리자 정보를 덮어쓸 수 있다.

```bash
export MEDIAUTO_BOOTSTRAP_ADMIN_ID=admin
export MEDIAUTO_BOOTSTRAP_ADMIN_PASSWORD='urban12!@'
export MEDIAUTO_BOOTSTRAP_ADMIN_NAME='Administrator'
./install.sh
```

관리자 환경변수를 사용하지 않으면 ID `admin`, 이름 `Administrator`와 배포 기본 비밀번호로 생성된다. DB에 사용자가 이미 있으면 기본 관리자 생성은 건너뛴다.

### 2. 데이터베이스 수동 시작이 필요한 경우

```bash
docker compose --env-file .env.postgres -f compose.postgres.yml up -d
```

### 3. 환경 변수 (모두 선택 — 미설정 시 기본값 또는 `.secrets.json` 자동 생성)

| 변수 | 기본값 | 설명 |
| ---- | ------ | ---- |
| `POSTGRES_DEPLOYMENT` | `docker` | 실제 구성 결과: `docker`, Linux `native`, 또는 `external` |
| `POSTGRES_URI` | 설치 시 자동 생성 | PostgreSQL 연결 문자열 |
| `POSTGRES_POOL_SIZE` / `POSTGRES_MAX_OVERFLOW` | 10 / 20 | PostgreSQL 기본 연결 수와 추가 연결 상한 |
| `JWT_SECRET_KEY` | `.secrets.json` 자동 생성 | 운영에서는 secret manager 로 주입 |
| `FIELD_ENCRYPTION_KEY` | `.secrets.json` 자동 생성 | AES-256-GCM 키 |
| `AUTH_PEPPER` | `.secrets.json` (legacy 또는 신규) | bcrypt pepper |
| `MEDIA_SIGNING_KEY` | JWT 키에서 파생 | 미디어 티켓 전용 키 (선택) |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | 360 | Access Token 수명 |
| `REFRESH_TOKEN_EXPIRE_DAYS` | 7 | Refresh Token 수명 |
| `MAX_UPLOAD_BYTES` | 20 GB | 단일 파일 업로드 상한 |
| `JPEG_CONVERSION_QUALITY` | 100 | JPG를 pyramidal TIFF로 변환할 때 내부 JPEG 압축 품질 |
| `TILE_CACHE_QUOTA_BYTES` | 1 TB | 타일 디스크 쿼터 (0 이면 janitor 비활성) |
| `CORS_ORIGINS` | "" (same-origin) | 쉼표 구분 origin 목록 |
| `TRUSTED_PROXIES` | "" (헤더 무시) | 신뢰 프록시 IP — `X-Forwarded-For` 인정 조건 |
| `BLOCKED_IPS` | "" | 추가 차단 IP/CIDR 목록. `207.175.151.181`은 기본 차단됨 |
| `MEDIAUTO_404_RATE_LIMIT_MAX` | 30 | 비-API 경로에서 1분 동안 허용할 404 응답 수 |
| `MEDIAUTO_404_RATE_LIMIT_WINDOW_SECONDS` | 60 | 반복 404 제한 윈도우(초) |
| `MEDIAUTO_CONDA_ENV` | `medicus-saas` | 설치·실행에 사용할 Conda 환경 이름 |
| `MEDIAUTO_POSTGRES_MODE` | `docker` | PostgreSQL 설치 방식: `docker`, Linux `native`, `external` |
| `MEDIAUTO_POSTGRES_CONDA_ENV` | `mediauto-postgres` | native PostgreSQL 18 전용 Conda 환경 |
| `MEDIAUTO_POSTGRES_DATA_DIR` | `postgres_data` | native PostgreSQL 영구 데이터 디렉터리 |
| `MEDIAUTO_POSTGRES_EXTERNAL` | 0 | `1`이면 Docker 대신 미리 지정한 외부 `POSTGRES_URI` 사용 |
| `MEDIAUTO_MODEL_SOURCE` | "" | AI 모델 디렉터리 또는 ZIP/TAR 번들 경로 |
| `MEDIAUTO_STRICT_DB` / `MEDIAUTO_STRICT_MODELS` | 0 | 초기 점검 실패를 설치 오류로 처리 |
| `MEDIAUTO_BOOTSTRAP_ADMIN_*` | `admin` / 배포 기본 비밀번호 / `Administrator` | 빈 DB의 최초 관리자 자동 생성 정보 |
| `MEDIAUTO_ENABLE_PHILIPS` | 0 | 별도 Philips iSyntax 환경 설치 활성화 |
| `MEDIAUTO_PHILIPS_SDK_SOURCE` | "" | 라이선스가 있는 Philips SDK 폴더 또는 압축파일 |
| `MEDIAUTO_ACCEPT_PHILIPS_EULA` | 0 | 사용자가 Philips SDK EULA를 검토·동의했음을 명시 |
| `PHILIPS_CONDA_ENV` | OS별 기본값 | Linux `philips-sdk-py38`, Windows `philips-sdk-py37` |
| `MODEL_DIR` | `backend/model` | AI 모델 저장 경로(외부 읽기 전용 볼륨 지정 가능) |
| `UPLOAD_DIR` / `TILES_DIR` / `AI_RESULTS_DIR` | `backend/uploads,tiles,ai_results` | 캐시 위치 오버라이드 |

### 4. 서버 시작

```bash
./start.sh
```

Windows에서는 `start.bat`를 실행한다. 기본 주소는 `http://localhost:8092`이며 `MEDIAUTO_HOST`, `MEDIAUTO_PORT`, `MEDIAUTO_CONDA_ENV`로 변경할 수 있다.

## 인증 시스템

### RBAC 역할

| 역할 | 관리자 페이지 | AI 분석 | Annotation 저장 | 폴더 설정 | 슬라이드 조회 |
| ---- | :-----------: | :-----: | :-------------: | :-------: | :-----------: |
| `admin`  | ✅ | ✅ | ✅ | ✅ | ✅ |
| `doctor` | ❌ | ✅ | ✅ | ✅ | ✅ |
| `viewer` | ❌ | ❌ | ❌ | ❌ | ✅ |

> `technician` 역할은 폐지되었다. 기존 사용자는 startup 마이그레이션에서 `viewer` 로 자동 downgrade.
> `viewer` 제한은 백엔드 `require_not_viewer` 의존성 + 프론트엔드 `body.role-viewer` 게이팅으로 이중 적용.

### API 엔드포인트 (요약)

전체 일람은 [docs/FEATURES.md 부록 A](docs/FEATURES.md) 참조.

| Method | Path | 설명 |
|--------|------|------|
| GET | `/api/version` | 현재 제품 버전 메타데이터 |
| GET | `/api/version-history` | CHANGELOG 기반 전체 릴리스 이력 |
| POST | `/api/auth/register` | 회원가입 — 첫 사용자만 즉시 admin, 이후엔 `pending` |
| POST | `/api/auth/login` | 아이디/비밀번호 로그인 (+ TOTP 코드, geo enrichment 자동) |
| POST | `/api/auth/refresh` | 토큰 갱신 (CAS rotation + reuse 탐지 + 5분 grace) |
| POST | `/api/auth/logout` | 모든 세션 폐기 |
| POST | `/api/auth/change-password` | 비밀번호 변경 — 모든 세션 폐기 |
| GET | `/api/auth/media-ticket` | 미디어용 단기 HMAC 티켓 발급 |
| POST | `/api/auth/mfa/setup` | TOTP 시드 발급 + otpauth URI |
| POST | `/api/auth/mfa/verify` | 첫 코드 검증 → MFA 활성 |
| POST | `/api/auth/mfa/disable` | MFA 비활성 |
| GET | `/api/users/list` | 사용자 목록 (admin) |
| POST | `/api/users/approve` / `reject` | 가입 승인/거부 (admin, before/after 감사) |
| POST | `/api/users/role` / `toggle-active` / `unlock/{id}` | 역할/활성/잠금 (admin) |
| GET | `/api/users/audit-logs/verify-chain` | HMAC 체인 무결성 검증 (admin) |
| GET | `/api/users/activity/logins` / `{id}/activity` | 로그인·슬라이드·AI 활동 (admin) |
| GET | `/api/slides/{id}/verify-integrity` | SHA-256 체크섬 재계산 |

### 로그인·세션 정책

- **로그인 ID**: 4~30자, 영문/숫자/언더스코어만 허용 (`^[a-zA-Z0-9_]{4,30}$`)
- **비밀번호**: bcrypt cost=12 + pepper, 8자 이상 (대/소/숫/특수문자 모두 포함)
- **계정 잠금**: 5회 실패 → 30분 잠금 (시간 경과 시 자동 해제)
- **계정 열거 방지**: 비밀번호 검증을 먼저, 승인 상태 검증은 그 다음
- **Refresh Token**: 1회 사용 후 교체 (CAS rotation), 알 수 없는 토큰 재사용 → 사용자 전체 세션 폐기. 5분 grace window 로 모바일 백그라운드 탭 대응
- **이미지 URL**: JWT 노출 금지. `<img src>` 는 `?mt=<10분 HMAC 티켓>` 으로 인증
- **감사 로그**: 로그인 성공/실패/잠금, 비밀번호 변경, MFA 활성/실패, refresh 재사용 탐지 등 모든 보안 이벤트 + 모든 관리자 변경 작업 (before/after 포함)

## 운영 가이드

### 보안 체크리스트 (배포 전)

- [ ] 원격 `POSTGRES_URI`에 전용 계정과 TLS 적용
- [ ] `JWT_SECRET_KEY` / `FIELD_ENCRYPTION_KEY` / `AUTH_PEPPER` 를 secret manager 에서 환경변수로 주입
- [ ] `.secrets.json` 권한 0600 + 백업 (단, 일반 백업과 분리 보관)
- [ ] CORS `CORS_ORIGINS` 화이트리스트
- [ ] 리버스 프록시 TLS + HSTS + CSP 헤더
- [ ] `TRUSTED_PROXIES` 에 실제 프록시 IP 등록 (외부 노출 시 빈 값 유지)
- [ ] 첫 admin 생성 직후 `/register` 접근을 리버스 프록시에서 차단하거나 신중히 운영
- [ ] PostgreSQL 자동 백업과 정기 복구 훈련

자세한 내용은 [docs/SECURITY.md](docs/SECURITY.md) 의 11/13장 참조.

### 알려진 한계

- **DB 미연결 시 서비스 제한** — PostgreSQL 연결 실패 시 영구 데이터 기능이 정상 동작하지 않는다. 서비스 헬스체크와 재시작 정책이 필요하다.
- **Rate Limit 인메모리** — 단일 프로세스 전제. 멀티 프로세스 배포 시 Redis 등 외부 store 필요.
- **CPU 파티셔닝은 Linux 전용** — `os.sched_setaffinity` 미지원 OS 에선 noop fallback.
- **AES-GCM 필드 암호화는 검색 불가** — 인덱스 검색이 필요한 필드는 별도 HMAC 컬럼 필요.

## 코드 규칙

`.claude/CLAUDE.md` 참조 — Type-Prefix Naming 엄수.

- **변수**: `str_` / `int_` / `float_` / `bool_` / `list_` / `dict_` / `set_` / `tuple_` / `dt_` / `np_` / `df_` / `ser_` / `tensor_` / `model_` / `path_` / `plt_` / `obj_`
- **클래스**: `PascalCase` (접두어 없음)
- **상수**: `SCREAMING_SNAKE_CASE` (접두어 없음)
- **금지**: 가변 기본 인자(`[]`/`{}`), C-style `m_`/`g_` 접두어, 전역 변수 남용
- **작업 로그**: 주요 변경은 `claudy_log.md` 에 누적 기록

## 추가 문서

- [docs/README.md](docs/README.md) — 문서 목차와 읽는 순서
- [docs/PRODUCT_BROCHURE.md](docs/PRODUCT_BROCHURE.md) — 제품 소개서
- [docs/USER_GUIDE.md](docs/USER_GUIDE.md) — 사용자 가이드 + IFU 초안
- [docs/FEATURES.md](docs/FEATURES.md) — 전체 기능 명세 (사용자/내부 동작)
- [docs/DATABASE.md](docs/DATABASE.md) — PostgreSQL 테이블·인덱스·저장 범위
- [docs/POSTGRESQL_MIGRATION.md](docs/POSTGRESQL_MIGRATION.md) — PostgreSQL 단독 운영과 백업 절차
- [docs/SECURITY.md](docs/SECURITY.md) — 인증·인가·암호화·감사 로그·운영
- [docs/COMPLIANCE_STATUS.md](docs/COMPLIANCE_STATUS.md) — 의료기기 SW 규격 충족 현황
- [docs/color_match_analysis.md](docs/color_match_analysis.md) — Hamamatsu NDP 색 매칭 분석


### 홈 비교 이미지 준비

`backend/scripts/build_review_snapshots.py`가 서버에 등록된 슬라이드의 원본 타일과 해당 슬라이드에 저장된 검출 결과, Precise 확률 히트맵, 가상염색 타일을 읽습니다. 홈은 미리 만든 WebP만 인증 후 요청합니다. 미리보기는 `AI_RESULTS_DIR/.home-previews/`에 저장되며 공개 정적 파일에 포함하지 않습니다.

백엔드 환경에서 PostgreSQL 설정과 데이터 경로를 불러온 뒤 실행합니다. 렌더링에는 Node.js, playwright-core와 Chrome이 필요합니다. 기본 브라우저 경로는 `/usr/bin/google-chrome`이며 `CHROME_BIN`으로 지정할 수 있습니다.

```bash
cd backend
npm install --prefix "$HOME/.local/share/mediauto-preview" playwright-core@1.66.1
export NODE_PATH="$HOME/.local/share/mediauto-preview/node_modules"
python scripts/prepare_precise.py
python scripts/build_review_snapshots.py
```

특정 결과만 다시 준비할 때는 `python scripts/build_review_snapshots.py pd-stomach pd-kp`처럼 항목을 지정합니다. 항목별 프로젝트와 모델은 `app/review_examples.py`의 `EXAMPLES`, 제품별 슬라이드와 중심 타일은 같은 파일의 `FIELDS`에서 관리합니다. 지정하지 않은 항목에는 `app/product_covers.py`의 `COVERS`를 사용합니다. 원본·결과 파일의 크기나 수정 시각이 달라지면 비교가 비활성화되므로 해당 항목을 다시 준비합니다. Quanti 및 Precise 결과 WebP에는 렌더링에 사용한 클래스명과 색상을 MCLS 청크로 저장합니다. 색상 설정 변경 후 스크립트를 다시 실행하면 이미지와 범례가 함께 갱신됩니다. 미리보기를 교체할 때 서버를 재시작할 필요는 없습니다.

### Precise HE 모델과 결과

현재 제공된 두 파일은 파일명과 실제 장기가 서로 바뀌어 있습니다. `MODEL_DIR`의 원래 파일명을 유지합니다. `app/ai_pipelines/precise_he.py`에서 SHA-256, 출력 채널 수와 모델 구조를 확인합니다. 가중치를 교체할 때는 매핑과 해시를 함께 검토하세요.

| 모음 | 제품 | 가중치 | 배경 포함 클래스 |
| --- | --- | --- | --- |
| HnE(BR) | Precise Breast HE | Precise_Stomach_HE.pt | 7 |
| HnE(ST) | Precise Stomach HE | Precise_Breast_HE.pt | 10 |

[NIPA 유방](https://github.com/Leeyoungsup/NIPA_model/blob/HEAD/BR_segmentation/Breast_predict.ipynb)과 [위](https://github.com/Leeyoungsup/NIPA_model/blob/HEAD/ST_segmentation/Stomach_predict.ipynb) 예측 코드를 참고했습니다. DeepLabV3+와 EfficientNet-B7 조합은 segmentation-models-pytorch 0.5.0에서 확인했습니다. 현재 등록된 두 스캐너에 맞춰 0.245 µm/px 미만에서는 2024px, 이상에서는 1791px 크기의 원본 RGB 패치를 1024px로 리사이즈하고 255로 나눕니다. 다른 해상도는 별도 검증이 필요합니다. 표시용 색상 보정은 추론에 적용하지 않습니다. Quanti HE처럼 패치를 약 40% 겹치게 배치하고, 클래스별 softmax 확률을 원본 약 32px 단위로 평균 풀링한 뒤 가우시안 가중치(σ=0.3)로 합칩니다. 각 위치의 누적 가중치로 나눈 뒤 배경을 제외한 개별 클래스와 종양 3종 합산 확률을 JET 히트맵으로 저장합니다. 확률을 8비트로 양자화해 투명도에 적용하며 뷰어 기본 불투명도는 75%입니다. BF16을 지원하는 CUDA 장치에서는 혼합 정밀도로 추론하고 확률 누적은 FP32로 수행합니다.

`prepare_precise.py`는 두 모음의 대표 슬라이드부터 처리하며 원본과 모델이 동일한 결과는 재사용합니다. 결과는 `AI_RESULTS_DIR/Precise HE Heatmap/`에 저장하며 기존 `Precise HE/` 분할 결과는 유지합니다. 홈 이미지만 갱신하려면 `python scripts/build_review_snapshots.py precise-stomach precise-breast`를 실행합니다.
