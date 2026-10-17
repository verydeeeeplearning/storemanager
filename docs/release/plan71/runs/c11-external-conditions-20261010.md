# P71-C11 의존성·외부환경·연동 조건 확인 (읽기 전용)

작성일 2026-10-10. 대상 W: `C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저` (후보 p71-claude-c01-cand4). W 파일은 수정하지 않았고, DB·네트워크·계정 조회는 하지 않았습니다. `.env` 값은 읽지 않았고 `.env.example`의 변수 이름만 확인했습니다.

작성 상태: 완료 (1~5절)

## 1. 실제 설치본 대 pyproject 하한

확인 방법: W에서 `uv run --frozen --no-sync python`으로 `importlib.metadata`를 조회했고, `uv.lock`을 tomllib으로 읽어 대조했습니다. 해석기는 Python 3.13.12, uv 0.12.0입니다. `pyproject.toml`과 `uv.lock`은 HEAD(e036b9b1)와 차이가 없습니다(`git diff --stat HEAD` 결과 없음).

### 1.1 pyproject 직접 의존 25개 (설치본 = 잠금본)

| 패키지 | pyproject 제약 | uv.lock | 설치본 | 판정 |
|---|---|---|---|---|
| langchain | >=1.3,<2 | 1.3.15 | 1.3.15 | 일치 |
| langchain-core | >=1.4,<2 | 1.5.4 | 1.5.4 | 일치 |
| langgraph | >=1.2,<2 | 1.2.11 | 1.2.11 | 일치 |
| langgraph-checkpoint-postgres | >=3.1,<4 | 3.1.0 | 3.1.0 | 일치 |
| deepagents | ==0.7.5 | 0.7.5 | 0.7.5 | 정확 고정 |
| langfuse | >=4.14.4,<5 | 4.14.4 | 4.14.4 | 하한과 같음 |
| langchain-mcp-adapters | >=0.3,<0.4 | 0.3.0 | 0.3.0 | 일치 |
| langchain-deepseek | >=1,<2 | 1.1.0 | 1.1.0 | 일치 |
| langchain-tavily | >=0.2.18,<0.3 | 0.2.18 | 0.2.18 | 하한과 같음 |
| mcp | >=1.29,<2 | 1.29.0 | 1.29.0 | 하한과 같음 |
| openai | >=2,<3 | 2.54.0 | 2.54.0 | 일치 |
| fastapi | >=0.135 | 0.138.0 | 0.138.0 | 일치 |
| uvicorn[standard] | >=0.34 | 0.49.0 | 0.49.0 | 일치 |
| psycopg[binary] | >=3.2 | 3.3.4 | 3.3.4 | 일치 |
| psycopg-pool | >=3.2,<4 | 3.3.1 | 3.3.1 | 일치 |
| opentelemetry-sdk | >=1.20 | 1.43.0 | 1.43.0 | 일치 |
| opentelemetry-exporter-otlp-proto-http | >=1.20 | 1.43.0 | 1.43.0 | 일치 |
| google-cloud-storage | >=2.19,<4 | 3.13.1 | 3.13.1 | 일치 |
| google-auth[requests] | >=2.40,<3 | 2.55.0 | 2.55.0 | 일치 |
| httpx | >=0.27,<1 | 0.28.1 | 0.28.1 | 일치 |
| Pillow | >=12.2,<13 | 12.3.0 | 12.3.0 | 일치 |
| PyJWT[crypto] | >=2.10,<3 | 2.13.0 | 2.13.0 | 일치 |
| cryptography | >=49,<50 | 49.0.0 | 49.0.0 | 일치 |
| jsonschema, python-dotenv | >=4.26,<5 / >=1.1,<2 | 4.26.0 / 1.2.2 | 4.26.0 / 1.2.2 | 일치 |

### 1.2 전이 의존 또는 미설치 (PLAN71이 직접 쓰는 패키지)

| 패키지 | uv.lock | 설치본 | 판정과 영향 |
|---|---|---|---|
| langsmith | 0.10.18 | 0.10.18 | pyproject에 직접 의존이 없고 langchain-core 경유 전이 의존입니다. `src/`가 이미 langsmith를 참조합니다(`runtime_trace.py`, `observability.py`, `parts.py`, `eval_automation.py` 등 6개 파일). C03에서 직접 import를 늘리면 AGENTS.md 규칙 4와 langfuse 하한 주석의 관례에 따라 직접 의존과 하한을 명시할 필요가 있습니다(추정, 결정은 C03 담당). |
| langgraph-sdk | 0.4.2 | 0.4.2 | 전이 의존. Agent Server 클라이언트 용도이며 직접 의존이 아닙니다. |
| langgraph-checkpoint / langgraph-prebuilt | 4.1.1 / 1.1.0 | 4.1.1 / 1.1.0 | 전이 의존, 일치. |
| langchain-anthropic / langchain-openai / langchain-google-genai | 1.5.6 / 1.5.0 / 4.3.3 | 같음 | 전이 의존(deepagents 경유 추정). 직접 의존이 아니므로 실제 provider 사용 약속의 근거가 되지 않습니다. |
| langgraph-api | 없음 | 미설치 | 평가용 Agent Server는 별도 배포 의존성으로 검증하고 고정해야 합니다(`docs/design/adlc-engine-application-design-20261010.md:53`). 현재 어떤 버전도 확인되지 않았습니다. |
| langgraph-cli, langgraph-runtime-inmem | 없음 | 미설치 | 같은 사유. 로컬 `langgraph dev` 재현도 현재 환경에서는 불가합니다. |
| openevals, agentevals | 없음 | 미설치 | 사용 여부는 C05가 정합니다. 현재 평가는 자체 `experiment_gate`를 사용합니다. |
| e2b, daytona, supabase | 없음 | 미설치 | 해당 연동이 필요하면 별도 의존성 추가 결정이 필요합니다. |

### 1.3 SDK 접합부 (기존 조사 `docs/release/plan71/recon/sdk-api-20261010.md` 재확인)

기존 조사의 버전(LangChain 1.3.15, core 1.5.4, LangGraph 1.2.11, DeepAgents 0.7.5, LangSmith 0.10.18, langgraph-sdk 0.4.2)은 이번 조회와 일치합니다. 이 조사는 SDK 시그니처 확인이며 Client 생성·네트워크·배포를 수행하지 않았으므로 실제 LangSmith 계정·project 증거가 아닙니다.

### 1.4 Python 버전 메모

`requires-python = ">=3.12"`이고 잠금본도 `>=3.12`입니다. 이 PC의 해석기는 3.13.12입니다. 배포 이미지의 Python 버전은 이번 조회 범위 밖이어서 미확인입니다.

## 2. 연동 후보 37개 단계 판정

### 2.1 판정 기준

네 단계를 각각 따로 판정합니다. 기호는 O(근거 확인), 부분(일부만 확인), X(근거 없음)입니다.

| 단계 | 기준 |
|---|---|
| 조사 | 공급자 공식 문서를 확인했다는 기록이 레포에 있고 날짜가 있음. 기록이 있어도 PLAN71은 확인일을 다시 남기도록 요구하므로(feature-work-packages.md:1103) '재확인 필요'를 함께 적습니다. |
| 계약 | 공급자별 포트·DTO·value object·매퍼가 `src/`에 있음. 공통 MCP 허용목록 런타임은 공급자별 계약으로 세지 않습니다. |
| 로컬 | 대역 또는 로컬 PG로 계약을 검증한 시험이 있음. 시험 파일이 있어도 통과 기록을 확인하지 못했으면 '파일만 확인'으로 적습니다. |
| 실제품 | 실제 공급자 계정·키로 수신 또는 호출을 확인한 기록이 있음. 이번 조사에서는 어떤 계정·키도 조회하지 않았으므로 현재 후보 기준으로 확인된 항목은 0건입니다. |

기본 전제는 세 가지입니다. 첫째, 대장의 37개 항목은 모두 `research_status=not_started`, `supported_in_product=false`이고 `hold`는 4건(CONN-KR-05, CONN-KR-06~08)만 있습니다(implementation-status.json:4557 이하). 둘째, 37개 모두 '지원 약속'이 아닙니다(feature-work-packages.md:1061). 셋째, 2026-09-06 외부 연동 조사(REMAINING_WORK_20260906.md:992 이하)는 PLAN_70 Phase 2(2026-10-07)에서 삭제된 코드를 전제로 한 항목이 있어, 아래 판정은 현재 W의 파일 목록(`src/infrastructure/drivers/`)을 직접 확인해 보정했습니다. 현재 드라이버는 bizinfo, law, naver_local_search, pos_sales(매퍼만), notify(인앱만), payment_gateway, toss_billing, recurring_billing, web_upload, credential_transport, onboarding_mock입니다.

### 2.2 해외 SaaS 17개 (global-1 ~ global-17)

| ID | 공급자 | 조사 | 계약 | 로컬 | 실제품 | 필요한 외부 조건 | 담당 |
|---|---|---|---|---|---|---|---|
| global-1~15 | Asana, Box, Canva, Dropbox, Figma, Granola, HighLevel, Intuit QuickBooks, Klaviyo, Lovable, Notion, Shopify, Slack, Stripe, Zoom | X | X | X | X | 공급자별 고객 계정, OAuth 앱 등록·심사 여부, 읽기·쓰기 scope, 비용, 데이터 이동 지역. 어느 것도 확인하지 못했습니다. | 사용자 결정: 15개 중 실제로 지원할 공급자 선택(docs/design/agent-manager-smb-expansion.md:36이 '모든 서비스를 연결할 필요는 없다'고 적음). |
| global-16 | Facebook 사업 계정 | X | X | X | X | Meta 앱 등록·심사, 사업 계정 권한 | 사용자 결정, Meta 앱 심사 대기 |
| global-17 | Instagram 사업 계정 | 부분 | 부분 | 부분 | X | Meta 앱 심사(`instagram_content_publish`), 사업 계정 연결. API 게시는 Reels 90초 초과를 지원하지 않음. | 사용자 결정, Meta 앱 심사 대기 |

근거 파일:줄은 다음과 같습니다.

- 후보명의 출처는 Meta 발표 목록이며 API 문서가 아닙니다: docs/design/agent-manager-smb-expansion.md:34.
- 공급자별 포트·DTO는 없고 공통 허용목록 런타임만 있습니다: src/infrastructure/composition/runtime.py:691(`build_secure_mcp_runtime_from_env`, `MCP_MANIFEST_JSON` 필요), src/infrastructure/mcp/secure_runtime.py. 이 런타임은 '검토된 MCP를 허용하는 틀'이며 특정 공급자의 지원을 뜻하지 않습니다.
- Slack, Stripe, Notion 등 15개 이름은 `src/`·`scripts/`·`test/`에서 0건입니다(고유명 grep). Stripe는 오해하기 쉽습니다. 이 레포의 결제는 토스페이먼츠 빌링키(src/infrastructure/drivers/toss_billing.py:1, payment_gateway.py:1)이며 Stripe 코드는 없습니다.
- Instagram 조사: docs/specs/내가게매니저_데이터소스_리서치_v1.0.md:349(2026-06-19 확인, Reels 90초 제약, 앱심사). 재확인 필요.
- Instagram 계약: `InstagramSchedule` src/domain/entities/phase2_growth.py:207, `schedule_instagram` src/application/use_cases/phase2_growth.py:166(내부 예약만). 외부 게시 함수 `publish_instagram`은 PLAN_70 Phase 2에서 삭제됨(같은 파일 :3). src/infrastructure/api/growth.py:5가 Google/Meta/Kakao 어댑터를 노출하지 않는다고 명시.
- Instagram 로컬: test/unit/phase2/test_growth.py가 `InstagramSchedule`을 참조함(파일만 확인, 통과 기록은 이번에 확인하지 않음).

### 2.3 국내 연동 12개 (CONN-KR-01 ~ 12)

공식 문서 확인 상태의 출처는 docs/release/plan68/expanded-acceptance-matrix.json의 `connector_inventory`(:350 이하)입니다. 11개가 `official_docs_status=reviewed_in_research_20261004`, 1개(CONN-KR-12)가 `not_reviewed`입니다. 다만 그 조사 원본(공식 페이지 발췌)은 레포에서 찾지 못했고 상태 값만 있습니다. 따라서 '조사'는 부분으로 적고 확인일 재기록이 필요합니다.

| ID | 공급자 | 조사 | 계약 | 로컬 | 실제품 | 필요한 외부 조건 | 담당 / 보류 |
|---|---|---|---|---|---|---|---|
| CONN-KR-01 | 네이버 스마트스토어 | 부분 | X | X | X | 커머스솔루션 입점 심사, 판매자 계정, 앱 키. 판매자 ID·비밀번호 수집은 연결 방식으로 금지(matrix.json:352 notes). | 사용자 결정(입점 신청). PLAN_69:203은 첫 검증을 정산 내보내기 파일로 하도록 정함. |
| CONN-KR-02 | 네이버 스마트플레이스 | 부분 | X | X | X | 솔루션 제휴 계약. 예약·리뷰·업체 정보 권한은 미확인(matrix.json:362). | 사용자 결정(제휴 문의). 지역검색 어댑터로 대체 금지. |
| CONN-KR-03 | 토스플레이스 | 부분 | 부분 | 부분 | X | 파트너십, 가맹점 앱 설치, Access Key/Secret. 엔드포인트는 DRAFT(pos_sales.py:27). | 사용자 결정(파트너 계약). 아래 근거 참조. |
| CONN-KR-04 | 카페24 | 부분 | X | X | X | 쇼핑몰별 OAuth 동의·scope·토큰 갱신·쿼터. 회원 자료는 PLAN66 GOV D66-07 범위 결정 뒤(matrix.json:382). | 사용자 결정(앱 등록·범위) |
| CONN-KR-05 | 쿠팡 | 부분 | X | X | X | 판매자 Open API 키, IP 허용. IP 허용이 배포 환경에 묶여 있음. | **보류 `gcp_deploy_hold_ip_allowlist`**: GCP 배포 보류 해제 뒤에만 가능(matrix.json:392). 임의 해제하지 않음. |
| CONN-KR-06 | 카카오 알림톡 | 부분 | X | X | X | 채널, 승인 템플릿, 공식 딜러 계약 | **보류 `kakao_external_hold`**(matrix.json:402) |
| CONN-KR-07 | 카카오 상담톡 | 부분 | X | X | X | 상담 솔루션 계약, 대화 수신 범위 | **보류 `kakao_external_hold`**(matrix.json:412) |
| CONN-KR-08 | 카카오 브랜드 메시지 | 부분 | X | X | X | 광고 대상·채널 심사·딜러 요건, 고객별 수신 동의 | **보류 `kakao_external_hold`**(matrix.json:422) |
| CONN-KR-09 | 팝빌 | 부분 | X | X | X | 계약·요금제, 상품별 API. 홈택스수집은 스크래핑 방식이어서 연결 설명에 표시 필요(matrix.json:432). | 사용자 결정(계약) |
| CONN-KR-10 | 이카운트 | 부분 | X | X | X | 고객 계정, 인증키, 메뉴별 입력·조회 지원 확인(matrix.json:442). 양방향 지원을 가정하지 않음. | 사용자 결정(범위). 고객 계정이 필요합니다(추정: 테스트 계정 확보 필요). |
| CONN-KR-11 | 기업마당 | O | O | O | 부분 | 공공데이터 인증키 `BIZINFO_CRTFC_KEY`(이름만 확인, 값은 조회하지 않음). 일 한도 10만(bizinfo.py:`_DEFAULT_DAILY_QUOTA`). | 담당 가능: 키가 있으면 라이브 시험 재실행. 지원사업 조회만 구현됨(matrix.json:452 notes). |
| CONN-KR-12 | 배달앱·다른 POS·예약툴·구인 서비스 | X | X | X | X | 제품별로 API 존재와 권한이 미확인. 확인 못함을 'API 없음'으로 기록하지 않음. | 사용자 결정(대상 제품 선택). 현재는 허용된 내보내기 파일·사업주 제공 파일로 준비 업무부터 검증(matrix.json:462 notes). |

CONN-KR-03(토스플레이스) 근거:

- 조사: docs/specs/내가게매니저_데이터소스_리서치_v1.0.md:352(2026-06-19, merchant/order/payment/catalog, 웹훅 지원).
- 계약: `PosProvider` src/domain/entities/phase2_foundations.py:82, 매퍼 `map_tossplace_sales` src/infrastructure/drivers/pos_sales.py, 서명 웹훅 인입 src/infrastructure/api/pos_webhooks.py(매퍼 import :47, provider 분기 :248·:839). 아웃바운드 드라이버는 PLAN_70 Phase 2에서 삭제(pos_sales.py 모듈 docstring).
- 로컬: test/unit/drivers/test_pos_sales_mapper.py, test/unit/api/test_pos_webhook_normalization.py 존재. TESTING.md는 2026-09-09~10에 test_pos_webhook_api_pg.py 13건을 기록했으나 현재 후보에서 재실행하지 않았습니다.
- 미결: 연결 행(`pos_connections`)을 만드는 제품 경로가 `src/`에 없음(`INSERT INTO pos_connections` 0건 재확인). 이 항목은 2026-09-06 조사(ext-pos-2)와 같은 상태입니다.
- 주의: 토스플레이스(POS)와 토스페이먼츠(자사 구독 결제, toss_billing.py)는 별개 제품입니다.

CONN-KR-11(기업마당) 근거:

- 조사: research v2.1 :342(2026-06-19), matrix.json:452(2026-10-04).
- 계약·로컬: `BizinfoDriver` 매퍼 src/infrastructure/drivers/bizinfo.py, 조립 src/infrastructure/composition/parts.py:1704(`build_bizinfo_driver`), egress 정책 :2185, 소스 등록 src/domain/value_objects/grant_source.py(`GRANT_SOURCES["bizinfo"]`), 시험 test/integration/test_bizinfo_fetch.py, test_grant_ingest.py.
- 실제품: 라이브 시험 test/integration/test_bizinfo_live.py, test_bizinfo_ingest_live.py, test_source_watch_live.py가 `BIZINFO_CRTFC_KEY` 없으면 skip됩니다(test_bizinfo_ingest_live.py:17). PLAN_46 §6.2e(docs/plans/PLAN_46_donor_activation.md:751 이하)는 2026-08-16에 실제 키로 실행해 마감일 형식 결함 등을 잡았다고 기록합니다. 그러므로 '과거 실키 실행 기록 있음'이며, 현재 후보(p71-claude-c01-cand4)에서의 재실행은 확인하지 못했습니다. 그래서 '부분'으로 적었습니다.
- 한계: 신청 지역·대상·첨부 정규화는 P69-G01 소유(matrix.json:452 notes).

카카오 3건(CONN-KR-06~08) 공통 근거: 카카오 드라이버는 PLAN_70 Phase 2에서 삭제(src/infrastructure/drivers/notify.py 모듈 docstring). 채널 정책의 `KAKAO_PILOT_TOPICS`가 빈 집합이어서 어떤 주제도 카카오로 나가지 않음(src/domain/services/notification_channel_policy.py:64). 외부 발신을 받는 배달 서비스도 레포에 없습니다(REMAINING_WORK_20260906.md ext-kakao-2, 2026-09-06 기록이며 재확인하지 않음). 이 조사는 보류를 변경하지 않았습니다.

### 2.4 데이터 원천 8개 (data-1 ~ data-8)

조사 출처는 docs/specs/내가게매니저_데이터소스_리서치_v1.0.md의 §11.1 '실존검증'(2026-06-19)입니다. 이 문서는 공식 페이지 존재를 확인한 기록이며, 데이터 소스 키·쿼터·약관을 현재 시점에 다시 확인한 것은 아닙니다. 확인일을 다시 남겨야 합니다.

| ID | 원천 | 조사 | 계약 | 로컬 | 실제품 | 필요한 외부 조건 | 담당 / 보류 |
|---|---|---|---|---|---|---|---|
| data-1 | K-Startup | 부분 | 부분 | X | X | 인증키 또는 프록시. 리서치 §11.1 실존검증 표에 행이 없음(:192는 후보 표에만 있음). | 담당 가능(조사부터). 사용자 결정 불필요(추정: 무료 공공 API). |
| data-2 | 소진공 상권 정보 | 부분 | X | X | X | data.go.kr 15012005 활용신청, 개발계정 월 1만건(research :343). | 담당 가능. 범위 결정(출시 범위 포함 여부)은 사용자. |
| data-3 | 기상청 날씨 | 부분 | X | X | X | data.go.kr 15084084 활용신청(research :344). | 담당 가능. 범위 결정은 사용자. |
| data-4 | 법제처 법령 근거 | 부분 | O | O | X | 법제처 식별자 `LAW_OC`, 라이브 시험은 추가로 `OPENAI_API_KEY`(임베딩, 국외이전 검토 대상)와 `KP_DATABASE_URL`(지식 플레인 DB)이 필요(test_law_ingest_live.py:3). 이름만 확인. | 담당 가능. 배포 이미지에 `run_law_ingest.py` 미탑재(REMAINING_WORK ext-pub-1, 일부 처리됨). |
| data-5 | 국세청 사업자등록 진위·상태 | 부분 | 부분 | X | X | data.go.kr 15081808, `NTS_SERVICE_KEY`(이름만 확인), 1회 100건·1일 100만건(research :345). | 사용자 결정: 온보딩 사업자 인증이 결정 D10으로 제거되어 소비자가 없음. 되살릴지 선택 필요. |
| data-6 | 국토교통부 실거래가 | 부분 | X | X | X | 인증키 활용신청(research :346). | 담당 가능. 범위 결정은 사용자. |
| data-7 | CODEF | 부분 | 부분 | 부분 | X | 유료 구독 계약(데모 3개월·일 100건, research :353), 접근 토큰 `CODEF_ACCESS_TOKEN`(이름만 확인). | 사용자 결정(계약·비용). |
| data-8 | Google Business Profile 리뷰 | 부분 | 부분 | 부분 | X | OAuth2와 관리자 승인, 쿼터·다점포 location 관리는 research :253에서 미해결로 남음. | 사용자 결정(Google 승인 절차). |

근거 파일:줄은 다음과 같습니다.

- data-1: 소스 등록 `GRANT_SOURCES["kstartup"]` src/domain/value_objects/grant_source.py:50, 정규화 value object src/domain/value_objects/driver_data.py:46(docstring에 K-Startup 명시). K-Startup 드라이버는 없음(`kstartup` 고유명이 위 2개 파일에만 등장).
- data-2, data-3: 매퍼 `region.py`·`weather.py`는 PLAN_70 Phase 2에서 삭제됨(src/infrastructure/drivers/에 파일 없음 확인, REMAINING_WORK ext-pub-3). 호출 코드 0건.
- data-4: `LawDriver` src/infrastructure/drivers/law.py, 조립 src/infrastructure/composition/parts.py:1729, egress :2178, 출력형 `LawText` src/domain/value_objects/driver_data.py:115, 시험 test/integration/test_law_driver.py, test_law_okf_ingest.py. 라이브 시험 test_law_ingest_live.py는 skipif 조건이 3개 환경값이며(:26), PLAN_46:823이 2026-08-16에 'LAW_OC를 채워도 A10 전까지 열리지 않는다'고 기록했습니다. 그 뒤 실행 여부는 확인하지 못해 실제품 단계는 X로 둡니다. 법령은 계산에 쓰지 않고 근거 인용만 합니다(law.py 모듈 docstring).
- data-5: value object src/domain/value_objects/driver_data.py:97, 포트 언급 src/domain/interfaces/ports/onboarding.py:3. `NtsBusinessDriver`와 `build_nts_business_driver`는 삭제되어 현재 `parts.py`의 `build_*driver` 정의에 없음(확인).
- data-6: 이름만 `_RESEARCH_TOOLS`에 있음(src/domain/entities/phase2_growth.py:543). 드라이버·포트 없음.
- data-7: `PosProvider`의 "codef" src/domain/entities/phase2_foundations.py:82, 매퍼 `map_codef_card_sales` src/infrastructure/drivers/pos_sales.py, 웹훅 분기 src/infrastructure/api/pos_webhooks.py:248, 시험 test/unit/drivers/test_pos_sales_mapper.py. 아웃바운드 드라이버는 삭제됨.
- data-8: `ReviewPlatform`의 "google" src/domain/entities/phase2_growth.py:13, 서명 웹훅 인입 `PostgresReviewWebhookService` src/infrastructure/api/review_webhooks.py(모듈 docstring: 실 PG 통합시험 10건, 2026-08-29), 하니스 센서 test/harness/test_review_webhook_wiring.py. `review_connections` 행을 만드는 제품 경로는 `src/`에 없음(`INSERT INTO review_connections` 0건 재확인). 답글 게시 함수 `publish_google_reply`는 삭제됨(phase2_growth.py:3).

### 2.5 단계별 집계 (37개)

| 단계 | 근거 확인(O) | 부분 | 없음(X) |
|---|---|---|---|
| 조사 | 1 (CONN-KR-11) | 19 (CONN-KR-01~10, data-1~8, global-17) | 17 (global-1~16, CONN-KR-12) |
| 계약 | 2 (CONN-KR-11, data-4) | 6 (global-17, CONN-KR-03, data-1, data-5, data-7, data-8) | 29 |
| 로컬 | 2 (CONN-KR-11, data-4) | 4 (global-17, CONN-KR-03, data-7, data-8) | 31 |
| 실제품 | 0 | 1 (CONN-KR-11: 2026-08-16 과거 실키 실행 기록, 현재 후보 재실행 미확인) | 36 |

현재 후보 기준으로 '실제품 검증 완료'로 표시할 수 있는 항목은 0건입니다. 보류 4건(CONN-KR-05, 06, 07, 08)은 조사 단계도 보류 해제 전까지 진행하지 않는 것으로 기록하되, 공식 문서 조사 자체는 보류와 무관하게 할 수 있는지 사용자 결정이 필요합니다(보류가 '실제 연동·배포 접촉'만 막는지, 조사까지 막는지 문서에 명시가 없음).

## 3. 64개 기능별 외부 조건 표

대장의 `feature_tasks[].external_condition`은 64개 모두 `not_assessed`, reason null, evidence 빈 목록입니다. 아래 표는 그 칸을 채울 근거를 정리한 것입니다.

### 3.1 모든 기능에 걸리는 공통 조건

ADLC·LangSmith·Engine을 모든 기능에 적용하므로 아래 5개는 64개 기능에 공통입니다. 기능별 표에서는 '공통만'이라고 적고 반복하지 않습니다.

| 번호 | 공통 조건 | 4절 대응 항목 |
|---|---|---|
| G-1 | LangSmith 조직·workspace·region·project·credential 이름 | ENV-LS-ORG-REGION-PROJECT, ENV-LS-CREDENTIAL |
| G-2 | 모델 provider 키와 기능별 모델·평가 예산 | ENV-MODEL-PROVIDER-KEYS, ENV-BUDGET |
| G-3 | 평가용 격리 DB·스토리지 fixture | ENV-EVAL-DB-STORAGE |
| G-4 | Engine 사용 권한(일반 분석 또는 베타 재현) | ENV-ENGINE-ACCESS |
| G-5 | 실제 자료 사용 시 목적·보존·삭제 조건(합성 자료 평가는 해당 없음) | ENV-DATA-DISCLOSURE-D14, ENV-RETENTION-DELETE |

구분 기준은 세 가지입니다. '공통만'은 공통 조건 외에 외부 서비스·계정·승인이 필요하다는 근거를 찾지 못한 경우입니다. 이 판정은 '추정'이며, 대장에서 `not_applicable_with_evidence`로 올리려면 검토자 지정과 코드 근거 확인이 필요하다고 판단해 모두 `not_assessed`로 제안합니다. '있음'은 근거 문서나 코드로 추가 조건을 확인한 경우입니다. '미확인'은 근거 자체가 없어 이유를 적은 경우입니다.

### 3.2 기능별 표

| 기능 | 제목 | 구분 | 외부 조건 내용 | 근거 또는 미확인 이유 | 제안 상태 |
|---|---|---|---|---|---|
| P71-F001 | 지속 대화와 질문·업무 접수 | 공통만 | 추가 외부 조건 없음(추정). 기존 대화·멱등 접수·현재 권한 API가 정본. | ledger hard_contracts '기존 대화·멱등 접수·현재 권한'; 검토자 확인 전이므로 not_applicable_with_evidence로 올리지 않음. | not_assessed |
| P71-F002 | 목표 계획과 업무 묶음·진척 | 공통만 | 추가 외부 조건 없음(추정). 내부 003·005 선행. | ledger completion_dependencies | not_assessed |
| P71-F003 | 반복 책임과 아침 점검 | 있음 | 로컬 구현은 외부 조건 없음. 앱 종료 뒤 실제 자동 수행의 운영 인수에는 worker·Scheduler 배포가 필요하고 이는 GCP 접촉 보류에 종속. | docs/plans/PLAN_62_production_platform_v2.md:193(D62-12), docs/operations/REMAINING_WORK_20260906.md:1406(8.5). 운영 인수 시점만 해당(추정). | not_assessed |
| P71-F004 | 새 자료·응답·예약에 따른 앱 밖 후속 수행 | 있음 | F003과 같음. 새 자료의 원천(예약·지원 원천)은 해당 공급자 조건을 상속. | REMAINING_WORK_20260906.md:1406(8.5); 원천별 조건은 2절 참조 | not_assessed |
| P71-F005 | 근거 있는 결과·사람 확인·완료 | 공통만 | 추가 외부 조건 없음(추정). 사람의 실제 판정은 별도 증거. | ledger effect_policy | not_assessed |
| P71-F006 | 승인·수정·중지·인계·충돌 질문 | 공통만 | 추가 외부 조건 없음(추정). 평가에서는 시험 adapter로 외부 효과를 차단. | ledger effect_policy | not_assessed |
| P71-F007 | 활동 이력과 통합 화면 | 공통만 | 추가 외부 조건 없음(추정). | ledger hard_contracts | not_assessed |
| P71-F008 | 매장 사실·선호 기억과 정정·삭제 | 공통만 | 추가 외부 조건 없음(추정). 기억은 사용자 선택대로 agent_store. | docs/plans/PLAN_00_index.md:141 (PLAN_70 행) | not_assessed |
| P71-F009 | 운영 절차 개선 제안·적용·철회 | 공통만 | 추가 외부 조건 없음(추정). 변경 대상이 외부 시스템이면 해당 대상의 조건을 상속. | ledger hard_contracts '변경 대상의 typed writer·승인' | not_assessed |
| P71-F010 | 이메일·일정·뉴스에서 업무 정리 | 미확인 | 원천 공급자(메일·캘린더·뉴스)가 대장에 지정되지 않음. 연동 후보 37개에도 해당 서비스가 없음. | 미확인 사유: 049 원천 계약이 new_contract이고 후보 목록에 메일·캘린더 항목이 없음(docs/release/plan71/feature-work-packages.md:1063~1081). 대상 공급자는 사용자 결정 필요. | not_assessed |
| P71-F011 | 표·계획·콘텐츠·보고서 작업 공간 | 공통만 | 추가 외부 조건 없음(추정). 외부 공유는 F060. | ledger completion_dependencies '공유는060' | not_assessed |
| P71-F012 | 모바일 음성·전사 정정·취소·재전송 | 있음 | 음성 전사 provider, 실제 기기, 음성 동의·보존 정책. 전사 provider 설정 이름은 .env.example에서 찾지 못함. | docs/design/adlc-engine-product-completion-20261010.md:71('실 공급자와 제품 인수 미검증'); docs/release/plan71/feature-work-packages.md:209. provider 선택은 사용자 결정 필요. | not_assessed |
| P71-F013 | 실시간 3D 매니저 아바타 | 공통만 | 외부 서비스 조건 없음(추정). 저성능 기기 시험용 기기 환경만 필요. | feature-work-packages.md의 F013 ADLC·Engine 항목이 device_browser_and_application | not_assessed |
| P71-F014 | 통합 예외 브리핑·주의 배분·전달 확인 | 있음 | 전달 확인의 외부 채널. 현재 알림은 웹 인앱 하나이고 카카오는 보류, 문자·이메일 드라이버 없음. | docs/operations/REMAINING_WORK_20260906.md:1022(ext-kakao-1), src/domain/services/notification_channel_policy.py:64 | not_assessed |
| P71-F015 | 오픈·마감 체크리스트와 후속 확인 | 공통만 | 추가 외부 조건 없음(추정). 사진은 F016. | ledger completion_dependencies | not_assessed |
| P71-F016 | 사진 증빙 업로드·사람 판정·재요청 | 있음 | 스토리지 공급자 확정(현재 Supabase Storage, GCS 이전은 PLAN_63 미착수). | docs/plans/PLAN_00_index.md:131(PLAN_63 Draft 미착수), pyproject.toml google-cloud-storage 의존 | not_assessed |
| P71-F017 | 사고·설비·안전 사건 대응과 복구 | 있음 | 외부 연락(응급·업체)은 070(검토된 MCP·sandbox·커스텀 연동) 소관이라 연락 채널이 정해져야 함. 사건 처리 자체는 내부. | ledger completion_dependencies '외부연락만070' | not_assessed |
| P71-F018 | 근무표 생성·검토·확정·공유 | 공통만 | 추가 외부 조건 없음(추정). 직원 알림은 F019. | ledger completion_dependencies | not_assessed |
| P71-F019 | 결원 조율과 승인된 직원 연락 | 있음 | 직원 연락의 외부 발송 채널. 인앱 전달은 구현됐으나 카카오는 보류이고 대체 채널이 없음. 22~08시 보류와 실회신 확인이 필요. | src/infrastructure/drivers/notify.py(모듈 docstring), src/domain/services/notification_channel_policy.py:64, docs/operations/REMAINING_WORK_20260906.md:1022. 카카오 보류는 해제하지 않음. | not_assessed |
| P71-F020 | 출퇴근·근태 누락·정정 | 공통만 | 추가 외부 조건 없음(추정). | ledger hard_contracts | not_assessed |
| P71-F021 | 노무 계산·급여 근거·전문가 검토 준비 | 있음 | 독립 노무 전문가의 검수 서명(LAB-01)과 요율·고시 데이터의 최신 확인. | docs/release/plan68/implementation-status.json:18(preserved_holds LAB-01 independent signoff), TESTING.md:56(lab01 두 항목 release_claim_allowed=false) | held |
| P71-F022 | 직원 오늘 할 일·매뉴얼·근무표·이견 | 공통만 | 추가 외부 조건 없음(추정). 직원 진입은 F047의 인증 조건을 상속. | ledger hard_contracts '본인 업무·근무표·기록 API' | not_assessed |
| P71-F023 | 입사 준비·교육·장비·계정 인수인계 | 미확인 | 계정 활성·회수 대상이 어떤 외부 서비스인지 대장에 없음. | 미확인 사유: 'new_contract'이며 대상 서비스 미지정. F055와 연결되는지 사용자 확인 필요. | not_assessed |
| P71-F024 | 일 마감 정산·입금 차이 대사 | 있음 | 정산·입금 원천: POS(토스플레이스 등), 카드 집계(CODEF), 은행. 파일 import(F050)로 먼저 가능. | docs/release/plan68/expanded-acceptance-matrix.json:372(CONN-KR-03), 2절 data-7 | not_assessed |
| P71-F025 | 상품 직접 원재료비 마진과 원인 조사 | 공통만 | 추가 외부 조건 없음(추정). 입력은 typed 원천(수기·파일). | ledger hard_contracts '현재 결정론 계산·typed 원천' | not_assessed |
| P71-F026 | 월간 재무·이상 비용·현금 일정 | 있음 | 거래·비용 원천은 F050·F051 조건을 상속(파일 import 또는 POS). | ledger hard_contracts '050/051 해당 원천' | not_assessed |
| P71-F027 | 월 증빙 점검과 세무 담당자 전달 | 있음 | 세무 담당자 수신 경로(이메일·공유 링크)와 제한 공유 권한. 홈택스 수집(팝빌)은 스크래핑 방식이라 제품 검증 전 사용 금지. | docs/plans/PLAN_69_smb_work_packages.md:215, docs/release/plan68/expanded-acceptance-matrix.json:432 | not_assessed |
| P71-F028 | 세금 참고 추정·파킹 적립·세무 검토 패키지 | 있음 | 세무 전문가 검토 gate와 세율·효력일 ruleset의 책임자. 자동 신고는 범위 밖. | ledger hard_contracts '새 ruleset·효력일·입력범위·전문가 책임'; TESTING.md:56 사인오프 관례 | not_assessed |
| P71-F029 | 견적·수주·납품·고객 청구·미수 | 있음 | 청구서·세금계산서 발행 방식 결정(팝빌 등)과 입금 원천. 범위 결정 전까지 외부 조건은 미정. | docs/plans/PLAN_69_smb_work_packages.md:233, docs/operations/REMAINING_WORK_20260906.md:1065(ext-tax-1, 2026-09-06 기록) | not_assessed |
| P71-F030 | 공고 수집·적합 후보·변경·마감 관찰 | 있음 | 공공데이터 키 BIZINFO_CRTFC_KEY, K-Startup 원천, 소스 감시 Job·Scheduler 배포. | docs/plans/PLAN_46_donor_activation.md:751, docs/operations/REMAINING_WORK_20260906.md:1000(ext-pub-1) | not_assessed |
| P71-F031 | 신청 직전 dossier·서류 준비·사람 제출 인계 | 공통만 | F030의 공고 원천 조건을 상속. 제출은 사람이 하므로 외부 제출 계정 불필요(추정). | ledger work '사람 제출 인계' | not_assessed |
| P71-F032 | 재고·입출고·품목·포장 단위 관리 | 공통만 | 기본은 내부 원장. 이카운트(CONN-KR-10) 같은 외부 재고 연동은 선택이며 별도 판정. | docs/plans/PLAN_69_smb_work_packages.md:87 | not_assessed |
| P71-F033 | 수요·피크 인력·발주 시점 예측 | 있음 | 검증된 판매 시계열(F051 조건)과 선택 입력인 기상청(data-3). | docs/specs/내가게매니저_데이터소스_리서치_v1.0.md:344 | not_assessed |
| P71-F034 | 발주 추천·주문 승인·납기·입고·청구 대사 | 있음 | 공급업체 발주 전달 채널(외부 발송 수신 서비스 없음)과 이카운트 등 export 대상. | src/infrastructure/outbox/http_dispatcher.py(X-StoreOS-Signature 수신 라우트가 src에 없음, 재확인) | not_assessed |
| P71-F035 | 문의 분류·응답 준비·후속 | 있음 | 문의 수신 채널(스마트스토어 문의, 카카오 상담톡 보류 등)이 미정. | docs/release/plan68/expanded-acceptance-matrix.json:352,412 | not_assessed |
| P71-F036 | 예약·변경·취소·노쇼·재예약 | 있음 | 예약 원천이 미확정. 네이버 예약 연동 확보는 전제로 하지 않음. | docs/design/agent-manager-smb-expansion.md(1.2 예약형 서비스 행), docs/release/plan68/expanded-acceptance-matrix.json:362,462 | not_assessed |
| P71-F037 | 리뷰 답변·불만 회복·고객 확인 | 있음 | Google Business Profile OAuth·승인. 네이버·카카오맵·배민은 공식 답글 API가 없어 초안과 사람 게시. | docs/specs/내가게매니저_데이터소스_리서치_v1.0.md:348,351 | not_assessed |
| P71-F038 | 단골·재방문·갱신 캠페인 | 있음 | 발송 채널: 카카오 알림톡·브랜드 메시지는 보류, 대체 채널 없음. 고객별 수신 동의와 빈도 규칙. | docs/release/plan68/expanded-acceptance-matrix.json:402,422; src/domain/services/notification_channel_policy.py:64 | held |
| P71-F039 | SNS 콘텐츠·브랜드 톤·예약 게시 | 있음 | Instagram·Facebook 사업 계정 연결과 Meta 앱 심사. 현재는 내부 예약만 있고 실게시 어댑터는 삭제됨. | src/infrastructure/api/growth.py:5, docs/specs/내가게매니저_데이터소스_리서치_v1.0.md:349 | not_assessed |
| P71-F040 | 한산 시간 광고·캠페인·지역 유입 | 미확인 | 광고 집행 플랫폼이 대장에 없음. 예산 승인과 F038 채널 조건을 상속. | 미확인 사유: 후보 37개에 광고 플랫폼(네이버·Meta 광고 등)이 없음. 사용자 결정 필요. | not_assessed |
| P71-F041 | 성장 목표·선택지·실행계획 재검토 | 공통만 | 추가 외부 조건 없음(추정). | ledger hard_contracts | not_assessed |
| P71-F042 | 상권·입지 분석·매출 시뮬레이션 | 있음 | 소진공 상권(data-2), 국토부 실거래가(data-6) 활용신청과 키. 코드는 삭제되어 새로 필요. | docs/specs/내가게매니저_데이터소스_리서치_v1.0.md:343,346; docs/operations/REMAINING_WORK_20260906.md:1055(ext-pub-3) | not_assessed |
| P71-F043 | 프랜차이즈 전환·출점 로드맵 | 있음 | F042의 원천 조건을 상속. | ledger hard_contracts '필요한042자료' | not_assessed |
| P71-F044 | 지점 비교·히트맵·공통 예외 | 공통만 | 추가 외부 조건 없음(추정). 내부 다매장 자료. | ledger hard_contracts | not_assessed |
| P71-F045 | 기준·매뉴얼 작성·검토·버전 배포 | 공통만 | 추가 외부 조건 없음(추정). | ledger hard_contracts | not_assessed |
| P71-F046 | 매장 수행·기준 전환·예외·본사 결과 | 공통만 | 추가 외부 조건 없음(추정). | ledger hard_contracts | not_assessed |
| P71-F047 | 계정·매장 생성·초대·동의·역할 진입 | 있음 | 인증 공급자 설정(Supabase Auth 콘솔의 OAuth provider, 카카오·네이버 OIDC). GCP 이전(PLAN_63)은 미착수. 실인증은 별도 인수. | .env.example:149~151(OAuth provider 목록 이름), docs/plans/PLAN_00_index.md:131 | not_assessed |
| P71-F048 | 명부·역할 변경·이동·퇴사·접근 회수 | 있음 | F047의 인증 공급자 조건을 상속(세션 회수의 실제 반영). | ledger hard_contracts '047 identity·membership' | not_assessed |
| P71-F049 | 연결 설정·권한·상태·해제·지원 표시 | 있음 | 공급자별 계정·scope·credential·해제. 37개 연동 후보 전체의 조건이 여기로 모임. | 2절 전체; docs/release/plan71/feature-work-packages.md:795~801 | not_assessed |
| P71-F050 | 파일·직접 입력·API 자료 import와 매핑 | 공통만 | 파일·직접 입력은 외부 조건 없음(추정). API import는 공급자별 조건(F049)을 상속. | ledger hard_contracts '원본·형식·매핑·중복키·배치' | not_assessed |
| P71-F051 | 판매 원천의 서명·품질·정정·재수집·대사 | 있음 | POS 파트너 계약과 가맹점 동의(토스플레이스, CODEF), 마켓 API(스마트스토어, 카페24, 쿠팡). 연결 행을 만드는 제품 경로가 src에 없음. | docs/release/plan68/expanded-acceptance-matrix.json:352,372,382,392; docs/operations/REMAINING_WORK_20260906.md:1034(ext-pos-2), :1045(ext-pos-4) | not_assessed |
| P71-F052 | 업종별 시작 구성·첫 가치·납품 범위 | 공통만 | 추가 외부 조건 없음(추정). 업종별 첫 업무의 원천 조건은 해당 기능을 상속. | ledger hard_contracts | not_assessed |
| P71-F053 | 문서 업로드·검색·근거 인용·개정 | 있음 | 임베딩 provider(OpenAI, 국외이전 검토 대상), 지식 플레인 DB, 스토리지. | .env.example:247(국외이전 주석), test/integration/test_law_ingest_live.py:3(KP_DATABASE_URL 필요) | not_assessed |
| P71-F054 | 의무 문서의 담당·만료·버전 추적 | 공통만 | 추가 외부 조건 없음(추정). 법적 판정은 별도. | ledger completion_dependencies '법적 판정 별도' | not_assessed |
| P71-F055 | 고객사 외부 서비스 접근권 정리 | 있음 | 공급자별 고객 계정·위임·회수 절차(F049 상속). | ledger hard_contracts '공급자별 계정·위임·회수' | not_assessed |
| P71-F056 | 결제수단·유료 자격·가입·재가입·취소 | 있음 | 토스페이먼츠 시크릿 키(test/live)와 위젯 클라이언트 키, 실 공급자 인수. | src/infrastructure/drivers/toss_billing.py(모듈 docstring), scripts/ops/emit_github_variables.py:56 | not_assessed |
| P71-F057 | 반복 청구·계약·매장 증감·환불 | 있음 | F056 조건 + 반복 청구 worker 배포(GCP 보류 종속). | scripts/workers/run_recurring_billing.py, PLAN_62 D62-12 | not_assessed |
| P71-F058 | 플랫폼 문의·배정·답변·고객 확인·종결 | 공통만 | 추가 외부 조건 없음(추정). 내부 역할 계층. | ledger hard_contracts '현재 역할 계층·Inquiry' | not_assessed |
| P71-F059 | 운영지원 인계·제한 접근·회복 | 공통만 | 추가 외부 조건 없음(추정). 지원 담당 신원은 내부. | ledger hard_contracts | not_assessed |
| P71-F060 | 자료 반환·전문가 제한 공유·부분 이탈 | 있음 | 전문가 수신 경로와 스토리지 다운로드·만료 링크 반영. | ledger work 'artifact검증/다운로드·기한/권한회수' | not_assessed |
| P71-F061 | 보존·파기·복원 후 재삭제 | 있음 | 스토리지·백업·LangSmith 등 외부 sink의 개별 삭제·retention API 실제 반영. DB 백업 복원은 GCP 보류와 연결(추정). | docs/design/adlc-engine-application-design-20261010.md:285 | not_assessed |
| P71-F062 | 공개 체험과 실제 상담 접수 | 미확인 | 이 레포 밖의 외부 앱(마이파이소 데모)과 실상담 수신처. 외부 repo는 이번에 열람하지 못함. | docs/plans/PLAN_67_public_demo.md:5(외부 구현 계획 포인터) | not_assessed |
| P71-F063 | 파일럿 성과·설문·공유·보고서 | 있음 | 고객 파일럿 대상과 실원천, 설문 도구. 고객 파일럿 보류 유지. | docs/plans/PLAN_71_adlc_engine_product_completion.md:276 | held |
| P71-F064 | 내부 고객 도입·rollout 관리 | 있음 | 실제 전환 고객과 047·058·063 projection. 실전환은 고객 파일럿 보류에 종속(추정). | ledger hard_contracts, PLAN_71:276 | not_assessed |

집계: 공통만 25개, 있음 35개, 미확인 4개 (합계 64개). 제안 상태가 `held`인 기능은 F021(LAB-01), F038(카카오 보류, 대체 채널 없음), F063(고객 파일럿 보류) 3개이며, 나머지는 모두 `not_assessed`입니다.

미확인 4개(F010, F023, F040, F062)는 대상 공급자나 외부 레포가 대장·후보 목록에 없어서 조건을 정할 수 없었습니다. 사용자가 대상 서비스를 정해야 합니다.

## 4. environment_conditions 판정

대장의 `environment_conditions`는 현재 빈 목록입니다. 아래 표가 넣을 후보 항목입니다. 상태가 `verified`인 항목은 이번 조사에서 직접 확인한 `ENV-SDK-INSTALLED` 하나뿐이고, `ready`는 0개입니다. `held` 8개는 기존 보류를 그대로 옮긴 것이며 해제하지 않았습니다.

| id | 상태 | 이유 | 근거 |
|---|---|---|---|
| ENV-SDK-INSTALLED | verified | W의 .venv 설치본이 uv.lock과 pyproject 직접 의존 25개 전부 일치하고 하한을 충족함. 2026-10-10 읽기 전용 조회. 이는 설치본 일치만 뜻하며 SDK 연결·배포 증거가 아님. | pyproject.toml; uv.lock; docs/release/plan71/recon/sdk-api-20261010.md |
| ENV-LANGSMITH-PIN | not_assessed | langsmith 0.10.18은 langchain-core 경유 전이 의존이며 pyproject에 직접 의존·하한이 없음. src/ 6개 파일이 이미 langsmith를 참조함. C03에서 직접 import를 늘릴 때 직접 의존과 하한을 정해야 함(추정, 결정은 C03 담당). | pyproject.toml; uv.lock; src/infrastructure/observability/runtime_trace.py; AGENTS.md 규칙 4 |
| ENV-AGENT-SERVER-VERSION | not_assessed | langgraph-api, langgraph-cli, langgraph-runtime-inmem 모두 미설치이고 uv.lock에도 없음. 평가용 Agent Server의 고정 버전이 없고 로컬 재현 도구도 현재 환경에 없음. | docs/design/adlc-engine-application-design-20261010.md:53; uv.lock |
| ENV-LS-ORG-REGION-PROJECT | not_assessed | LangSmith 조직·workspace·region·project 값을 레포에서 찾지 못함. 계정은 조회하지 않음. 데이터 위치(US·EU 또는 self-host)는 사용자 결정 필요. | docs/plans/PLAN_71_adlc_engine_product_completion.md:274; docs/release/plan71/recon/sdk-api-20261010.md |
| ENV-LS-CREDENTIAL | not_assessed | .env.example에 LANGSMITH_* 변수 이름이 아직 정의되어 있지 않음(LANGFUSE_* 만 있음). 이름 정의와 비밀 보관 위치가 C03보다 먼저 정해져야 함. 값은 기록하지 않음. | .env.example:229~242; AGENTS.md §5 |
| ENV-LS-DATA-RESIDENCY | not_assessed | 현재 규칙은 self-host Langfuse 단일 sink이며 PLAN_66은 Langfuse Cloud 도입을 계획하지 않는다고 정함. LangSmith SaaS 전환은 국외 이전 표면을 새로 만들 수 있음. PLAN_62 D62-11은 국외 이전 판단을 닫았으나 마스킹은 유지. 어느 쪽을 택할지 사용자 결정 필요. | AGENTS.md §5; docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md:14; docs/plans/PLAN_62_production_platform_v2.md:187; .env.example:230~231 |
| ENV-ENGINE-ACCESS | not_assessed | Engine 자동 재현·preview 검증은 접근이 허용된 조직의 비공개 베타이며 외부 호스팅 agent는 지원하지 않음. 조직 접근 여부는 확인하지 못함. 없으면 C05/C06과 기존 CI로 비교. | docs/design/adlc-engine-application-design-20261010.md:265 |
| ENV-EVAL-DB-STORAGE | not_assessed | 평가용 격리 DB·스토리지 fixture의 운영 형태가 미정. 로컬 전용 PG(storeos_p71_*)는 대장이 사용 기록을 갖고 있으나 이번 조사는 DB에 연결하지 않았으므로 ready로 올리지 않음. | docs/release/plan71/HANDOFF_current.md §2; docs/release/plan71/implementation-status.json: EV-P71-C01-cand4, EV-P71-C02C06-w-integration |
| ENV-BUDGET | not_assessed | 기능별 모델·평가 예산 값이 없음. 기존 사전 임계값은 유지되나 기능별 값은 환경 값으로 남아 있음. | docs/design/adlc-engine-application-design-20261010.md:328 |
| ENV-RETENTION-DELETE | not_assessed | LangSmith의 개별 삭제·retention API가 선택한 배포·플랜에서 실제 반영되는지 미검증. SDK 기본값 중 create_feedback의 extend_trace_retention=true가 보존을 의도치 않게 늘릴 수 있음. | docs/design/adlc-engine-application-design-20261010.md:285; docs/release/plan71/recon/sdk-api-20261010.md |
| ENV-DATA-DISCLOSURE-D14 | held | PLAN70 D14 목적 제한의 미결을 추적 가림만으로 충족했다고 표시하지 않는다고 PLAN71이 명시. D14의 정의 원문은 PLAN_70, 설계, 인계 문서에서 찾지 못함(PLAN_71:276에서만 언급). 실제 자료 전송은 열지 않고 합성 평가를 계속. | docs/plans/PLAN_71_adlc_engine_product_completion.md:276 |
| ENV-MODEL-PROVIDER-KEYS | not_assessed | 변수 이름만 확인: DEEPSEEK_API_KEY(텍스트), OPENAI_API_KEY(임베딩·비전, 국외 이전 주석), TAVILY_API_KEY(검색). 값 존재·유효성은 조회하지 않음. | .env.example:217~251; pyproject.toml |
| ENV-PUBLIC-DATA-KEYS | not_assessed | 변수 이름만 확인: BIZINFO_CRTFC_KEY, LAW_OC, DATA_GO_KR_API_KEY, NTS_SERVICE_KEY. PLAN_46은 2026-08-16에 사용자가 키를 채웠다고 기록하나 현재 값은 조회하지 않음. | docs/plans/PLAN_46_donor_activation.md:751; scripts/ops/put_secrets.py:39(BIZINFO 항목) |
| ENV-TOSS-PAYMENTS | not_assessed | 자사 구독 결제용 토스페이먼츠 시크릿 키(test_sk_/live_sk_)와 위젯 클라이언트 키 이름 NEXT_PUBLIC_TOSS_CLIENT_KEY. 값은 조회하지 않음. 토스플레이스(POS)와 별개. | src/infrastructure/drivers/toss_billing.py; scripts/ops/emit_github_variables.py:56 |
| ENV-OUTBOX-DELIVERY | not_assessed | 승인된 외부 발신을 실제로 배달하는 수신 서비스가 레포에 없음. X-StoreOS-Signature 문자열이 src에서 http_dispatcher.py에만 있음(재확인). 코드 공백이면서 채널 선택은 사용자 결정. | src/infrastructure/outbox/http_dispatcher.py; docs/operations/REMAINING_WORK_20260906.md:994(ext-kakao-2) |
| ENV-SUPABASE-EXIT | not_assessed | 인증·스토리지 공급자 교체(PLAN_63)가 Draft 미착수. 인증·스토리지에 의존하는 기능(F016, F047, F048, F053, F060, F061)의 실환경 조건이 이 결정에 종속. | docs/plans/PLAN_00_index.md:131; docs/plans/PLAN_63_supabase_exit_to_gcp.md:3 |
| ENV-GCP-DEPLOY | held | GCP 접촉 보류(D62-12): 프로젝트 생성, 결제 연결, API 활성화, terraform apply, Secret Manager 항목 생성, 키 폐기·재발급, Cloud SQL·GCE 기동을 하지 않음. 임의로 해제하지 않음. | docs/plans/PLAN_62_production_platform_v2.md:193; docs/release/plan68/implementation-status.json:14~19; docs/operations/REMAINING_WORK_20260906.md:1406 |
| ENV-SANDBOX-CONTROL | held | PLAN_65 샌드박스 제어 서비스는 시크릿 값 4건과 정책값 4건이 모두 사람 몫이고 배포는 GCP에 종속. 추정: GCP 보류가 풀릴 때까지 차단. | docs/operations/REMAINING_WORK_20260906.md:1183~1260; docs/plans/PLAN_65_sandbox_control_service.md:3 |
| ENV-SECRET-ROTATION | held | 기존 시크릿 회전 승인 보류. 노출 위험이 있는 키의 폐기·재발급은 GCP 보류와 함께 멈춰 있음. 키 값은 조회하지 않음. | docs/release/plan68/implementation-status.json:14~19; docs/plans/PLAN_62_production_platform_v2.md:193 |
| ENV-KAKAO | held | 카카오 채널 활성화 보류(kakao_external_hold). 알림톡·상담톡·브랜드 메시지 3건이 해당. 채널 정책의 KAKAO_PILOT_TOPICS는 빈 집합. | docs/release/plan68/expanded-acceptance-matrix.json:402,412,422; src/domain/services/notification_channel_policy.py:64 |
| ENV-LAB01 | held | LAB-01 독립 노무 전문가 서명 보류. readiness의 lab01 두 항목이 독립 검수 전 release_claim_allowed=false. | docs/release/plan68/implementation-status.json:14~19; TESTING.md:56 |
| ENV-REAL-PROVIDER | held | '실provider' 보류를 기존 기록대로 유지한다고 PLAN71이 적음. 이 용어의 정의 원문(대상 공급자 목록)은 찾지 못함. 개별 공급자는 connector_candidates에서 따로 판정. | docs/plans/PLAN_71_adlc_engine_product_completion.md:90,276 |
| ENV-CUSTOMER-PILOT | held | 고객 파일럿 보류를 기존 기록대로 유지. 파일럿 대상·실원천은 미정. | docs/plans/PLAN_71_adlc_engine_product_completion.md:276 |

집계: 전체 23개, verified 1, ready 0, held 8, not_assessed 14.

사용자 결정이 필요한 항목은 다음과 같습니다.

1. ENV-LS-DATA-RESIDENCY: LangSmith를 SaaS(region 선택)로 쓸지, self-host로 쓸지. AGENTS.md §5의 단일 self-host sink 규칙과 PLAN_66의 Cloud 미도입 조건이 충돌합니다.
2. ENV-ENGINE-ACCESS와 ENV-LS-ORG-REGION-PROJECT: 조직·workspace·project와 Engine 베타 접근 보유 여부.
3. ENV-OUTBOX-DELIVERY: 카카오 보류 상태에서 외부 발송을 어떤 채널로 열지(문자·이메일 등). 대체 채널을 만들지 여부.
4. 연동 후보 37개 중 실제로 지원할 공급자 선택(특히 해외 SaaS 15개와 광고·메일·예약 계열 미지정 항목).
5. ENV-DATA-DISCLOSURE-D14: 실제 자료 평가 목적 제한의 정의와 허용 범위.

### 4.1 이번 조사가 확인하지 못한 것

1. 어떤 계정, 키, 토큰의 존재와 유효성도 조회하지 않았습니다. `.env`는 열지 않았고 변수 이름만 `.env.example`에서 읽었습니다.
2. 네트워크로 공급자 공식 문서를 새로 읽지 않았습니다. '조사' 단계의 판정은 레포에 남은 과거 기록(2026-06-19 리서치 문서, 2026-10-04 PLAN68 연동 대장)만 근거로 했습니다. 이 기록의 원본 발췌는 레포에서 찾지 못했습니다.
3. 시험 통과 여부를 재실행하지 않았습니다. 시험 파일의 존재와 문서에 적힌 과거 결과만 인용했고, 인용한 곳에는 현재 후보에서 재실행하지 않았다고 표시했습니다.
4. 운영 배포 이미지의 Python 버전, hosted DB 상태, GitHub production 변수는 확인 범위 밖입니다.
5. 'PLAN70 D14'와 '실provider' 보류의 정의 원문은 찾지 못했습니다. PLAN71:276 문장에서만 확인했습니다.
6. 이 레포 밖의 문서(PLAN_67 마이파이소 데모의 외부 계획)는 열람하지 않았습니다.
7. 2026-09-06 REMAINING_WORK의 '외부 연동' 항목은 PLAN_70 Phase 2(2026-10-07)에서 일부 코드가 삭제된 뒤의 상태와 다를 수 있어, 현재 W의 파일을 직접 확인한 범위(드라이버 목록, `parts.py` 정의, `INSERT INTO pos_connections`·`review_connections`·`X-StoreOS-Signature` 검색)만 현재 사실로 적었습니다.

## 5. JSON 조각 (environment_conditions, connector_candidates)

대장 병합 시 유의 사항은 세 가지입니다. 첫째, 상태 값은 대장 `status_contract.external_statuses`(not_assessed, ready, held, verified, not_applicable_with_evidence)만 사용했고, `ready`는 0건, `verified`는 설치본 확인 1건뿐입니다. 둘째, 연동 후보 reason의 '있음'은 2절의 O, '없음'은 X와 같은 뜻이며, 네 단계(조사·계약·로컬·실제품)는 기존 필드(`research_status`, `contract_status`, `local_verification`, `product_verification`)의 허용값이 대장에 정의되어 있지 않아(현재 값은 not_started, not_run뿐) reason에 문장으로 넣었습니다. 값 어휘를 정한 뒤 해당 필드에 옮기면 됩니다. 셋째, 모든 evidence는 W 기준 상대 경로이며 비밀 값은 포함하지 않았습니다.

### 5.1 environment_conditions (23개)

대장의 `environment_conditions` 배열에 그대로 추가할 수 있습니다.

```json
[
  {
    "id": "ENV-SDK-INSTALLED",
    "status": "verified",
    "reason": "W의 .venv 설치본이 uv.lock과 pyproject 직접 의존 25개 전부 일치하고 하한을 충족함. 2026-10-10 읽기 전용 조회. 이는 설치본 일치만 뜻하며 SDK 연결·배포 증거가 아님.",
    "evidence": [
      "pyproject.toml",
      "uv.lock",
      "docs/release/plan71/recon/sdk-api-20261010.md"
    ]
  },
  {
    "id": "ENV-LANGSMITH-PIN",
    "status": "not_assessed",
    "reason": "langsmith 0.10.18은 langchain-core 경유 전이 의존이며 pyproject에 직접 의존·하한이 없음. src/ 6개 파일이 이미 langsmith를 참조함. C03에서 직접 import를 늘릴 때 직접 의존과 하한을 정해야 함(추정, 결정은 C03 담당).",
    "evidence": [
      "pyproject.toml",
      "uv.lock",
      "src/infrastructure/observability/runtime_trace.py",
      "AGENTS.md 규칙 4"
    ]
  },
  {
    "id": "ENV-AGENT-SERVER-VERSION",
    "status": "not_assessed",
    "reason": "langgraph-api, langgraph-cli, langgraph-runtime-inmem 모두 미설치이고 uv.lock에도 없음. 평가용 Agent Server의 고정 버전이 없고 로컬 재현 도구도 현재 환경에 없음.",
    "evidence": [
      "docs/design/adlc-engine-application-design-20261010.md:53",
      "uv.lock"
    ]
  },
  {
    "id": "ENV-LS-ORG-REGION-PROJECT",
    "status": "not_assessed",
    "reason": "LangSmith 조직·workspace·region·project 값을 레포에서 찾지 못함. 계정은 조회하지 않음. 데이터 위치(US·EU 또는 self-host)는 사용자 결정 필요.",
    "evidence": [
      "docs/plans/PLAN_71_adlc_engine_product_completion.md:274",
      "docs/release/plan71/recon/sdk-api-20261010.md"
    ]
  },
  {
    "id": "ENV-LS-CREDENTIAL",
    "status": "not_assessed",
    "reason": ".env.example에 LANGSMITH_* 변수 이름이 아직 정의되어 있지 않음(LANGFUSE_* 만 있음). 이름 정의와 비밀 보관 위치가 C03보다 먼저 정해져야 함. 값은 기록하지 않음.",
    "evidence": [
      ".env.example:229~242",
      "AGENTS.md §5"
    ]
  },
  {
    "id": "ENV-LS-DATA-RESIDENCY",
    "status": "not_assessed",
    "reason": "현재 규칙은 self-host Langfuse 단일 sink이며 PLAN_66은 Langfuse Cloud 도입을 계획하지 않는다고 정함. LangSmith SaaS 전환은 국외 이전 표면을 새로 만들 수 있음. PLAN_62 D62-11은 국외 이전 판단을 닫았으나 마스킹은 유지. 어느 쪽을 택할지 사용자 결정 필요.",
    "evidence": [
      "AGENTS.md §5",
      "docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md:14",
      "docs/plans/PLAN_62_production_platform_v2.md:187",
      ".env.example:230~231"
    ]
  },
  {
    "id": "ENV-ENGINE-ACCESS",
    "status": "not_assessed",
    "reason": "Engine 자동 재현·preview 검증은 접근이 허용된 조직의 비공개 베타이며 외부 호스팅 agent는 지원하지 않음. 조직 접근 여부는 확인하지 못함. 없으면 C05/C06과 기존 CI로 비교.",
    "evidence": [
      "docs/design/adlc-engine-application-design-20261010.md:265"
    ]
  },
  {
    "id": "ENV-EVAL-DB-STORAGE",
    "status": "not_assessed",
    "reason": "평가용 격리 DB·스토리지 fixture의 운영 형태가 미정. 로컬 전용 PG(storeos_p71_*)는 대장이 사용 기록을 갖고 있으나 이번 조사는 DB에 연결하지 않았으므로 ready로 올리지 않음.",
    "evidence": [
      "docs/release/plan71/HANDOFF_current.md §2",
      "docs/release/plan71/implementation-status.json: EV-P71-C01-cand4, EV-P71-C02C06-w-integration"
    ]
  },
  {
    "id": "ENV-BUDGET",
    "status": "not_assessed",
    "reason": "기능별 모델·평가 예산 값이 없음. 기존 사전 임계값은 유지되나 기능별 값은 환경 값으로 남아 있음.",
    "evidence": [
      "docs/design/adlc-engine-application-design-20261010.md:328"
    ]
  },
  {
    "id": "ENV-RETENTION-DELETE",
    "status": "not_assessed",
    "reason": "LangSmith의 개별 삭제·retention API가 선택한 배포·플랜에서 실제 반영되는지 미검증. SDK 기본값 중 create_feedback의 extend_trace_retention=true가 보존을 의도치 않게 늘릴 수 있음.",
    "evidence": [
      "docs/design/adlc-engine-application-design-20261010.md:285",
      "docs/release/plan71/recon/sdk-api-20261010.md"
    ]
  },
  {
    "id": "ENV-DATA-DISCLOSURE-D14",
    "status": "held",
    "reason": "PLAN70 D14 목적 제한의 미결을 추적 가림만으로 충족했다고 표시하지 않는다고 PLAN71이 명시. D14의 정의 원문은 PLAN_70, 설계, 인계 문서에서 찾지 못함(PLAN_71:276에서만 언급). 실제 자료 전송은 열지 않고 합성 평가를 계속.",
    "evidence": [
      "docs/plans/PLAN_71_adlc_engine_product_completion.md:276"
    ]
  },
  {
    "id": "ENV-MODEL-PROVIDER-KEYS",
    "status": "not_assessed",
    "reason": "변수 이름만 확인: DEEPSEEK_API_KEY(텍스트), OPENAI_API_KEY(임베딩·비전, 국외 이전 주석), TAVILY_API_KEY(검색). 값 존재·유효성은 조회하지 않음.",
    "evidence": [
      ".env.example:217~251",
      "pyproject.toml"
    ]
  },
  {
    "id": "ENV-PUBLIC-DATA-KEYS",
    "status": "not_assessed",
    "reason": "변수 이름만 확인: BIZINFO_CRTFC_KEY, LAW_OC, DATA_GO_KR_API_KEY, NTS_SERVICE_KEY. PLAN_46은 2026-08-16에 사용자가 키를 채웠다고 기록하나 현재 값은 조회하지 않음.",
    "evidence": [
      "docs/plans/PLAN_46_donor_activation.md:751",
      "scripts/ops/put_secrets.py:39(BIZINFO 항목)"
    ]
  },
  {
    "id": "ENV-TOSS-PAYMENTS",
    "status": "not_assessed",
    "reason": "자사 구독 결제용 토스페이먼츠 시크릿 키(test_sk_/live_sk_)와 위젯 클라이언트 키 이름 NEXT_PUBLIC_TOSS_CLIENT_KEY. 값은 조회하지 않음. 토스플레이스(POS)와 별개.",
    "evidence": [
      "src/infrastructure/drivers/toss_billing.py",
      "scripts/ops/emit_github_variables.py:56"
    ]
  },
  {
    "id": "ENV-OUTBOX-DELIVERY",
    "status": "not_assessed",
    "reason": "승인된 외부 발신을 실제로 배달하는 수신 서비스가 레포에 없음. X-StoreOS-Signature 문자열이 src에서 http_dispatcher.py에만 있음(재확인). 코드 공백이면서 채널 선택은 사용자 결정.",
    "evidence": [
      "src/infrastructure/outbox/http_dispatcher.py",
      "docs/operations/REMAINING_WORK_20260906.md:994(ext-kakao-2)"
    ]
  },
  {
    "id": "ENV-SUPABASE-EXIT",
    "status": "not_assessed",
    "reason": "인증·스토리지 공급자 교체(PLAN_63)가 Draft 미착수. 인증·스토리지에 의존하는 기능(F016, F047, F048, F053, F060, F061)의 실환경 조건이 이 결정에 종속.",
    "evidence": [
      "docs/plans/PLAN_00_index.md:131",
      "docs/plans/PLAN_63_supabase_exit_to_gcp.md:3"
    ]
  },
  {
    "id": "ENV-GCP-DEPLOY",
    "status": "held",
    "reason": "GCP 접촉 보류(D62-12): 프로젝트 생성, 결제 연결, API 활성화, terraform apply, Secret Manager 항목 생성, 키 폐기·재발급, Cloud SQL·GCE 기동을 하지 않음. 임의로 해제하지 않음.",
    "evidence": [
      "docs/plans/PLAN_62_production_platform_v2.md:193",
      "docs/release/plan68/implementation-status.json:14~19",
      "docs/operations/REMAINING_WORK_20260906.md:1406"
    ]
  },
  {
    "id": "ENV-SANDBOX-CONTROL",
    "status": "held",
    "reason": "PLAN_65 샌드박스 제어 서비스는 시크릿 값 4건과 정책값 4건이 모두 사람 몫이고 배포는 GCP에 종속. 추정: GCP 보류가 풀릴 때까지 차단.",
    "evidence": [
      "docs/operations/REMAINING_WORK_20260906.md:1183~1260",
      "docs/plans/PLAN_65_sandbox_control_service.md:3"
    ]
  },
  {
    "id": "ENV-SECRET-ROTATION",
    "status": "held",
    "reason": "기존 시크릿 회전 승인 보류. 노출 위험이 있는 키의 폐기·재발급은 GCP 보류와 함께 멈춰 있음. 키 값은 조회하지 않음.",
    "evidence": [
      "docs/release/plan68/implementation-status.json:14~19",
      "docs/plans/PLAN_62_production_platform_v2.md:193"
    ]
  },
  {
    "id": "ENV-KAKAO",
    "status": "held",
    "reason": "카카오 채널 활성화 보류(kakao_external_hold). 알림톡·상담톡·브랜드 메시지 3건이 해당. 채널 정책의 KAKAO_PILOT_TOPICS는 빈 집합.",
    "evidence": [
      "docs/release/plan68/expanded-acceptance-matrix.json:402,412,422",
      "src/domain/services/notification_channel_policy.py:64"
    ]
  },
  {
    "id": "ENV-LAB01",
    "status": "held",
    "reason": "LAB-01 독립 노무 전문가 서명 보류. readiness의 lab01 두 항목이 독립 검수 전 release_claim_allowed=false.",
    "evidence": [
      "docs/release/plan68/implementation-status.json:14~19",
      "TESTING.md:56"
    ]
  },
  {
    "id": "ENV-REAL-PROVIDER",
    "status": "held",
    "reason": "'실provider' 보류를 기존 기록대로 유지한다고 PLAN71이 적음. 이 용어의 정의 원문(대상 공급자 목록)은 찾지 못함. 개별 공급자는 connector_candidates에서 따로 판정.",
    "evidence": [
      "docs/plans/PLAN_71_adlc_engine_product_completion.md:90,276"
    ]
  },
  {
    "id": "ENV-CUSTOMER-PILOT",
    "status": "held",
    "reason": "고객 파일럿 보류를 기존 기록대로 유지. 파일럿 대상·실원천은 미정.",
    "evidence": [
      "docs/plans/PLAN_71_adlc_engine_product_completion.md:276"
    ]
  }
]
```

### 5.2 connector_candidates (37개)

대장의 `connector_candidates[].connector_id`와 같은 id입니다. `status`는 외부 조건 상태이며 기존 `hold` 필드(CONN-KR-05~08)와 일치시켰습니다. 기존 `supported_in_product=false`는 모두 유지해야 합니다.

```json
[
  {
    "id": "global-1",
    "status": "not_assessed",
    "reason": "Asana: 조사:없음/계약:없음(공통 MCP 허용목록 런타임만 있고 공급자별 포트·DTO 없음)/로컬:없음/실제품:없음. 필요 조건: 고객 계정, OAuth 앱 등록·심사 여부, 읽기·쓰기 scope, 비용, 데이터 이동 지역 모두 미확인. 지원할 공급자 선택은 사용자 결정.",
    "evidence": [
      "docs/design/agent-manager-smb-expansion.md:34",
      "src/infrastructure/composition/runtime.py:691"
    ]
  },
  {
    "id": "global-2",
    "status": "not_assessed",
    "reason": "Box: 조사:없음/계약:없음(공통 MCP 허용목록 런타임만 있고 공급자별 포트·DTO 없음)/로컬:없음/실제품:없음. 필요 조건: 고객 계정, OAuth 앱 등록·심사 여부, 읽기·쓰기 scope, 비용, 데이터 이동 지역 모두 미확인. 지원할 공급자 선택은 사용자 결정.",
    "evidence": [
      "docs/design/agent-manager-smb-expansion.md:34",
      "src/infrastructure/composition/runtime.py:691"
    ]
  },
  {
    "id": "global-3",
    "status": "not_assessed",
    "reason": "Canva: 조사:없음/계약:없음(공통 MCP 허용목록 런타임만 있고 공급자별 포트·DTO 없음)/로컬:없음/실제품:없음. 필요 조건: 고객 계정, OAuth 앱 등록·심사 여부, 읽기·쓰기 scope, 비용, 데이터 이동 지역 모두 미확인. 지원할 공급자 선택은 사용자 결정.",
    "evidence": [
      "docs/design/agent-manager-smb-expansion.md:34",
      "src/infrastructure/composition/runtime.py:691"
    ]
  },
  {
    "id": "global-4",
    "status": "not_assessed",
    "reason": "Dropbox: 조사:없음/계약:없음(공통 MCP 허용목록 런타임만 있고 공급자별 포트·DTO 없음)/로컬:없음/실제품:없음. 필요 조건: 고객 계정, OAuth 앱 등록·심사 여부, 읽기·쓰기 scope, 비용, 데이터 이동 지역 모두 미확인. 지원할 공급자 선택은 사용자 결정.",
    "evidence": [
      "docs/design/agent-manager-smb-expansion.md:34",
      "src/infrastructure/composition/runtime.py:691"
    ]
  },
  {
    "id": "global-5",
    "status": "not_assessed",
    "reason": "Figma: 조사:없음/계약:없음(공통 MCP 허용목록 런타임만 있고 공급자별 포트·DTO 없음)/로컬:없음/실제품:없음. 필요 조건: 고객 계정, OAuth 앱 등록·심사 여부, 읽기·쓰기 scope, 비용, 데이터 이동 지역 모두 미확인. 지원할 공급자 선택은 사용자 결정.",
    "evidence": [
      "docs/design/agent-manager-smb-expansion.md:34",
      "src/infrastructure/composition/runtime.py:691"
    ]
  },
  {
    "id": "global-6",
    "status": "not_assessed",
    "reason": "Granola: 조사:없음/계약:없음(공통 MCP 허용목록 런타임만 있고 공급자별 포트·DTO 없음)/로컬:없음/실제품:없음. 필요 조건: 고객 계정, OAuth 앱 등록·심사 여부, 읽기·쓰기 scope, 비용, 데이터 이동 지역 모두 미확인. 지원할 공급자 선택은 사용자 결정.",
    "evidence": [
      "docs/design/agent-manager-smb-expansion.md:34",
      "src/infrastructure/composition/runtime.py:691"
    ]
  },
  {
    "id": "global-7",
    "status": "not_assessed",
    "reason": "HighLevel: 조사:없음/계약:없음(공통 MCP 허용목록 런타임만 있고 공급자별 포트·DTO 없음)/로컬:없음/실제품:없음. 필요 조건: 고객 계정, OAuth 앱 등록·심사 여부, 읽기·쓰기 scope, 비용, 데이터 이동 지역 모두 미확인. 지원할 공급자 선택은 사용자 결정.",
    "evidence": [
      "docs/design/agent-manager-smb-expansion.md:34",
      "src/infrastructure/composition/runtime.py:691"
    ]
  },
  {
    "id": "global-8",
    "status": "not_assessed",
    "reason": "Intuit QuickBooks: 조사:없음/계약:없음(공통 MCP 허용목록 런타임만 있고 공급자별 포트·DTO 없음)/로컬:없음/실제품:없음. 필요 조건: 고객 계정, OAuth 앱 등록·심사 여부, 읽기·쓰기 scope, 비용, 데이터 이동 지역 모두 미확인. 지원할 공급자 선택은 사용자 결정.",
    "evidence": [
      "docs/design/agent-manager-smb-expansion.md:34",
      "src/infrastructure/composition/runtime.py:691"
    ]
  },
  {
    "id": "global-9",
    "status": "not_assessed",
    "reason": "Klaviyo: 조사:없음/계약:없음(공통 MCP 허용목록 런타임만 있고 공급자별 포트·DTO 없음)/로컬:없음/실제품:없음. 필요 조건: 고객 계정, OAuth 앱 등록·심사 여부, 읽기·쓰기 scope, 비용, 데이터 이동 지역 모두 미확인. 지원할 공급자 선택은 사용자 결정.",
    "evidence": [
      "docs/design/agent-manager-smb-expansion.md:34",
      "src/infrastructure/composition/runtime.py:691"
    ]
  },
  {
    "id": "global-10",
    "status": "not_assessed",
    "reason": "Lovable: 조사:없음/계약:없음(공통 MCP 허용목록 런타임만 있고 공급자별 포트·DTO 없음)/로컬:없음/실제품:없음. 필요 조건: 고객 계정, OAuth 앱 등록·심사 여부, 읽기·쓰기 scope, 비용, 데이터 이동 지역 모두 미확인. 지원할 공급자 선택은 사용자 결정.",
    "evidence": [
      "docs/design/agent-manager-smb-expansion.md:34",
      "src/infrastructure/composition/runtime.py:691"
    ]
  },
  {
    "id": "global-11",
    "status": "not_assessed",
    "reason": "Notion: 조사:없음/계약:없음(공통 MCP 허용목록 런타임만 있고 공급자별 포트·DTO 없음)/로컬:없음/실제품:없음. 필요 조건: 고객 계정, OAuth 앱 등록·심사 여부, 읽기·쓰기 scope, 비용, 데이터 이동 지역 모두 미확인. 지원할 공급자 선택은 사용자 결정.",
    "evidence": [
      "docs/design/agent-manager-smb-expansion.md:34",
      "src/infrastructure/composition/runtime.py:691"
    ]
  },
  {
    "id": "global-12",
    "status": "not_assessed",
    "reason": "Shopify: 조사:없음/계약:없음(공통 MCP 허용목록 런타임만 있고 공급자별 포트·DTO 없음)/로컬:없음/실제품:없음. 필요 조건: 고객 계정, OAuth 앱 등록·심사 여부, 읽기·쓰기 scope, 비용, 데이터 이동 지역 모두 미확인. 지원할 공급자 선택은 사용자 결정.",
    "evidence": [
      "docs/design/agent-manager-smb-expansion.md:34",
      "src/infrastructure/composition/runtime.py:691"
    ]
  },
  {
    "id": "global-13",
    "status": "not_assessed",
    "reason": "Slack: 조사:없음/계약:없음(공통 MCP 허용목록 런타임만 있고 공급자별 포트·DTO 없음)/로컬:없음/실제품:없음. 필요 조건: 고객 계정, OAuth 앱 등록·심사 여부, 읽기·쓰기 scope, 비용, 데이터 이동 지역 모두 미확인. 지원할 공급자 선택은 사용자 결정.",
    "evidence": [
      "docs/design/agent-manager-smb-expansion.md:34",
      "src/infrastructure/composition/runtime.py:691"
    ]
  },
  {
    "id": "global-14",
    "status": "not_assessed",
    "reason": "Stripe: 조사:없음/계약:없음(공통 MCP 허용목록 런타임만 있고 공급자별 포트·DTO 없음)/로컬:없음/실제품:없음. 필요 조건: 고객 계정, OAuth 앱 등록·심사 여부, 읽기·쓰기 scope, 비용, 데이터 이동 지역 모두 미확인. 지원할 공급자 선택은 사용자 결정. 이 레포의 결제는 토스페이먼츠(자사 구독)이며 Stripe 코드는 없음.",
    "evidence": [
      "docs/design/agent-manager-smb-expansion.md:34",
      "src/infrastructure/composition/runtime.py:691"
    ]
  },
  {
    "id": "global-15",
    "status": "not_assessed",
    "reason": "Zoom: 조사:없음/계약:없음(공통 MCP 허용목록 런타임만 있고 공급자별 포트·DTO 없음)/로컬:없음/실제품:없음. 필요 조건: 고객 계정, OAuth 앱 등록·심사 여부, 읽기·쓰기 scope, 비용, 데이터 이동 지역 모두 미확인. 지원할 공급자 선택은 사용자 결정.",
    "evidence": [
      "docs/design/agent-manager-smb-expansion.md:34",
      "src/infrastructure/composition/runtime.py:691"
    ]
  },
  {
    "id": "global-16",
    "status": "not_assessed",
    "reason": "Facebook 사업 계정: 조사:없음/계약:없음/로컬:없음/실제품:없음. 필요 조건: Meta 앱 등록·심사, 사업 계정 권한. 사용자 결정, Meta 심사 대기.",
    "evidence": [
      "docs/design/agent-manager-smb-expansion.md:34",
      "src/infrastructure/api/growth.py:5"
    ]
  },
  {
    "id": "global-17",
    "status": "not_assessed",
    "reason": "Instagram 사업 계정: 조사:부분(2026-06-19 실존검증, 재확인 필요)/계약:부분(내부 예약 InstagramSchedule만, 외부 게시 어댑터는 삭제됨)/로컬:부분(내부 예약 시험 파일 존재, 통과 기록 미확인)/실제품:없음. 필요 조건: Meta 앱 심사(instagram_content_publish), Reels 90초 초과 게시 불가. 사용자 결정.",
    "evidence": [
      "docs/specs/내가게매니저_데이터소스_리서치_v1.0.md:349",
      "src/domain/entities/phase2_growth.py:207",
      "src/application/use_cases/phase2_growth.py:166",
      "src/infrastructure/api/growth.py:5",
      "test/unit/phase2/test_growth.py"
    ]
  },
  {
    "id": "CONN-KR-01",
    "status": "not_assessed",
    "reason": "네이버 스마트스토어: 조사:부분(official_docs_status=reviewed_in_research_20261004, 조사 원본 미확인)/계약:없음/로컬:없음/실제품:없음. 필요 조건: 커머스솔루션 입점 심사, 판매자 계정, 앱 키. 판매자 ID·비밀번호 수집 금지. 사용자 결정(입점 신청).",
    "evidence": [
      "docs/release/plan68/expanded-acceptance-matrix.json:352",
      "docs/plans/PLAN_69_smb_work_packages.md:203"
    ]
  },
  {
    "id": "CONN-KR-02",
    "status": "not_assessed",
    "reason": "네이버 스마트플레이스: 조사:부분(권한 미확인으로 기록)/계약:없음/로컬:없음/실제품:없음. 필요 조건: 솔루션 제휴 계약. 지역검색 어댑터(naver_local_search.py)로 대체 금지. 사용자 결정(제휴 문의).",
    "evidence": [
      "docs/release/plan68/expanded-acceptance-matrix.json:362",
      "src/infrastructure/drivers/naver_local_search.py"
    ]
  },
  {
    "id": "CONN-KR-03",
    "status": "not_assessed",
    "reason": "토스플레이스: 조사:부분(2026-06-19, 2026-10-04)/계약:부분(PosProvider, map_tossplace_sales, 서명 웹훅 인입; 아웃바운드 드라이버 삭제, 엔드포인트 DRAFT)/로컬:부분(매퍼·정규화 시험 존재, PG 13건은 TESTING.md 기록이며 현재 후보 재실행 미확인)/실제품:없음. 필요 조건: 파트너 계약, 가맹점 앱 설치와 동의, 접근 키. pos_connections를 만드는 제품 경로가 src에 없음. 사용자 결정(파트너 계약).",
    "evidence": [
      "docs/specs/내가게매니저_데이터소스_리서치_v1.0.md:352",
      "docs/release/plan68/expanded-acceptance-matrix.json:372",
      "src/infrastructure/drivers/pos_sales.py:27",
      "src/infrastructure/api/pos_webhooks.py",
      "src/domain/entities/phase2_foundations.py:82",
      "test/unit/drivers/test_pos_sales_mapper.py"
    ]
  },
  {
    "id": "CONN-KR-04",
    "status": "not_assessed",
    "reason": "카페24: 조사:부분(reviewed_in_research_20261004)/계약:없음/로컬:없음/실제품:없음. 필요 조건: 쇼핑몰별 OAuth 동의·scope·토큰 갱신·쿼터. 회원 자료는 PLAN66 GOV D66-07 범위 결정 뒤. 사용자 결정(앱 등록·범위).",
    "evidence": [
      "docs/release/plan68/expanded-acceptance-matrix.json:382"
    ]
  },
  {
    "id": "CONN-KR-05",
    "status": "held",
    "reason": "쿠팡: 보류 gcp_deploy_hold_ip_allowlist. 조사:부분(reviewed_in_research_20261004)/계약:없음/로컬:없음/실제품:없음. 필요 조건: 판매자 Open API 키, IP 허용(배포 환경에 묶임). GCP 보류 해제 뒤에만 실제 연결 가능하며 임의로 해제하지 않음.",
    "evidence": [
      "docs/release/plan68/expanded-acceptance-matrix.json:392"
    ]
  },
  {
    "id": "CONN-KR-06",
    "status": "held",
    "reason": "카카오 알림톡: 보류 kakao_external_hold. 조사:부분(reviewed_in_research_20261004)/계약:없음(카카오 드라이버 삭제, KAKAO_PILOT_TOPICS 빈 집합)/로컬:없음/실제품:없음. 필요 조건: 채널, 승인 템플릿, 공식 딜러 계약. 공급자 발송 수락을 고객 도달로 기록하지 않음.",
    "evidence": [
      "docs/release/plan68/expanded-acceptance-matrix.json:402",
      "src/domain/services/notification_channel_policy.py:64",
      "src/infrastructure/drivers/notify.py"
    ]
  },
  {
    "id": "CONN-KR-07",
    "status": "held",
    "reason": "카카오 상담톡: 보류 kakao_external_hold. 조사:부분/계약:없음/로컬:없음/실제품:없음. 필요 조건: 상담 솔루션 계약, 대화 수신·응답 범위. 개인 카톡 이력 수집으로 확대하지 않음.",
    "evidence": [
      "docs/release/plan68/expanded-acceptance-matrix.json:412"
    ]
  },
  {
    "id": "CONN-KR-08",
    "status": "held",
    "reason": "카카오 브랜드 메시지: 보류 kakao_external_hold. 조사:부분/계약:없음/로컬:없음/실제품:없음. 필요 조건: 광고 대상·채널 심사·딜러 요건, 고객별 수신 동의. 알림톡 승인을 광고 발송에 재사용하지 않음.",
    "evidence": [
      "docs/release/plan68/expanded-acceptance-matrix.json:422"
    ]
  },
  {
    "id": "CONN-KR-09",
    "status": "not_assessed",
    "reason": "팝빌: 조사:부분(reviewed_in_research_20261004)/계약:없음(src에서 팝빌·popbill 0건)/로컬:없음/실제품:없음. 필요 조건: 계약·요금제. 홈택스수집은 공급자의 스크래핑 방식이라 연결 설명에 수집 방식 표시 필요. 사용자 결정(계약).",
    "evidence": [
      "docs/release/plan68/expanded-acceptance-matrix.json:432",
      "docs/plans/PLAN_69_smb_work_packages.md:215"
    ]
  },
  {
    "id": "CONN-KR-10",
    "status": "not_assessed",
    "reason": "이카운트: 조사:부분(reviewed_in_research_20261004)/계약:없음/로컬:없음/실제품:없음. 필요 조건: 고객 계정, 인증키, 메뉴별 입력·조회 지원 확인. 양방향(발주 생성 등) 지원을 가정하지 않음. 테스트 계정 확보 필요(추정). 사용자 결정(범위).",
    "evidence": [
      "docs/release/plan68/expanded-acceptance-matrix.json:442",
      "docs/plans/PLAN_69_smb_work_packages.md:87"
    ]
  },
  {
    "id": "CONN-KR-11",
    "status": "not_assessed",
    "reason": "기업마당: 조사:있음(2026-06-19, 2026-10-04)/계약:있음(BizinfoDriver 매퍼, build_bizinfo_driver, egress 정책, GRANT_SOURCES)/로컬:있음(fetch·ingest 시험)/실제품:부분(2026-08-16 실키 실행 기록, 현재 후보 재실행 미확인; 라이브 시험은 BIZINFO_CRTFC_KEY 없으면 skip). 필요 조건: 공공데이터 인증키(이름만 확인, 값 미조회). 신청 지역·대상·첨부 정규화는 P69-G01 소유.",
    "evidence": [
      "docs/specs/내가게매니저_데이터소스_리서치_v1.0.md:342",
      "docs/release/plan68/expanded-acceptance-matrix.json:452",
      "src/infrastructure/drivers/bizinfo.py",
      "src/infrastructure/composition/parts.py:1704",
      "src/infrastructure/composition/parts.py:2185",
      "test/integration/test_bizinfo_fetch.py",
      "test/integration/test_bizinfo_ingest_live.py:17",
      "docs/plans/PLAN_46_donor_activation.md:751"
    ]
  },
  {
    "id": "CONN-KR-12",
    "status": "not_assessed",
    "reason": "배달앱·다른 POS·예약툴·구인 서비스: 조사:없음(official_docs_status=not_reviewed)/계약:없음/로컬:없음/실제품:없음. 제품별 API 존재와 권한이 미확인이며 확인 못함을 'API 없음'으로 기록하지 않음. 사용자 결정(대상 제품 선택). 현재는 허용된 내보내기 파일로 준비 업무부터 검증.",
    "evidence": [
      "docs/release/plan68/expanded-acceptance-matrix.json:462"
    ]
  },
  {
    "id": "data-1",
    "status": "not_assessed",
    "reason": "K-Startup: 조사:부분(후보 표에만 있고 실존검증 표에 행 없음)/계약:부분(GRANT_SOURCES kstartup, GrantCatalog 주석)/로컬:없음(드라이버 없음)/실제품:없음. 필요 조건: 인증키 또는 프록시.",
    "evidence": [
      "docs/specs/내가게매니저_데이터소스_리서치_v1.0.md:192",
      "src/domain/value_objects/grant_source.py:50",
      "src/domain/value_objects/driver_data.py:46"
    ]
  },
  {
    "id": "data-2",
    "status": "not_assessed",
    "reason": "소진공 상권 정보: 조사:부분(2026-06-19, data.go.kr 15012005)/계약:없음(region 매퍼 삭제)/로컬:없음/실제품:없음. 필요 조건: 활용신청과 인증키, 개발계정 월 1만건. 출시 범위 포함 여부는 사용자 결정.",
    "evidence": [
      "docs/specs/내가게매니저_데이터소스_리서치_v1.0.md:343",
      "docs/operations/REMAINING_WORK_20260906.md:1055(ext-pub-3)"
    ]
  },
  {
    "id": "data-3",
    "status": "not_assessed",
    "reason": "기상청 날씨: 조사:부분(2026-06-19, data.go.kr 15084084)/계약:없음(weather 매퍼 삭제)/로컬:없음/실제품:없음. 필요 조건: 활용신청과 인증키.",
    "evidence": [
      "docs/specs/내가게매니저_데이터소스_리서치_v1.0.md:344",
      "docs/operations/REMAINING_WORK_20260906.md:1055(ext-pub-3)"
    ]
  },
  {
    "id": "data-4",
    "status": "not_assessed",
    "reason": "법제처 법령 근거: 조사:부분(2026-06-19)/계약:있음(LawDriver, LawText, build_law_driver, egress 정책)/로컬:있음(driver·OKF 적재 시험)/실제품:없음(라이브 시험은 LAW_OC, OPENAI_API_KEY, KP_DATABASE_URL 세 값이 필요하고 2026-08-16 기록상 열리지 않았음; 이후 실행 미확인). 계산에는 쓰지 않고 근거 인용만.",
    "evidence": [
      "docs/specs/내가게매니저_데이터소스_리서치_v1.0.md:347",
      "src/infrastructure/drivers/law.py",
      "src/infrastructure/composition/parts.py:1729",
      "src/infrastructure/composition/parts.py:2178",
      "test/integration/test_law_driver.py",
      "test/integration/test_law_ingest_live.py:3",
      "docs/plans/PLAN_46_donor_activation.md:823"
    ]
  },
  {
    "id": "data-5",
    "status": "not_assessed",
    "reason": "국세청 사업자등록 진위·상태: 조사:부분(2026-06-19, data.go.kr 15081808)/계약:부분(value object와 포트 언급만, 드라이버·조립 함수 삭제)/로컬:없음/실제품:없음. 온보딩 사업자 인증이 결정 D10으로 제거되어 소비자가 없음. 되살릴지 사용자 결정.",
    "evidence": [
      "docs/specs/내가게매니저_데이터소스_리서치_v1.0.md:345",
      "src/domain/value_objects/driver_data.py:97",
      "src/domain/interfaces/ports/onboarding.py:3",
      "docs/operations/REMAINING_WORK_20260906.md:1050(ext-pub-2)"
    ]
  },
  {
    "id": "data-6",
    "status": "not_assessed",
    "reason": "국토교통부 실거래가: 조사:부분(2026-06-19)/계약:없음(도구 이름 molit_fetch만)/로컬:없음/실제품:없음. 필요 조건: 활용신청과 인증키.",
    "evidence": [
      "docs/specs/내가게매니저_데이터소스_리서치_v1.0.md:346",
      "src/domain/entities/phase2_growth.py:543"
    ]
  },
  {
    "id": "data-7",
    "status": "not_assessed",
    "reason": "CODEF: 조사:부분(2026-06-19, 구독형 유료, 데모 3개월·일 100건)/계약:부분(PosProvider codef, map_codef_card_sales, 웹훅 분기; 아웃바운드 드라이버 삭제)/로컬:부분(매퍼 시험 존재)/실제품:없음. 필요 조건: 유료 구독 계약과 접근 토큰(이름 CODEF_ACCESS_TOKEN만 확인). 사용자 결정(계약·비용).",
    "evidence": [
      "docs/specs/내가게매니저_데이터소스_리서치_v1.0.md:353",
      "src/domain/entities/phase2_foundations.py:82",
      "src/infrastructure/drivers/pos_sales.py",
      "src/infrastructure/api/pos_webhooks.py:248",
      "test/unit/drivers/test_pos_sales_mapper.py"
    ]
  },
  {
    "id": "data-8",
    "status": "not_assessed",
    "reason": "Google Business Profile 리뷰: 조사:부분(2026-06-19, OAuth2와 관리자 승인)/계약:부분(ReviewPlatform google, 서명 웹훅 인입; 답글 게시 어댑터 삭제)/로컬:부분(웹훅 PG 시험 10건은 모듈 docstring 기록, 현재 후보 재실행 미확인)/실제품:없음. 필요 조건: Google 승인 절차, 쿼터·다점포 location 관리(research :253에서 미해결). review_connections를 만드는 제품 경로가 src에 없음. 사용자 결정.",
    "evidence": [
      "docs/specs/내가게매니저_데이터소스_리서치_v1.0.md:348",
      "docs/specs/내가게매니저_데이터소스_리서치_v1.0.md:253",
      "src/domain/entities/phase2_growth.py:13",
      "src/infrastructure/api/review_webhooks.py",
      "test/harness/test_review_webhook_wiring.py"
    ]
  }
]
```

### 5.3 feature_tasks[].external_condition (64개)

대장의 각 기능 `external_condition`의 status·reason·evidence에 대응합니다. evidence는 1개 문자열에 근거를 묶었습니다.

```json
[
  {
    "id": "P71-F001",
    "status": "not_assessed",
    "reason": "[공통만] 추가 외부 조건 없음(추정). 기존 대화·멱등 접수·현재 권한 API가 정본.",
    "evidence": [
      "ledger hard_contracts '기존 대화·멱등 접수·현재 권한'; 검토자 확인 전이므로 not_applicable_with_evidence로 올리지 않음."
    ]
  },
  {
    "id": "P71-F002",
    "status": "not_assessed",
    "reason": "[공통만] 추가 외부 조건 없음(추정). 내부 003·005 선행.",
    "evidence": [
      "ledger completion_dependencies"
    ]
  },
  {
    "id": "P71-F003",
    "status": "not_assessed",
    "reason": "[있음] 로컬 구현은 외부 조건 없음. 앱 종료 뒤 실제 자동 수행의 운영 인수에는 worker·Scheduler 배포가 필요하고 이는 GCP 접촉 보류에 종속.",
    "evidence": [
      "docs/plans/PLAN_62_production_platform_v2.md:193(D62-12), docs/operations/REMAINING_WORK_20260906.md:1406(8.5). 운영 인수 시점만 해당(추정)."
    ]
  },
  {
    "id": "P71-F004",
    "status": "not_assessed",
    "reason": "[있음] F003과 같음. 새 자료의 원천(예약·지원 원천)은 해당 공급자 조건을 상속.",
    "evidence": [
      "REMAINING_WORK_20260906.md:1406(8.5); 원천별 조건은 2절 참조"
    ]
  },
  {
    "id": "P71-F005",
    "status": "not_assessed",
    "reason": "[공통만] 추가 외부 조건 없음(추정). 사람의 실제 판정은 별도 증거.",
    "evidence": [
      "ledger effect_policy"
    ]
  },
  {
    "id": "P71-F006",
    "status": "not_assessed",
    "reason": "[공통만] 추가 외부 조건 없음(추정). 평가에서는 시험 adapter로 외부 효과를 차단.",
    "evidence": [
      "ledger effect_policy"
    ]
  },
  {
    "id": "P71-F007",
    "status": "not_assessed",
    "reason": "[공통만] 추가 외부 조건 없음(추정).",
    "evidence": [
      "ledger hard_contracts"
    ]
  },
  {
    "id": "P71-F008",
    "status": "not_assessed",
    "reason": "[공통만] 추가 외부 조건 없음(추정). 기억은 사용자 선택대로 agent_store.",
    "evidence": [
      "docs/plans/PLAN_00_index.md:141 (PLAN_70 행)"
    ]
  },
  {
    "id": "P71-F009",
    "status": "not_assessed",
    "reason": "[공통만] 추가 외부 조건 없음(추정). 변경 대상이 외부 시스템이면 해당 대상의 조건을 상속.",
    "evidence": [
      "ledger hard_contracts '변경 대상의 typed writer·승인'"
    ]
  },
  {
    "id": "P71-F010",
    "status": "not_assessed",
    "reason": "[미확인] 원천 공급자(메일·캘린더·뉴스)가 대장에 지정되지 않음. 연동 후보 37개에도 해당 서비스가 없음.",
    "evidence": [
      "미확인 사유: 049 원천 계약이 new_contract이고 후보 목록에 메일·캘린더 항목이 없음(docs/release/plan71/feature-work-packages.md:1063~1081). 대상 공급자는 사용자 결정 필요."
    ]
  },
  {
    "id": "P71-F011",
    "status": "not_assessed",
    "reason": "[공통만] 추가 외부 조건 없음(추정). 외부 공유는 F060.",
    "evidence": [
      "ledger completion_dependencies '공유는060'"
    ]
  },
  {
    "id": "P71-F012",
    "status": "not_assessed",
    "reason": "[있음] 음성 전사 provider, 실제 기기, 음성 동의·보존 정책. 전사 provider 설정 이름은 .env.example에서 찾지 못함.",
    "evidence": [
      "docs/design/adlc-engine-product-completion-20261010.md:71('실 공급자와 제품 인수 미검증'); docs/release/plan71/feature-work-packages.md:209. provider 선택은 사용자 결정 필요."
    ]
  },
  {
    "id": "P71-F013",
    "status": "not_assessed",
    "reason": "[공통만] 외부 서비스 조건 없음(추정). 저성능 기기 시험용 기기 환경만 필요.",
    "evidence": [
      "feature-work-packages.md의 F013 ADLC·Engine 항목이 device_browser_and_application"
    ]
  },
  {
    "id": "P71-F014",
    "status": "not_assessed",
    "reason": "[있음] 전달 확인의 외부 채널. 현재 알림은 웹 인앱 하나이고 카카오는 보류, 문자·이메일 드라이버 없음.",
    "evidence": [
      "docs/operations/REMAINING_WORK_20260906.md:1022(ext-kakao-1), src/domain/services/notification_channel_policy.py:64"
    ]
  },
  {
    "id": "P71-F015",
    "status": "not_assessed",
    "reason": "[공통만] 추가 외부 조건 없음(추정). 사진은 F016.",
    "evidence": [
      "ledger completion_dependencies"
    ]
  },
  {
    "id": "P71-F016",
    "status": "not_assessed",
    "reason": "[있음] 스토리지 공급자 확정(현재 Supabase Storage, GCS 이전은 PLAN_63 미착수).",
    "evidence": [
      "docs/plans/PLAN_00_index.md:131(PLAN_63 Draft 미착수), pyproject.toml google-cloud-storage 의존"
    ]
  },
  {
    "id": "P71-F017",
    "status": "not_assessed",
    "reason": "[있음] 외부 연락(응급·업체)은 070(검토된 MCP·sandbox·커스텀 연동) 소관이라 연락 채널이 정해져야 함. 사건 처리 자체는 내부.",
    "evidence": [
      "ledger completion_dependencies '외부연락만070'"
    ]
  },
  {
    "id": "P71-F018",
    "status": "not_assessed",
    "reason": "[공통만] 추가 외부 조건 없음(추정). 직원 알림은 F019.",
    "evidence": [
      "ledger completion_dependencies"
    ]
  },
  {
    "id": "P71-F019",
    "status": "not_assessed",
    "reason": "[있음] 직원 연락의 외부 발송 채널. 인앱 전달은 구현됐으나 카카오는 보류이고 대체 채널이 없음. 22~08시 보류와 실회신 확인이 필요.",
    "evidence": [
      "src/infrastructure/drivers/notify.py(모듈 docstring), src/domain/services/notification_channel_policy.py:64, docs/operations/REMAINING_WORK_20260906.md:1022. 카카오 보류는 해제하지 않음."
    ]
  },
  {
    "id": "P71-F020",
    "status": "not_assessed",
    "reason": "[공통만] 추가 외부 조건 없음(추정).",
    "evidence": [
      "ledger hard_contracts"
    ]
  },
  {
    "id": "P71-F021",
    "status": "held",
    "reason": "[있음] 독립 노무 전문가의 검수 서명(LAB-01)과 요율·고시 데이터의 최신 확인.",
    "evidence": [
      "docs/release/plan68/implementation-status.json:18(preserved_holds LAB-01 independent signoff), TESTING.md:56(lab01 두 항목 release_claim_allowed=false)"
    ]
  },
  {
    "id": "P71-F022",
    "status": "not_assessed",
    "reason": "[공통만] 추가 외부 조건 없음(추정). 직원 진입은 F047의 인증 조건을 상속.",
    "evidence": [
      "ledger hard_contracts '본인 업무·근무표·기록 API'"
    ]
  },
  {
    "id": "P71-F023",
    "status": "not_assessed",
    "reason": "[미확인] 계정 활성·회수 대상이 어떤 외부 서비스인지 대장에 없음.",
    "evidence": [
      "미확인 사유: 'new_contract'이며 대상 서비스 미지정. F055와 연결되는지 사용자 확인 필요."
    ]
  },
  {
    "id": "P71-F024",
    "status": "not_assessed",
    "reason": "[있음] 정산·입금 원천: POS(토스플레이스 등), 카드 집계(CODEF), 은행. 파일 import(F050)로 먼저 가능.",
    "evidence": [
      "docs/release/plan68/expanded-acceptance-matrix.json:372(CONN-KR-03), 2절 data-7"
    ]
  },
  {
    "id": "P71-F025",
    "status": "not_assessed",
    "reason": "[공통만] 추가 외부 조건 없음(추정). 입력은 typed 원천(수기·파일).",
    "evidence": [
      "ledger hard_contracts '현재 결정론 계산·typed 원천'"
    ]
  },
  {
    "id": "P71-F026",
    "status": "not_assessed",
    "reason": "[있음] 거래·비용 원천은 F050·F051 조건을 상속(파일 import 또는 POS).",
    "evidence": [
      "ledger hard_contracts '050/051 해당 원천'"
    ]
  },
  {
    "id": "P71-F027",
    "status": "not_assessed",
    "reason": "[있음] 세무 담당자 수신 경로(이메일·공유 링크)와 제한 공유 권한. 홈택스 수집(팝빌)은 스크래핑 방식이라 제품 검증 전 사용 금지.",
    "evidence": [
      "docs/plans/PLAN_69_smb_work_packages.md:215, docs/release/plan68/expanded-acceptance-matrix.json:432"
    ]
  },
  {
    "id": "P71-F028",
    "status": "not_assessed",
    "reason": "[있음] 세무 전문가 검토 gate와 세율·효력일 ruleset의 책임자. 자동 신고는 범위 밖.",
    "evidence": [
      "ledger hard_contracts '새 ruleset·효력일·입력범위·전문가 책임'; TESTING.md:56 사인오프 관례"
    ]
  },
  {
    "id": "P71-F029",
    "status": "not_assessed",
    "reason": "[있음] 청구서·세금계산서 발행 방식 결정(팝빌 등)과 입금 원천. 범위 결정 전까지 외부 조건은 미정.",
    "evidence": [
      "docs/plans/PLAN_69_smb_work_packages.md:233, docs/operations/REMAINING_WORK_20260906.md:1065(ext-tax-1, 2026-09-06 기록)"
    ]
  },
  {
    "id": "P71-F030",
    "status": "not_assessed",
    "reason": "[있음] 공공데이터 키 BIZINFO_CRTFC_KEY, K-Startup 원천, 소스 감시 Job·Scheduler 배포.",
    "evidence": [
      "docs/plans/PLAN_46_donor_activation.md:751, docs/operations/REMAINING_WORK_20260906.md:1000(ext-pub-1)"
    ]
  },
  {
    "id": "P71-F031",
    "status": "not_assessed",
    "reason": "[공통만] F030의 공고 원천 조건을 상속. 제출은 사람이 하므로 외부 제출 계정 불필요(추정).",
    "evidence": [
      "ledger work '사람 제출 인계'"
    ]
  },
  {
    "id": "P71-F032",
    "status": "not_assessed",
    "reason": "[공통만] 기본은 내부 원장. 이카운트(CONN-KR-10) 같은 외부 재고 연동은 선택이며 별도 판정.",
    "evidence": [
      "docs/plans/PLAN_69_smb_work_packages.md:87"
    ]
  },
  {
    "id": "P71-F033",
    "status": "not_assessed",
    "reason": "[있음] 검증된 판매 시계열(F051 조건)과 선택 입력인 기상청(data-3).",
    "evidence": [
      "docs/specs/내가게매니저_데이터소스_리서치_v1.0.md:344"
    ]
  },
  {
    "id": "P71-F034",
    "status": "not_assessed",
    "reason": "[있음] 공급업체 발주 전달 채널(외부 발송 수신 서비스 없음)과 이카운트 등 export 대상.",
    "evidence": [
      "src/infrastructure/outbox/http_dispatcher.py(X-StoreOS-Signature 수신 라우트가 src에 없음, 재확인)"
    ]
  },
  {
    "id": "P71-F035",
    "status": "not_assessed",
    "reason": "[있음] 문의 수신 채널(스마트스토어 문의, 카카오 상담톡 보류 등)이 미정.",
    "evidence": [
      "docs/release/plan68/expanded-acceptance-matrix.json:352,412"
    ]
  },
  {
    "id": "P71-F036",
    "status": "not_assessed",
    "reason": "[있음] 예약 원천이 미확정. 네이버 예약 연동 확보는 전제로 하지 않음.",
    "evidence": [
      "docs/design/agent-manager-smb-expansion.md(1.2 예약형 서비스 행), docs/release/plan68/expanded-acceptance-matrix.json:362,462"
    ]
  },
  {
    "id": "P71-F037",
    "status": "not_assessed",
    "reason": "[있음] Google Business Profile OAuth·승인. 네이버·카카오맵·배민은 공식 답글 API가 없어 초안과 사람 게시.",
    "evidence": [
      "docs/specs/내가게매니저_데이터소스_리서치_v1.0.md:348,351"
    ]
  },
  {
    "id": "P71-F038",
    "status": "held",
    "reason": "[있음] 발송 채널: 카카오 알림톡·브랜드 메시지는 보류, 대체 채널 없음. 고객별 수신 동의와 빈도 규칙.",
    "evidence": [
      "docs/release/plan68/expanded-acceptance-matrix.json:402,422; src/domain/services/notification_channel_policy.py:64"
    ]
  },
  {
    "id": "P71-F039",
    "status": "not_assessed",
    "reason": "[있음] Instagram·Facebook 사업 계정 연결과 Meta 앱 심사. 현재는 내부 예약만 있고 실게시 어댑터는 삭제됨.",
    "evidence": [
      "src/infrastructure/api/growth.py:5, docs/specs/내가게매니저_데이터소스_리서치_v1.0.md:349"
    ]
  },
  {
    "id": "P71-F040",
    "status": "not_assessed",
    "reason": "[미확인] 광고 집행 플랫폼이 대장에 없음. 예산 승인과 F038 채널 조건을 상속.",
    "evidence": [
      "미확인 사유: 후보 37개에 광고 플랫폼(네이버·Meta 광고 등)이 없음. 사용자 결정 필요."
    ]
  },
  {
    "id": "P71-F041",
    "status": "not_assessed",
    "reason": "[공통만] 추가 외부 조건 없음(추정).",
    "evidence": [
      "ledger hard_contracts"
    ]
  },
  {
    "id": "P71-F042",
    "status": "not_assessed",
    "reason": "[있음] 소진공 상권(data-2), 국토부 실거래가(data-6) 활용신청과 키. 코드는 삭제되어 새로 필요.",
    "evidence": [
      "docs/specs/내가게매니저_데이터소스_리서치_v1.0.md:343,346; docs/operations/REMAINING_WORK_20260906.md:1055(ext-pub-3)"
    ]
  },
  {
    "id": "P71-F043",
    "status": "not_assessed",
    "reason": "[있음] F042의 원천 조건을 상속.",
    "evidence": [
      "ledger hard_contracts '필요한042자료'"
    ]
  },
  {
    "id": "P71-F044",
    "status": "not_assessed",
    "reason": "[공통만] 추가 외부 조건 없음(추정). 내부 다매장 자료.",
    "evidence": [
      "ledger hard_contracts"
    ]
  },
  {
    "id": "P71-F045",
    "status": "not_assessed",
    "reason": "[공통만] 추가 외부 조건 없음(추정).",
    "evidence": [
      "ledger hard_contracts"
    ]
  },
  {
    "id": "P71-F046",
    "status": "not_assessed",
    "reason": "[공통만] 추가 외부 조건 없음(추정).",
    "evidence": [
      "ledger hard_contracts"
    ]
  },
  {
    "id": "P71-F047",
    "status": "not_assessed",
    "reason": "[있음] 인증 공급자 설정(Supabase Auth 콘솔의 OAuth provider, 카카오·네이버 OIDC). GCP 이전(PLAN_63)은 미착수. 실인증은 별도 인수.",
    "evidence": [
      ".env.example:149~151(OAuth provider 목록 이름), docs/plans/PLAN_00_index.md:131"
    ]
  },
  {
    "id": "P71-F048",
    "status": "not_assessed",
    "reason": "[있음] F047의 인증 공급자 조건을 상속(세션 회수의 실제 반영).",
    "evidence": [
      "ledger hard_contracts '047 identity·membership'"
    ]
  },
  {
    "id": "P71-F049",
    "status": "not_assessed",
    "reason": "[있음] 공급자별 계정·scope·credential·해제. 37개 연동 후보 전체의 조건이 여기로 모임.",
    "evidence": [
      "2절 전체; docs/release/plan71/feature-work-packages.md:795~801"
    ]
  },
  {
    "id": "P71-F050",
    "status": "not_assessed",
    "reason": "[공통만] 파일·직접 입력은 외부 조건 없음(추정). API import는 공급자별 조건(F049)을 상속.",
    "evidence": [
      "ledger hard_contracts '원본·형식·매핑·중복키·배치'"
    ]
  },
  {
    "id": "P71-F051",
    "status": "not_assessed",
    "reason": "[있음] POS 파트너 계약과 가맹점 동의(토스플레이스, CODEF), 마켓 API(스마트스토어, 카페24, 쿠팡). 연결 행을 만드는 제품 경로가 src에 없음.",
    "evidence": [
      "docs/release/plan68/expanded-acceptance-matrix.json:352,372,382,392; docs/operations/REMAINING_WORK_20260906.md:1034(ext-pos-2), :1045(ext-pos-4)"
    ]
  },
  {
    "id": "P71-F052",
    "status": "not_assessed",
    "reason": "[공통만] 추가 외부 조건 없음(추정). 업종별 첫 업무의 원천 조건은 해당 기능을 상속.",
    "evidence": [
      "ledger hard_contracts"
    ]
  },
  {
    "id": "P71-F053",
    "status": "not_assessed",
    "reason": "[있음] 임베딩 provider(OpenAI, 국외이전 검토 대상), 지식 플레인 DB, 스토리지.",
    "evidence": [
      ".env.example:247(국외이전 주석), test/integration/test_law_ingest_live.py:3(KP_DATABASE_URL 필요)"
    ]
  },
  {
    "id": "P71-F054",
    "status": "not_assessed",
    "reason": "[공통만] 추가 외부 조건 없음(추정). 법적 판정은 별도.",
    "evidence": [
      "ledger completion_dependencies '법적 판정 별도'"
    ]
  },
  {
    "id": "P71-F055",
    "status": "not_assessed",
    "reason": "[있음] 공급자별 고객 계정·위임·회수 절차(F049 상속).",
    "evidence": [
      "ledger hard_contracts '공급자별 계정·위임·회수'"
    ]
  },
  {
    "id": "P71-F056",
    "status": "not_assessed",
    "reason": "[있음] 토스페이먼츠 시크릿 키(test/live)와 위젯 클라이언트 키, 실 공급자 인수.",
    "evidence": [
      "src/infrastructure/drivers/toss_billing.py(모듈 docstring), scripts/ops/emit_github_variables.py:56"
    ]
  },
  {
    "id": "P71-F057",
    "status": "not_assessed",
    "reason": "[있음] F056 조건 + 반복 청구 worker 배포(GCP 보류 종속).",
    "evidence": [
      "scripts/workers/run_recurring_billing.py, PLAN_62 D62-12"
    ]
  },
  {
    "id": "P71-F058",
    "status": "not_assessed",
    "reason": "[공통만] 추가 외부 조건 없음(추정). 내부 역할 계층.",
    "evidence": [
      "ledger hard_contracts '현재 역할 계층·Inquiry'"
    ]
  },
  {
    "id": "P71-F059",
    "status": "not_assessed",
    "reason": "[공통만] 추가 외부 조건 없음(추정). 지원 담당 신원은 내부.",
    "evidence": [
      "ledger hard_contracts"
    ]
  },
  {
    "id": "P71-F060",
    "status": "not_assessed",
    "reason": "[있음] 전문가 수신 경로와 스토리지 다운로드·만료 링크 반영.",
    "evidence": [
      "ledger work 'artifact검증/다운로드·기한/권한회수'"
    ]
  },
  {
    "id": "P71-F061",
    "status": "not_assessed",
    "reason": "[있음] 스토리지·백업·LangSmith 등 외부 sink의 개별 삭제·retention API 실제 반영. DB 백업 복원은 GCP 보류와 연결(추정).",
    "evidence": [
      "docs/design/adlc-engine-application-design-20261010.md:285"
    ]
  },
  {
    "id": "P71-F062",
    "status": "not_assessed",
    "reason": "[미확인] 이 레포 밖의 외부 앱(마이파이소 데모)과 실상담 수신처. 외부 repo는 이번에 열람하지 못함.",
    "evidence": [
      "docs/plans/PLAN_67_public_demo.md:5(외부 구현 계획 포인터)"
    ]
  },
  {
    "id": "P71-F063",
    "status": "held",
    "reason": "[있음] 고객 파일럿 대상과 실원천, 설문 도구. 고객 파일럿 보류 유지.",
    "evidence": [
      "docs/plans/PLAN_71_adlc_engine_product_completion.md:276"
    ]
  },
  {
    "id": "P71-F064",
    "status": "not_assessed",
    "reason": "[있음] 실제 전환 고객과 047·058·063 projection. 실전환은 고객 파일럿 보류에 종속(추정).",
    "evidence": [
      "ledger hard_contracts, PLAN_71:276"
    ]
  }
]
```
