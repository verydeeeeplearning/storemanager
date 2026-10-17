# 연동 백로그 (2026-10-10)

작성 상태: 완료 (1~7절). 대상 W: `C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저` (읽기 전용, 수정하지 않음)

## 1. 전제와 근거 문서

### 1.1 적용하는 사용자 결정

| 번호 | 결정 | 이 문서에서의 적용 |
|---|---|---|
| D2-5 | 기업마당, 법제처, data.go.kr 키는 유효할 것으로 보고 라이브 시험으로 확인합니다. | 5절에서 시험 파일과 실행 명령을 정리합니다. 키 값은 조회하지 않았습니다. |
| D2-6 | 지원할 연동, 국내 제휴·입점, 자사 구독 결제, Google·Meta 승인은 목록으로 만들고 완성도를 조금씩 높이며 구현합니다. | 2절 표와 3절 단계 구분이 그 목록입니다. |
| D2-7 | 배포는 로컬로 진행하고 GCP 보류는 유지합니다. | 6절에서 로컬 구성만 다룹니다. GCP 접촉이 필요한 항목은 보류로 표시합니다. |
| D2-8 | 카카오 기능(알림톡, 상담톡, 브랜드 메시지)은 따로 묶어 추후 구현 목록에 넣습니다. | 4절에서 따로 다룹니다. 2절 표에서는 단계를 '추후 묶음'으로만 적습니다. |
| D2-9 | 고객 파일럿 대상은 없습니다. | 모든 단계가 합성 자료와 로컬 검증을 기준으로 합니다. 고객 자료를 쓰는 항목은 없습니다. |
| 전략 | 애플리케이션 완성이 최우선이며 아직 고객 데이터를 쓰지 않습니다. | 국외 전송과 보안 우려를 진행 조건으로 삼지 않습니다. 이미 있는 보호 장치는 유지합니다. |

### 1.2 입력 문서

| 문서 | 사용한 내용 |
|---|---|
| `scratchpad/c11-external-conditions.md` | 연동 후보 37개의 단계 판정, 외부 조건, 기능 64개의 외부 조건 표. 이 문서의 기본 근거입니다. |
| W `docs/release/plan68/expanded-acceptance-matrix.json` | `connector_inventory` 12행(CONN-KR-01~12)의 범위, 보류, 비고. |
| W `docs/release/plan71/implementation-status.json` | `connector_candidates` 37개는 모두 `research_status=not_started`, `supported_in_product=false`이고 `feature_bindings`가 비어 있습니다. 기능 상태(`current_scope`, `status`, `stage`)는 이 파일 값입니다. |
| W `docs/release/plan71/feature-work-packages.md` 4절 | 후보 37개 목록과 후보별 기록 항목. 목록에 있다는 이유로 지원을 약속하지 않습니다. |
| W `docs/release/plan71/pending-user-decisions-20261010.md` | F030 기업마당 매핑 결함 2건, F057 반복 청구 Job 배포 결정. |
| W 소스와 시험 | 드라이버, API, 시험 파일, 스크립트, `deploy/local/`, `.env.example` 변수 이름. 파일 존재와 코드 내용만 읽었습니다. |

W는 `C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저`이며 읽기만 했습니다.

### 1.3 표기

- 기능 번호는 PLAN71의 `P71-F` 번호에서 `P71-`을 뺀 `F000` 형식으로 적습니다.
- 현재 단계는 네 칸으로 적습니다. 기호는 ○(근거 확인), △(부분), ×(근거 없음), ?(기록은 있으나 현재 후보에서 확인하지 못함)입니다.
  - 조사: 공급자 공식 문서를 확인했다는 기록이 레포에 있음. 확인일을 다시 남겨야 합니다.
  - 계약: 공급자별 포트, DTO, 매퍼가 `src/`에 있음.
  - 로컬: 대역 또는 로컬 PG로 계약을 검증하는 시험 파일이 있음. 통과 기록은 이번에 다시 확인하지 않았습니다.
  - 실제품: 실제 공급자 계정·키로 호출하거나 수신한 기록. 현재 후보 기준으로 확인된 항목은 0건입니다.
- 단계 구분은 3절에서 정의합니다. 1단계는 지금 로컬에서 실제 확인까지 가능한 항목, 2단계는 계정·키만 확보하면 되는 항목, 3단계는 계약·심사·승인이 필요한 항목입니다.
- PLAN71 기능 번호와 연결하지 못한 항목은 '연결 미확인'으로 적었습니다.

### 1.4 이번에 확인하지 못한 것과 근거 문서와 다른 점

1. 네트워크를 쓰지 않았고 `.env`를 열지 않았습니다. 키의 존재와 유효성, 공급자 공식 문서의 현재 내용은 확인하지 못했습니다.
2. 시험을 재실행하지 않았습니다. 시험 파일의 존재와 문서에 적힌 과거 결과만 인용했습니다.
3. `c11-external-conditions.md` 4절은 변수 `DATA_GO_KR_API_KEY`와 `NTS_SERVICE_KEY`를 `.env.example`에서 확인했다고 적었습니다. W에서 다시 찾으면 이 두 이름은 `.env.example`과 `src/`에 없고 `docs/`에만 있습니다(`docs/plans/PLAN_46_donor_activation.md:751`, `docs/qa/inventory.md:36`). `.env.example`에 있는 공공데이터 변수는 `BIZINFO_CRTFC_KEY`와 `LAW_OC` 둘뿐입니다. 따라서 data.go.kr 키로 실행할 라이브 시험은 현재 없습니다(5절).
4. 법제처 라이브 시험 `test_law_ingest_live.py`의 skip 조건은 환경 변수 3개이지만, 실제로 어댑터를 조립하려면 `OKF_INGEST_TENANT_ID`와 `DATABASE_URL`이 더 필요합니다(`scripts/workers/run_law_ingest.py` 머리말). 시험 안의 안내문은 PLAN_32 A10 전까지 열리지 않는다고 적지만, 2026-08-18에 `run_law_ingest.py`가 생기면서 어댑터가 스스로 run context를 만들도록 바뀌었습니다(`src/infrastructure/composition/runtime.py:4187` 이하). 안내문은 낡았을 가능성이 큽니다(추정, 재실행으로 확인 필요).
5. 사용자가 지정한 'Google Business Profile'과 'Meta(Facebook·Instagram)'는 후보 37개 안에 이미 있습니다(data-8, global-16, global-17). 별도 행을 만들지 않고 같은 ID로 한 번만 적습니다. 후보 37개에 없는 항목은 자사 구독 결제(토스페이먼츠) 하나이며, 이 문서에서 `PAY-01`이라는 번호를 붙였습니다.

## 2. 연동 백로그 표

후보 37개와 `PAY-01`, 모두 38행입니다. 행 순서는 ID 순이고 권고 순서는 마지막 열에 있습니다. 마지막 열의 표기 `2-1`은 2단계의 첫 번째라는 뜻입니다.

| ID | 공급자 | 영향 기능 | 현재 단계 | 실제 연결에 필요한 외부 조건 | 외부 조건 없이 지금 로컬에서 할 수 있는 다음 단계 (대체 경로 포함) | 단계-순서 |
|---|---|---|---|---|---|---|
| PAY-01 | 토스페이먼츠 (자사 구독 결제) | F056, F057 | 조사○(2026-09-04 기록, 재확인 필요) 계약○ 로컬○ 실제품? | 토스페이먼츠 개발자 계정, API 개별 연동 시크릿 키 `test_sk_`(`PAYMENT_GATEWAY_VENDOR=toss`, `PAYMENT_GATEWAY_API_KEY`), 클라이언트 키 `test_ck_`(`NEXT_PUBLIC_TOSS_CLIENT_KEY`). live 키 전환에 별도 계약이 필요한지는 레포에서 확인하지 못했습니다. 반복 청구 Job의 Cloud Run 배포는 GCP 보류에 묶여 있습니다. | 키를 비우면 서는 dev 모의 어댑터와 `BILLING_PROVIDER_MODE=test`로 응답 유실, 취소 경합, UNKNOWN 대사, 환불 정정 시험을 넓힙니다. `scripts/workers/run_recurring_billing.py`를 로컬에서 수동 실행하는 절차를 정합니다. 웹 결제 패널의 모의 결제 버튼(`NEXT_PUBLIC_MOCK_BILLING=1`, dev 한정)으로 가입 흐름을 확인합니다. 자사 결제는 대체 경로가 없습니다. | 2-1 (로컬 착수는 지금) |
| CONN-KR-01 | 네이버 스마트스토어 | F051, F035, F049, F024 | 조사△ 계약× 로컬× 실제품× | 커머스솔루션 입점 심사, 판매자 계정, 앱 키. 판매자 ID·비밀번호 수집은 연결 방식으로 금지입니다. | 정산 내보내기 파일의 형식, 매핑, 대사 계약을 만듭니다(F050, F024). 상품주문, 출고, 반품, 정산, 입금을 별도 상태로 기록합니다. 대체 경로는 정산 내보내기 파일입니다(PLAN_69:203). | 파일 1-4 / API 3-3 |
| CONN-KR-02 | 네이버 스마트플레이스 | F036 | 조사△ 계약× 로컬× 실제품× | 솔루션 제휴 계약. 예약, 리뷰, 업체 정보 권한이 모두 미확인입니다. | 공급자별 작업은 없습니다. 권한 범위를 모르는 상태에서 포트를 만들지 않습니다. 예약 원천은 수기 입력과 파일 가져오기로 F036의 상태 계약을 먼저 검증합니다. 스마트스토어나 지역검색 어댑터로 대체하지 않습니다. | 3-7 |
| CONN-KR-03 | 토스플레이스 (POS) | F051, F024, F049 | 조사△ 계약△ 로컬△ 실제품× | 파트너십 계약, 가맹점의 앱 설치, Access Key/Secret. `/v1/sales` 엔드포인트는 DRAFT 상태입니다(`pos_sales.py`). 토스페이먼츠(PAY-01)와 별개 제품입니다. | 연결 행 `pos_connections`를 만드는 제품 경로가 `src/`에 없습니다(`INSERT INTO pos_connections` 0건). 이 경로를 F049에서 만듭니다. 서명 웹훅 인입 시험을 재실행합니다(`test_pos_webhook_api_pg.py`). 수동 매출 CSV(`scripts/ops/import_manual_sales_csv.py`)로 대사 계약을 검증합니다. 엔드포인트 교체는 PLAN66 POS-03 소관입니다. | 파일 1-5 / API 3-3 |
| CONN-KR-04 | 카페24 | F051, F049 | 조사△ 계약× 로컬× 실제품× | 쇼핑몰별 OAuth 동의, scope, 토큰 갱신, 쿼터. 앱 등록과 심사가 필요한지는 레포에 근거가 없어 재확인이 필요합니다. 회원 자료는 PLAN66 D66-07 범위 결정 뒤에 다룹니다. | OAuth 토큰 보관·갱신·회수 포트 계약과 대역 시험을 F049 공통 계약으로 만듭니다. 주문 내보내기 파일이 있는지는 확인하지 못했습니다. | 3-4 |
| CONN-KR-05 | 쿠팡 | F051, F049 | 조사△ 계약× 로컬× 실제품× | 판매자 Open API 키와 IP 허용 등록. IP 허용이 배포 환경에 묶여 있어 보류 `gcp_deploy_hold_ip_allowlist`가 걸려 있습니다. | 포트와 DTO까지만 합니다. 실제 연결은 GCP 보류 해제 뒤에 가능하며 임의로 해제하지 않습니다. 대체 경로는 정산 내보내기 파일입니다(PLAN_69:203 문장). 쿠팡이츠는 별도 항목입니다. | 3-8 |
| CONN-KR-06 | 카카오 알림톡 | F014, F019, F038 | 조사△ 계약× 로컬× 실제품× | 4절 참조 | 4절 참조 | 추후 묶음 |
| CONN-KR-07 | 카카오 상담톡 | F035 | 조사△ 계약× 로컬× 실제품× | 4절 참조 | 4절 참조 | 추후 묶음 |
| CONN-KR-08 | 카카오 브랜드 메시지 | F038 | 조사△ 계약× 로컬× 실제품× | 4절 참조 | 4절 참조 | 추후 묶음 |
| CONN-KR-09 | 팝빌 | F027, F029 | 조사△ 계약× 로컬× 실제품× | 계약과 요금제, 상품별 API. 홈택스수집은 공급자의 스크래핑 방식이어서 연결 설명에 수집 방식을 표시해야 하고, 제품 검증 전에는 사용하지 않습니다. | 전자세금계산서 발행 요청·상태 조회 포트와 DTO, 대역 시험을 만듭니다. 세무 담당자 전달 파일(F027)은 연동 없이 만들 수 있습니다. 대체 경로는 수동 입력과 파일입니다. | 3-5 |
| CONN-KR-10 | 이카운트 | F032(선택), F034 | 조사△ 계약× 로컬× 실제품× | 고객 계정, 인증키. 메뉴별 입력·조회 지원은 고객 계정의 상세 매뉴얼로 확인해야 하며 양방향 지원을 가정하지 않습니다. | 발주 내보내기 파일 형식(F034)과 재고 가져오기 매핑(F050)을 만듭니다. 대체 경로는 내보내기·가져오기 파일입니다. | 2-6 |
| CONN-KR-11 | 기업마당 | F030, F031 | 조사○ 계약○ 로컬○ 실제품△(2026-08-16 실키 실행 기록, 현재 후보 재실행 미확인) | 공공데이터 인증키 `BIZINFO_CRTFC_KEY`(사용자 보유, 유효로 봄). 일 한도 10만(`bizinfo.py`). | 5절의 라이브 시험 3개를 실행합니다. 이어서 F030 매핑 결함 2건을 고칩니다. 하나는 기업마당 지원분야가 업종 제한(`biz_type`)으로 저장되어 해당 분야가 아닌 매장이 `fail`이 되는 결함, 다른 하나는 요건 정보가 없는 공고가 모두 '확인 필요'가 되어 서류 준비가 막히는 결함입니다. | 1-2 |
| CONN-KR-12 | 배달앱·다른 POS·예약툴·구인 서비스 | F036, F050 | 조사× 계약× 로컬× 실제품× | 대상 제품이 정해지지 않았고 제품별 API 존재와 권한이 미확인입니다. 확인하지 못했다는 사실을 API가 없다는 결론으로 적지 않습니다. | 허용된 내보내기 파일과 사업주 제공 파일을 가져오는 계약을 만듭니다(F050). 흐름은 원본, 추출, preview, 승인 배치, 부분 실패와 취소, 행·금액 대사입니다. 이 계약이 다른 대체 경로를 모두 받칩니다. | 1-1 |
| data-1 | K-Startup | F030 | 조사△ 계약△(소스 등록과 value object만, 드라이버 없음) 로컬× 실제품× | 인증키 또는 프록시. data.go.kr 계열인지는 확인하지 못했습니다. | 기업마당 드라이버와 같은 방식으로 드라이버 계약과 고정 응답 대역 시험을 만듭니다. | 2-2 |
| data-2 | 소상공인시장진흥공단 상권 정보 | F042, F043 | 조사△ 계약× 로컬× 실제품× (매퍼가 PLAN_70 Phase 2에서 삭제됨) | data.go.kr 15012005 활용신청, 개발계정 월 1만건. | 삭제된 매퍼를 git 이력에서 복원할지 새로 만들지 정하고, 포트와 DTO, 고정 응답 대역 시험을 만듭니다. | 2-3 |
| data-3 | 기상청 날씨 | F033 | 조사△ 계약× 로컬× 실제품× (매퍼 삭제됨) | data.go.kr 15084084 활용신청. | data-2와 같습니다. 날씨는 수요 예측의 선택 입력입니다. | 2-5 |
| data-4 | 법제처 법령 근거 | 연결 미확인 (F053과 지식 플레인 DB·임베딩 조건만 공유) | 조사△ 계약○ 로컬○ 실제품? (2026-08-16 기록: 키를 채워도 어댑터 조립 전에는 열리지 않음, 이후 실행 미확인) | `LAW_OC`, `OPENAI_API_KEY`(임베딩), `KP_DATABASE_URL`, 조립에는 `OKF_INGEST_TENANT_ID`와 `DATABASE_URL`도 필요. | 5절의 라이브 시험 2개와 적재 스크립트를 실행합니다. 법령은 계산에 쓰지 않고 근거 인용에만 씁니다. | 1-3 |
| data-5 | 국세청 사업자등록 진위·상태 | 연결 미확인 (소비자 없음) | 조사△ 계약△(value object만) 로컬× 실제품× | data.go.kr 15081808. 온보딩 사업자 인증이 결정 D10으로 제거되어 소비자가 없습니다. | 없습니다. 되살릴지 사용자가 정해야 합니다. | 2-7 (보류) |
| data-6 | 국토교통부 실거래가 | F042 | 조사△ 계약× 로컬× 실제품× | 인증키 활용신청. | data-2와 같습니다. | 2-4 |
| data-7 | CODEF | F024, F051 | 조사△ 계약△ 로컬△ 실제품× | 유료 구독 계약(조사 기록상 데모 3개월·일 100건), 접근 토큰 `CODEF_ACCESS_TOKEN`. 데모 이용 절차는 재확인이 필요합니다. | 카드 승인 집계의 가져오기 형식을 정의합니다. 매퍼 `map_codef_card_sales`와 시험은 있습니다. 카드 승인 총액을 정산 금액으로 쓰지 않는 대사 규칙을 시험으로 만듭니다(PLAN_69 RED 제안). | 3-6 |
| data-8 | Google Business Profile 리뷰 | F037 | 조사△ 계약△ 로컬△ 실제품× | Google Cloud 프로젝트의 OAuth 동의 화면, 사업 프로필 API 접근 승인(관리자 승인), 점주의 Google 계정 위임. 쿼터와 다점포 location 관리는 조사에서 미해결로 남아 있습니다. | 연결 행 `review_connections`를 만드는 제품 경로가 `src/`에 없습니다(`INSERT INTO review_connections` 0건). 이 경로(F049), 승인된 답글만 내보내는 답글 게시 포트와 DTO, OAuth 토큰 보관·회수 포트 계약, 대역 시험을 만듭니다. 서명 웹훅 인입과 실 PG 시험 10건은 이미 있습니다. 현재 대체 경로는 리뷰 수동 입력(`POST /v1/growth/reviews`), 답글 초안(`draft-reply`), 점주의 직접 게시입니다. | 3-1 |
| global-1 | Asana | 연결 미확인 | 조사× 계약× 로컬× 실제품× | 공급자 고객 계정, OAuth 앱 등록·심사 여부, 읽기·쓰기 scope, 비용, 데이터 이동 지역. 모두 확인하지 못했습니다. | 공급자별 작업은 없습니다. 공통 계약(F049 연결 설정, `MCP_MANIFEST_JSON` 허용목록 시험)만 지금 합니다. 대상 선정 뒤 개별 착수합니다. | 3-9 (선정 보류) |
| global-2 | Box | 연결 미확인 | global-1과 같음 | global-1과 같음 | global-1과 같음 | 3-9 (선정 보류) |
| global-3 | Canva | 연결 미확인 | global-1과 같음 | global-1과 같음 | global-1과 같음 | 3-9 (선정 보류) |
| global-4 | Dropbox | 연결 미확인 | global-1과 같음 | global-1과 같음 | global-1과 같음 | 3-9 (선정 보류) |
| global-5 | Figma | 연결 미확인 | global-1과 같음 | global-1과 같음 | global-1과 같음 | 3-9 (선정 보류) |
| global-6 | Granola | 연결 미확인 | global-1과 같음 | global-1과 같음 | global-1과 같음 | 3-9 (선정 보류) |
| global-7 | HighLevel | 연결 미확인 | global-1과 같음 | global-1과 같음 | global-1과 같음 | 3-9 (선정 보류) |
| global-8 | Intuit QuickBooks | 연결 미확인 | global-1과 같음 | global-1과 같음 | global-1과 같음 | 3-9 (선정 보류) |
| global-9 | Klaviyo | 연결 미확인 | global-1과 같음 | global-1과 같음 | global-1과 같음 | 3-9 (선정 보류) |
| global-10 | Lovable | 연결 미확인 | global-1과 같음 | global-1과 같음 | global-1과 같음 | 3-9 (선정 보류) |
| global-11 | Notion | 연결 미확인 | global-1과 같음 | global-1과 같음 | global-1과 같음 | 3-9 (선정 보류) |
| global-12 | Shopify | 연결 미확인 | global-1과 같음 | global-1과 같음 | global-1과 같음 | 3-9 (선정 보류) |
| global-13 | Slack | 연결 미확인 | global-1과 같음 | global-1과 같음 | global-1과 같음 | 3-9 (선정 보류) |
| global-14 | Stripe | 연결 미확인 | global-1과 같음 | global-1과 같음. 주의: 이 레포의 결제 코드는 Stripe가 아니라 토스페이먼츠(PAY-01)입니다. Stripe 코드는 0건입니다. | global-1과 같음 | 3-9 (선정 보류) |
| global-15 | Zoom | 연결 미확인 | global-1과 같음 | global-1과 같음 | global-1과 같음 | 3-9 (선정 보류) |
| global-16 | Facebook 사업 계정 | F039 | 조사× 계약× 로컬× 실제품× | Meta 앱 등록·심사, 사업 계정 권한. | Instagram(global-17)과 공통인 게시 포트(본문 버전, 예약, 취소, 결과 영수증)와 대역 시험을 만듭니다. 대체 경로는 초안 작성과 점주의 직접 게시입니다. | 3-2 |
| global-17 | Instagram 사업 계정 | F039 | 조사△ 계약△(내부 예약만) 로컬△ 실제품× | Meta 앱 심사(`instagram_content_publish`), 사업 계정 연결. API 게시는 Reels 90초 초과를 지원하지 않습니다(2026-06-19 조사 기록). | 내부 예약(`schedule_instagram`)과 실제 게시 상태를 구분하는 계약, 게시 포트와 DTO, 대역 시험을 만듭니다. 현재 대체 경로는 `POST /v1/growth/social-posts/drafts`로 초안을 만들고 내부 예약한 뒤 점주가 직접 게시하는 방식입니다. 실제 게시 함수 `publish_instagram`은 PLAN_70 Phase 2에서 삭제되었습니다. | 3-2 |

표 주석:

- 현재 단계의 근거는 `c11-external-conditions.md` 2절입니다. PAY-01은 이 문서에서 직접 확인한 파일(`toss_billing.py`, `payment_gateway.py`, `recurring_billing.py`, `test_toss_billing_transport.py`, `test_payment_gateway.py`, `test_billing_methods_pg.py`, `test_recurring_billing_pg.py`)로 판정했습니다. 통과 여부는 재실행하지 않았습니다.
- 영향 기능 번호의 근거는 `c11-external-conditions.md` 3.2절의 기능별 표입니다. 그 표가 근거 문서와 줄 번호를 인용한 경우만 번호를 적었습니다. 대장의 `feature_bindings`는 37개 모두 빈 목록입니다.
- global-1~15의 영향 기능은 대장, 기획서, 근거 문서 어디에서도 찾지 못해 '연결 미확인'으로 적었습니다. F010(이메일·일정·뉴스 업무 정리)과 F040(광고)은 대상 공급자가 정해지지 않았으며 후보 37개에 해당 서비스가 없습니다.

## 3. 권고 순서와 근거

### 3.1 정하는 기준

세 가지를 이 순서로 따졌습니다.

1. 고객 가치가 큰 기능을 여는가. 다른 기능이 입력으로 상속하는 원천을 우선합니다. 예를 들어 F024(정산 대사)는 F050과 F051을 선행으로 요구하고, F026(월간 재무)은 F050·F051의 원천을, F033(수요 예측)은 F051의 판매 시계열을 이어받습니다(`c11` 3.2절).
2. 외부 조건 없이 로컬에서 얼마나 진척할 수 있는가. 파일 가져오기, 포트와 DTO 계약, 대역 시험, 보유 키로 하는 라이브 시험이 여기에 해당합니다.
3. 대체 경로(내보내기 파일 가져오기, 수기 입력, 초안과 사람 게시)가 있는가. 대체 경로가 있으면 외부 심사를 기다리는 동안에도 기능 검증을 닫을 수 있어 순서를 앞에 둡니다.

### 3.2 단계 정의

| 단계 | 정의 | 해당 항목 |
|---|---|---|
| 1단계 | 지금 로컬에서 실제 확인까지 할 수 있습니다. 보유한 키(D2-5)나 파일 가져오기를 씁니다. | CONN-KR-12, CONN-KR-11, data-4, CONN-KR-01(파일), CONN-KR-03(파일) |
| 2단계 | 계정이나 키만 확보하면 됩니다. 계약이나 심사가 필요하다는 근거는 레포에 없습니다. 근거가 레포 밖 공식 문서에 있는 부분은 재확인이 필요합니다. | PAY-01, data-1, data-2, data-3, data-6, data-5, CONN-KR-10 |
| 3단계 | 계약, 입점·앱 심사, 승인이 필요합니다. 또는 GCP 보류에 묶여 있습니다. | data-8, global-16, global-17, CONN-KR-01(API), CONN-KR-03(API), CONN-KR-04, CONN-KR-09, data-7, CONN-KR-02, CONN-KR-05, global-1~15 |
| 추후 묶음 | 사용자 결정 D2-8로 따로 둡니다. | CONN-KR-06, CONN-KR-07, CONN-KR-08 (4절) |

### 3.3 단계별 권고 순서와 이유

1단계

| 순서 | ID | 이유 |
|---|---|---|
| 1-1 | CONN-KR-12 (파일 가져오기 계약, F050) | 스마트스토어, 토스플레이스, 쿠팡, 배달앱의 대체 경로가 모두 이 계약 위에 서므로 고객 가치가 가장 큽니다. 외부 조건이 없고 대체 경로 그 자체입니다. |
| 1-2 | CONN-KR-11 기업마당 (F030) | 키가 있고 구현과 시험이 모두 있어 라이브 확인만 남았습니다. F030 결함 2건을 같이 닫을 수 있습니다. |
| 1-3 | data-4 법제처 | 키가 있고 로컬 PG(kp-db)로 닫을 수 있습니다. 임베딩 비용이 들어 OpenAI 키(D2-3)가 필요합니다. |
| 1-4 | CONN-KR-01 스마트스토어 정산 파일 (F024, F051) | 입점 심사 없이 정산 대사 계약을 검증할 수 있습니다. |
| 1-5 | CONN-KR-03 토스플레이스 수동 매출과 웹훅 시험 (F051, F024) | 매퍼와 서명 웹훅이 이미 있습니다. 연결 행을 만드는 경로가 없는 점만 로컬에서 메웁니다. |

2단계

| 순서 | ID | 이유 |
|---|---|---|
| 2-1 | PAY-01 토스페이먼츠 | 자사 구독 결제가 앱 완성의 한 축이며 test 키는 계정만 있으면 됩니다(live 전환 조건은 재확인 필요). 로컬 모의 어댑터가 있어 키 없이도 시험을 넓힐 수 있습니다. |
| 2-2 | data-1 K-Startup | 공고 수집(F030)의 두 번째 원천입니다. 기업마당 패턴을 그대로 쓸 수 있습니다. |
| 2-3 | data-2 소진공 상권 | 상권 분석(F042)의 입력입니다. 활용신청 승인에 시간이 걸릴 수 있어(추정, 공식 문서 재확인 필요) 신청을 먼저 합니다. |
| 2-4 | data-6 국토부 실거래가 | F042의 다른 입력입니다. |
| 2-5 | data-3 기상청 | F033의 선택 입력이어서 가치가 가장 낮습니다. |
| 2-6 | CONN-KR-10 이카운트 | 선택 연동(F032, F034)이며 파일 형식 정의가 먼저입니다. 양방향 지원을 가정하지 않습니다. |
| 2-7 | data-5 국세청 | 소비자가 없어 보류합니다. |

3단계

| 순서 | ID | 이유 |
|---|---|---|
| 3-1 | data-8 Google Business Profile (F037) | 리뷰 답글은 소상공인에게 가치가 큰 기능이고, 인입 쪽 코드와 시험이 이미 있습니다. 로컬 포트 계약을 먼저 끝내 두면 승인이 나는 즉시 연결할 수 있습니다. |
| 3-2 | global-17 Instagram, global-16 Facebook (F039) | 같은 Meta 앱 심사를 공유합니다. 게시 포트를 한 번에 만듭니다. |
| 3-3 | CONN-KR-01·03 API 실호출 | 1단계의 파일 경로가 닫힌 뒤 입점 신청, 파트너 계약을 진행합니다. |
| 3-4 | CONN-KR-04 카페24 | 쇼핑몰별 동의가 필요해 고객 쇼핑몰이 정해진 뒤에 의미가 있습니다. |
| 3-5 | CONN-KR-09 팝빌 | 세무 전달(F027)은 파일로 먼저 닫을 수 있어 연동 우선순위가 낮습니다. |
| 3-6 | data-7 CODEF | 유료 구독입니다. 카드사 정산 파일로 대체할 수 있는지는 레포에 근거가 없어 확인이 필요합니다(추정). |
| 3-7 | CONN-KR-02 스마트플레이스 | 권한 범위가 미확인이어서 제휴 문의 결과를 먼저 받아야 합니다. |
| 3-8 | CONN-KR-05 쿠팡 | GCP 보류 해제 전에는 실연결이 불가능합니다. |
| 3-9 | global-1~15 | 지원할 공급자를 선정하기 전에는 개별 작업을 하지 않습니다. |

### 3.4 단계와 관계없이 지금 로컬에서 시작할 작업 순서

3단계 항목도 외부 조건 없이 할 수 있는 선행 작업이 있습니다. 아래 순서로 착수하면 승인이 나는 시점에 바로 연결할 수 있습니다.

| 순서 | 작업 | 근거 |
|---|---|---|
| L1 | 파일 가져오기 계약(F050)과 판매 원천 의미·대사 계약(F051) | 1-1, 1-4, 1-5, 3-3, 3-8, 3-6의 공통 선행입니다. |
| L2 | 연결 설정과 연결 행 생성 경로(F049) | `pos_connections`와 `review_connections`를 만드는 제품 경로가 `src/`에 0건입니다. 토스플레이스, Google 리뷰, 이후 모든 공급자가 이 경로를 필요로 합니다. |
| L3 | 자사 구독 결제의 로컬 시험 확장(F056, F057) | 모의 어댑터와 시험 파일이 이미 있어 외부 조건 없이 진척이 큽니다. |
| L4 | 기업마당·법제처 라이브 확인 | 보유 키로 바로 실행합니다(5절). |
| L5 | Google 리뷰 답글 게시 포트(F037)와 Meta 게시 포트(F039) 계약, 대역 시험 | 승인 대기 중에 계약을 먼저 닫습니다. 승인된 본문만 나가는 규칙을 시험으로 고정합니다. |
| L6 | data.go.kr 계열 포트·DTO(K-Startup, 소진공, 국토부, 기상청) | 활용신청 승인을 기다리는 동안 고정 응답 대역으로 계약을 닫습니다. 키 환경 변수 이름을 `.env.example`에 추가해야 합니다. |
| L7 | 팝빌 포트·DTO, 이카운트 파일 형식 | 가치가 가장 낮고 외부 선행 조건이 많습니다. |

## 4. 카카오 추후 구현 묶음

### 4.1 현재 상태

- 사용자 결정 D2-8로 카카오 기능 3개(알림톡, 상담톡, 브랜드 메시지)를 따로 묶어 추후 구현 목록에 둡니다. 이 결정은 구현 착수나 보류 해제가 아닙니다. 기존 보류 `kakao_external_hold`(`expanded-acceptance-matrix.json`의 CONN-KR-06~08)는 그대로 유지합니다.
- 코드의 닫힌 상태는 세 가지입니다. 첫째, 채널 정책의 `KAKAO_PILOT_TOPICS`가 빈 집합이어서 어떤 알림 주제도 카카오로 나가지 않습니다(`src/domain/services/notification_channel_policy.py`, 결정 U6 2026-08-27). 둘째, 알림톡 드라이버는 호출처가 없어 PLAN_70 Phase 2(2026-10-07)에서 삭제되었고 필요하면 git 이력에서 복원합니다(`src/infrastructure/drivers/notify.py` 머리말). 셋째, 성장 API는 Google, Meta, 카카오 어댑터와 발송 연산을 노출하지 않습니다(`src/infrastructure/api/growth.py` 머리말).
- 카카오 로그인(`NEXT_PUBLIC_OAUTH_PROVIDERS=kakao`)은 이 묶음에 넣지 않았습니다. 로그인은 F047의 인증 조건이며 D2-8의 대상이 아닙니다. 사용자가 포함하려는 경우 알려 주어야 합니다.

### 4.2 항목별 조건

| 항목 | 영향 기능 | 필요한 외부 조건 | 그동안의 대체 채널 (현재 코드에 있는 것만) | 해제 조건 |
|---|---|---|---|---|
| 알림톡 (CONN-KR-06) | F014 전달 확인, F019 직원 연락, F038 정보성 캠페인 | 카카오톡 채널과 발신 프로필, 승인된 템플릿(사전 심사), 공식 딜러(파트너)사 계약. 2026년 단가는 파트너에게 문의해야 한다고 조사 기록에 있습니다. | 인앱 알림이 `notification_deliveries` 행으로 쌓입니다(`build_state_notification_deliver`). 알림 수신 설정 화면이 주제 5개(`schedule_published`, `shift_reminder`, `attendance_decision`, `incident_opened`, `task_assigned`)를 다룹니다(`notification_preferences.py`). 매니저의 직원 연락은 앱 안 전달만 있고 외부 발신은 없습니다(`test_manager_contact_app_delivery_pg.py`). 문자와 이메일 드라이버는 없고, 정책이 미승인 채널을 모두 거절합니다. | 1) 사용자가 보류와 U6 범위 결정을 해제합니다. 2) 채널 개설, 딜러 계약, 템플릿 심사 통과가 끝납니다. 심사받지 않은 템플릿을 발송하면 채널 정지 사유가 됩니다. 3) `KAKAO_PILOT_TOPICS`에 주제를 추가하고 `test/unit/domain/test_notification_channel_policy.py`를 같은 변경에서 고칩니다. 4) 삭제한 드라이버를 복원하고 실제 전송을 구현합니다. 5) 승인된 외부 발신을 실제로 배달하는 수신 서비스가 필요합니다(현재 레포에 없음, ENV-OUTBOX-DELIVERY). 6) 공급자의 발송 수락을 고객 도달이나 회신으로 기록하지 않고 별도 상태로 둡니다. 7) F019의 심야 보류와 실회신 확인 조건을 적용합니다. |
| 상담톡 (CONN-KR-07) | F035 문의 분류·응답 준비 | 상담 솔루션 계약, 대화 수신·응답 범위 확인. | 점주가 문의를 직접 입력하는 고객 사례 등록(`POST /v1/customer-cases`)과, 사람이 직접 응답했음을 기록하는 `attest_manual_case_response`가 있습니다. 분류와 응답 초안 준비는 이 사례 위에서 동작합니다(`customer_cases.py`). 외부 수신 채널은 없습니다. | 1) 사용자가 보류를 해제합니다. 2) 상담 솔루션 계약과 대화 수신·응답 범위를 확인하기 전에는 지원 목록에 올리지 않습니다. 3) 수신 대화를 고객 사례로 넣는 원천 계약(서명, 식별자, 중복 처리)을 새로 만듭니다. 현재 없습니다. 4) 개인 카톡 이력 수집으로 범위를 넓히지 않습니다. |
| 브랜드 메시지 (CONN-KR-08) | F038 단골·재방문 캠페인 | 광고 메시지용 대상과 채널 심사, 딜러 요건, 고객별 광고 수신 동의. 알림톡 승인을 광고 발송에 재사용하지 않습니다. | 캠페인 초안과 동의로 걸러낸 대상 미리보기가 있습니다(`growth.py`의 캠페인 경로). 외부로 보내는 경로는 없으므로 점주가 화면에서 확인한 뒤 직접 보내야 합니다. 대장은 F038에 대체 채널이 없다고 기록했습니다. | 1) 사용자가 보류를 해제합니다. 2) 채널 심사와 딜러 요건을 충족합니다. 3) 고객별 광고 수신 동의와 수신 거부를 기록하고 빈도 규칙을 정합니다. 4) 실행 직전에 수신 상태와 채널 심사 결과를 다시 확인합니다. 5) 알림톡과 같은 외부 배달 수신 서비스와 도달·회신 상태 분리가 필요합니다. |

### 4.3 해제 뒤 착수 순서 (제안)

해제가 결정되면 알림톡, 브랜드 메시지, 상담톡 순서를 권합니다. 이유는 다음과 같습니다. 알림톡은 영향 기능이 3개이고 인앱 알림 정책과 채널 정책 코드가 이미 있어 가장 작은 변경으로 열립니다. 브랜드 메시지는 알림톡의 채널·딜러 준비를 이어서 쓰지만 동의 계약이 더 무겁습니다. 상담톡은 수신 원천 계약을 새로 만들어야 해서 가장 큽니다.

## 5. 공공데이터 라이브 시험

### 5.1 읽기 전에

- 아래 시험은 모두 키가 없으면 skip 됩니다. skip은 통과처럼 보이므로 통과 기준에 '`skipped` 0건'을 넣었습니다. 결과 요약에서 `skipped`가 1건 이상이면 라이브 확인이 되지 않은 것입니다.
- 키 값은 이 문서에 쓰지 않았고 조회하지도 않았습니다. 환경 변수 이름만 적습니다. 명령은 `.env`를 읽으므로 사용자가 직접 실행합니다. 이 문서를 만드는 동안 어떤 시험도 실행하지 않았습니다.
- 기존 안내(`TESTING.md:51`)의 실행 형태는 `uv run --env-file .env pytest <시험 파일>`입니다. 아래 명령은 이 형태를 따릅니다.
- `STOREOS_REQUIRE_PG=1`을 앞에 붙이면 로컬 DB가 없을 때 시험이 skip 되지 않고 실패합니다(`test/conftest.py`). 거짓 통과를 막으려고 붙입니다.
- 로컬 DB 시험 DSN 기본값은 `postgresql://postgres:postgres@127.0.0.1:5433/storeos`(관리자)와 `postgresql://app:app@127.0.0.1:5433/storeos`(앱)이며 `STOREOS_TEST_ADMIN_DSN`, `STOREOS_TEST_APP_DSN`으로 바꿉니다. 이 DB는 pytest 공유 DB이므로 다른 세션과 동시에 쓰지 않습니다(`test/conftest.py` 주석).

### 5.2 사전 준비 (로컬)

```bash
# 상태 DB(5433)와 지식 플레인 DB(5432)를 기동합니다.
docker compose -f deploy/local/compose.yaml up -d storeos-db kp-db
# 지식 플레인 스키마는 별도로 적용합니다(법제처 시험에만 필요). 로컬 포트는 compose 기준 5432입니다.
# KP_MIGRATION_DSN 에는 kp 관리자 DSN 을 넣습니다(값은 이 문서에 적지 않습니다).
uv run python scripts/db/migrate_kp.py
```

`scripts/db/migrate_kp.py` 머리말의 로컬 예시는 포트 5434이지만 `deploy/local/compose.yaml`의 kp-db는 5432를 씁니다. 5432를 기준으로 합니다.

### 5.3 키별 시험 표

| 환경 변수 이름 | 연동 | 시험 | 추가 필요 | 통과 기준 |
|---|---|---|---|---|
| `BIZINFO_CRTFC_KEY` | 기업마당 (CONN-KR-11) | `test/integration/test_bizinfo_live.py::test_bizinfo_live_fetch_page` | 없음(DB를 쓰지 않음) | `total > 0`, 첫 공고의 `external_id`가 `PBLN`으로 시작, 분야 값 존재 |
| `BIZINFO_CRTFC_KEY` | 기업마당 적재 | `test/integration/test_bizinfo_ingest_live.py::test_ingest_bizinfo_grants_live_to_real_pg` | 로컬 상태 DB(5433) | `inserted >= 1`, 앱 역할이 전역 카탈로그를 읽고 모든 행의 `source`가 `bizinfo` |
| `BIZINFO_CRTFC_KEY` | 소스 감시 조립 | `test/integration/test_source_watch_live.py::test_source_watch_assembly_makes_the_source_fresh` | 로컬 상태 DB(5433), 빈 상태에서 시작 | 수집 전에는 소스가 정지로 보고되고, 한 주기 뒤에는 정지 목록이 비며, 상류 `apply_end` 형식 가정(YYYYMMDD)이 유지됨 |
| `LAW_OC` | 법제처 (data-4) | `test/integration/test_law_ingest_live.py::test_law_ingest_live_geunrobeop` | `OPENAI_API_KEY`, `KP_DATABASE_URL`(서비스 역할 writer). 어댑터 조립에는 `OKF_INGEST_TENANT_ID`, `DATABASE_URL`도 필요(1.4절 4번) | 근로기준법 앞 8조문 적재, 건수 0 초과 |
| `LAW_OC` | 법제처 핵심 노무 법령 | `test/integration/test_corpus_ingest_live.py::test_corpus_ingest_live_core_labor` | 위와 같음. 3개 법령의 전체 조문을 임베딩하므로 비용이 더 큼 | 법령별 건수 0 초과, `최저임금` 검색 회수 |
| `DATA_GO_KR_API_KEY` | data.go.kr 계열 (data-1, 2, 3, 6) | 없음 | 이 키를 읽는 코드와 시험이 W에 없음(5.5절) | 해당 없음 |
| `NTS_SERVICE_KEY` | 국세청 (data-5) | 없음 | 드라이버가 PLAN_70 Phase 2에서 삭제됨, 소비자 없음 | 해당 없음 |

### 5.4 실행 명령

키 없이 먼저 돌리는 기준선입니다. 매퍼와 조립이 고정 응답으로 통과하는지 확인합니다.

```bash
uv run pytest test/unit/drivers/test_bizinfo_mapper.py test/unit/drivers/test_law_mapper.py test/integration/test_bizinfo_fetch.py test/integration/test_grant_ingest.py test/integration/test_law_driver.py test/integration/test_law_okf_ingest.py -rs
```

기업마당 라이브(키와 로컬 상태 DB가 있을 때):

```bash
STOREOS_REQUIRE_PG=1 uv run --env-file .env pytest test/integration/test_bizinfo_live.py test/integration/test_bizinfo_ingest_live.py test/integration/test_source_watch_live.py -rs
```

PowerShell에서는 다음과 같이 씁니다.

```powershell
$env:STOREOS_REQUIRE_PG = "1"; uv run --env-file .env pytest test/integration/test_bizinfo_live.py test/integration/test_bizinfo_ingest_live.py test/integration/test_source_watch_live.py -rs
```

법제처 라이브(키 3개와 조립용 변수 2개, 로컬 kp-db가 있을 때):

```bash
STOREOS_REQUIRE_PG=1 uv run --env-file .env pytest test/integration/test_law_ingest_live.py test/integration/test_corpus_ingest_live.py -rs
```

법령 적재 스크립트로 작게 확인하려면 다음 환경 변수를 씁니다. 종료 코드는 0(성공), 1(실패 또는 전 법령 0조문), 2(어댑터 미조립)입니다.

```bash
LAW_INGEST_TIERS=1 LAW_INGEST_MAX_ARTICLES=8 uv run --env-file .env python scripts/workers/run_law_ingest.py
```

통과 기준은 위 표의 기준과 함께 `passed`만 있고 `skipped`와 `failed`가 0건인 것입니다. `test_law_ingest_live.py`가 'OKF 어댑터가 조립되지 않았습니다' 단언으로 실패하면 `OKF_INGEST_TENANT_ID`나 `DATABASE_URL`이 빠졌을 가능성이 큽니다.

### 5.5 data.go.kr 키의 현황과 제안

- 현재 W에는 `DATA_GO_KR_API_KEY`를 읽는 코드와 이 키로 실행하는 라이브 시험이 없습니다. 이름은 `docs/plans/PLAN_46_donor_activation.md:751`, `docs/qa/inventory.md:36`, `docs/plans/PLAN_49_mypaiso_frontend.md:171`에만 있습니다. 소진공 상권(data-2), 기상청(data-3), 국세청(data-5), 국토부(data-6)의 매퍼와 드라이버는 PLAN_70 Phase 2에서 지웠습니다(`PLAN_46:823~824`가 NTS 시험도 처음부터 없었다고 기록).
- 따라서 D2-5의 '라이브 시험으로 확인'은 data.go.kr 키에 대해서는 먼저 시험 대상 코드를 만들어야 가능합니다. 제안은 다음과 같습니다. 첫째, `.env.example`에 `DATA_GO_KR_API_KEY=`를 추가합니다(`test/harness/test_env_key_parity.py`가 코드와 문서의 키 이름 일치를 지킵니다). 둘째, 가장 값이 큰 API 하나(소진공 상권 또는 국토부 실거래가)의 드라이버를 기업마당 드라이버(`bizinfo.py`, `parts.py`의 `build_bizinfo_driver`)와 같은 방식으로 만듭니다. 셋째, `test_bizinfo_live.py`와 같은 형태로 `test/integration/test_datagokr_live.py`(제안 이름, 아직 없음)를 만들고 키가 없으면 skip 하게 합니다.
- data.go.kr는 API마다 활용신청 승인이 따로 필요한 것으로 알려져 있습니다(레포 밖 공식 문서 확인이 필요하며 근거를 확인하지 못함). 키 하나가 유효해도 신청하지 않은 API는 실패할 수 있으므로, 시험이 실패했을 때 키 문제와 활용신청 문제를 구분하는 메시지를 단언에 넣습니다.

### 5.6 결과 기록 규칙

실행한 뒤 대장 `connector_candidates`의 `evidence`와 `product_verification`에는 실행 날짜, 후보 커밋, 실행 명령, `passed`/`skipped`/`failed` 개수만 적습니다. 키 값, 응답 본문, 개인정보는 적지 않습니다. 법제처 시험은 임베딩 비용이 들므로 호출 한도와 실행 횟수도 함께 남깁니다.

## 6. 로컬 배포 구성

D2-7에 따라 배포는 로컬로 진행하고 GCP 접촉(프로젝트 생성, 결제 연결, API 활성화, terraform apply, Secret Manager 항목 생성, Cloud SQL·GCE 기동)은 하지 않습니다. 이 절은 기존 문서와 스크립트에서 찾은 것만 적었고, 실제로 기동해 보지 않았습니다. 이 PC에는 Docker 29.7.2가 설치되어 있습니다(`docker --version`으로만 확인).

### 6.1 이미 있는 구성

| 구성 | 위치 | 기동과 포트 | 비고 |
|---|---|---|---|
| 상태 DB | `deploy/local/compose.yaml`의 `storeos-db` | PostgreSQL 16, 포트 5433, DB 이름 `storeos` | `storeos`는 pytest 공유 DB입니다. 다른 세션이 `DROP SCHEMA public CASCADE`를 실행할 수 있습니다. |
| 마이그레이션 | compose의 `storeos-migrate` | `scripts/db/migrate_storeos.py`가 한 번 실행되고 종료 | 소스의 마이그레이션 파일은 W 기준 209개입니다. 적용 이력과 SHA-256을 `storeos_meta` 스키마에 둡니다. `APP_ENV=prod`에서는 실행되지 않습니다. |
| API | compose의 `api`, `deploy/api/Dockerfile` | 포트 8080, `/healthz`, `/readyz`. `pnpm api:local`로 기동 | `.env.local`이 있으면 읽고 없으면 기본값으로 뜹니다(`required: false`). 이미지는 Python 3.12.13, 이 PC 해석기는 3.13.12입니다. |
| 지식 플레인 DB | compose의 `kp-db`, `deploy/local/kp-db/` | PostgreSQL 16 + pgvector + Apache AGE, 포트 5432 | 확장만 설치합니다. 스키마는 `scripts/db/migrate_kp.py`나 pytest 픽스처가 적용합니다. |
| 인증 우회 개발 API | `scripts/dev/run_local_dev_api.py` | 포트 8080 | `storeos_dev` 등 허용된 DB에서만 기동합니다. 인증을 우회하며 배포 이미지에 실리지 않고 `APP_ENV=prod`에서는 조립 시점에 거부합니다. |
| 개발 worker | `scripts/dev/run_local_dev_worker.py` | 루프백 8081, `/tick` | 배포와 같은 `worker_main.app`을 띄웁니다. 고정 토큰으로 인증하고 허용된 DB 이름에서만 기동합니다. |
| 시드 | `scripts/seed/seed_local_dev.py`, `seed_manager_demo.py`, `seed_franchise_demo.py` | 대상 DB는 `storeos_dev`, `storeos_live`, `storeos_qa`(`scripts/README.md`). 허용 DB 집합 `LOCAL_DEV_DATABASES`에는 `storeos_dev_plan68_e2e`도 있습니다. | `tenant_memberships`가 없으면 브리핑이 403입니다. |
| 웹 | `web/`, `pnpm dev` | 포트 3000, `web/.env.local`에 `STOREOS_API_URL=http://127.0.0.1:8080`과 `E2E_MOCK=1` | `storeos_e2e_branch` 쿠키를 심으면 고정 fixture로 단락하므로 심지 않습니다. 이미지 정의는 `deploy/web/Dockerfile`에 있습니다. |
| 관측(self-host) | `deploy/local/langfuse/compose.yaml` | 포트 3001 | 이미지 버전을 고정했습니다. D2-1에 따라 LangSmith SaaS를 먼저 쓰고 나중에 self-host로 옮기므로 이 구성은 이전 대상으로 둡니다. |
| 인입 워커(로컬 전용) | `deploy/local/ingest-worker/Dockerfile` | 스모크 스크립트 `smoke_*.py` | compose에 서비스로 올라 있지 않습니다. |
| 로컬 파일 저장소 | `STOREOS_LOCAL_UPLOAD_DIR` 환경 변수, `local_file_storage.py` | 디렉터리 지정 | prod에서는 조립 시점에 죽습니다. 설정하지 않으면 직원 사진 제출이 503입니다. |
| 주기 작업 진입점 | `scripts/workers/*.py` | 수동 실행 | `run_automation_scheduler.py`(매분), `run_grants_ingest.py`, `run_source_watch.py`, `run_recurring_billing.py`, `run_dossier_worker.py`, `run_okf_ingest_worker.py` 등. |
| 브라우저 시험 | `pnpm e2e:live`, `e2e:manager` 등 | Playwright 설정 파일 13개 | `e2e:live`는 `storeos_live`와 개발 worker를 씁니다. |

### 6.2 운영과 비슷하게 띄우는 데 빠진 것

| 번호 | 운영에서의 모습 | 로컬 현황 | 빠진 것 |
|---|---|---|---|
| G1 | Cloud Scheduler가 `/tick`과 주기 작업을 호출합니다. | 주기 실행기를 찾지 못했습니다. 개발 worker는 e2e가 `/tick`을 호출할 때만 씁니다. | 로컬 주기 실행기(compose 서비스 또는 `scripts/dev/` 반복 스크립트). 이것이 없으면 앱을 닫은 뒤 자동 수행(F003, F004)을 로컬에서 볼 수 없습니다. 소스 감시를 한 번도 돌리지 않으면 모든 소스가 '수집 멈춤'으로 판정됩니다(`scripts/README.md`). |
| G2 | worker 앱(`worker_main`)이 별도 서비스입니다. | compose에 없습니다. api 앱에는 `/tick`이 없습니다(PLAN_62 D62-04). | compose에 worker 서비스를 추가하거나 6.3절의 수동 절차를 씁니다. |
| G3 | 체크포인터 테이블을 배포마다 한 번 설치합니다(`setup_storeos_checkpointer.py`). | compose의 `storeos-migrate`는 `migrate_storeos.py`만 실행합니다. 체크포인터가 없으면 `/tick`이 500이고 브리핑은 '자동 처리 중 0'만 보입니다(`AGENTS.md` 증상 표). | `storeos-migrate` 다음 단계에 체크포인터 설치를 추가하거나 문서화합니다. |
| G4 | 런타임 기준선과 실행 파일 digest 계약을 배포 이미지에서 적용합니다(`bootstrap_storeos_runtime.py`, `contract_runtime_executable_digest.py`). | compose에 없습니다. dev에서 필요한지는 확인하지 못했습니다. | 필요 여부 확인. |
| G5 | 앱이 쓰는 DB가 운영 DB 한 개입니다. | compose의 api가 쓰는 DB는 `storeos`(pytest 공유 DB)입니다. 개발 worker와 시드는 `storeos`를 거부합니다(`LOCAL_DEV_DATABASES`에 없음). `storeos_dev`를 만드는 절차는 레포 어디에서도 찾지 못했습니다. | 로컬 운영형 DB를 `storeos_dev`로 통일하고 DB 생성을 compose 초기화에 넣는 일. pytest가 compose의 api 데이터를 지우는 충돌도 이 통일로 사라집니다. |
| G6 | 사용자는 Supabase Auth 또는 Identity Platform으로 로그인합니다. | 로컬 대체는 인증을 우회하는 개발 API 하나뿐입니다. compose의 api는 실제 토큰 검증을 요구합니다. | 인증까지 운영과 비슷하게 하려면 인증 공급자 프로젝트가 필요합니다. 외부 서비스이고 사용자 결정이 필요합니다. |
| G7 | 웹이 별도 컨테이너로 뜹니다. | compose에 없습니다(compose 머리 주석: web은 앱 구현 후 추가). | `deploy/web/Dockerfile`로 빌드하면 `NEXT_PUBLIC_*` 값이 빌드 인자로 박힙니다. compose 서비스를 추가해야 합니다. |
| G8 | 모델 키와 외부 키를 Secret Manager가 주입합니다. | compose의 api는 `.env.local`만 읽고 루트 `.env`는 읽지 않습니다. 키 이름은 `DEEPSEEK_API_KEY`, `OPENAI_API_KEY`, `TAVILY_API_KEY`, `BIZINFO_CRTFC_KEY`, `LAW_OC`입니다. | 어느 파일을 쓸지 정하고 문서화합니다. 이름이 비슷한 두 파일이 섞이면 키가 있는데 안 읽히는 상태가 됩니다. |
| G9 | LangSmith 추적(D2-1). | `.env.example`에 `LANGSMITH_*` 이름이 없습니다(`LANGFUSE_*`만 있음). | C08에서 이름을 정의합니다. 값은 사용자가 `.env`에 넣습니다. |
| G10 | 결제 키. | 비워 두면 모의 어댑터가 서고 `NEXT_PUBLIC_MOCK_BILLING=1`로 모의 결제 버튼이 열립니다. | 실제 test 키 호출은 2단계(PAY-01). |
| G11 | 승인된 외부 발신을 배달하는 수신 서비스. | 레포에 없습니다(`http_dispatcher.py`가 보내는 서명 헤더를 받는 라우트가 `src/`에 없음). | 카카오 해제 때 함께 필요합니다(4절). 지금은 앱 안 전달만 쓰므로 영향이 없습니다. |
| G12 | 컨테이너 이미지의 Python 버전. | 이미지 3.12.13, 로컬 해석기 3.13.12. | 이미지 빌드 상태에서 `uv sync --frozen`과 시험을 한 번 실행해 차이를 확인합니다. |
| G13 | 쿠팡 IP 허용 등록. | 고정 IP가 없습니다. GCP 보류에 묶여 있습니다. | 로컬에서는 해결할 수 없으므로 CONN-KR-05는 3-8에 둡니다. |
| G14 | 샌드박스 제어 서비스(PLAN_65). | 로컬 프로세스 실행기와 시험이 있습니다(`test_local_process_executor.py`). 실제 Cloud Run Job 수용 여부는 재지 못했습니다. | 로컬에서는 로컬 실행기로 검증합니다. |

### 6.3 현재 문서에서 이어 붙인 최소 기동 순서

아래는 `docs/agents/e2e-control.md` §D, `scripts/README.md`, 각 스크립트 머리말에서 가져온 것입니다. G5에 적은 대로 `storeos_dev` DB를 먼저 만들어야 하는데 그 절차는 찾지 못해 1번 앞에 사람이 해야 하는 일로 표시했습니다.

0. (사람) PostgreSQL에 `storeos_dev` DB를 만듭니다. 절차 미확인.
1. `docker compose -f deploy/local/compose.yaml up -d storeos-db kp-db`
2. 마이그레이션과 시드: 환경 변수 `STOREOS_LOCAL_MIGRATIONS=1`, `STOREOS_MIGRATION_DSN`(관리자 DSN, DB `storeos_dev`)를 주고 `uv run python scripts/db/migrate_storeos.py`를 실행한 뒤 `uv run python scripts/seed/seed_local_dev.py`를 실행합니다.
3. 체크포인터 설치: 같은 관리자 DSN으로 `uv run python scripts/db/setup_storeos_checkpointer.py`. 이 단계는 §D에 적혀 있지 않고 G3의 근거(`AGENTS.md` 증상 표)로 추가했습니다. 실행 전에 필요 여부를 확인합니다.
4. API: `DATABASE_URL`(앱 DSN), `STOREOS_SERVICE_DSN`(관리자 DSN), `STOREOS_PHONE_HASH_PEPPER`(16자 이상)를 주고 `uv run python scripts/dev/run_local_dev_api.py`.
5. worker: `uv run python scripts/dev/run_local_dev_worker.py` (8081).
6. 웹: `web/.env.local`에 `STOREOS_API_URL=http://127.0.0.1:8080`과 `E2E_MOCK=1`을 두고 `pnpm dev` (3000).
7. 주기 작업: G1에 따라 필요한 스크립트를 수동 실행합니다.

### 6.4 권고 순서

1. G5(DB 통일과 생성 절차)를 먼저 정합니다. 나머지 모든 단계가 이 DB 이름에 걸려 있습니다.
2. G3, G2, G1을 한 번에 compose로 묶어 `docker compose up` 한 번으로 6.3절의 2~5단계가 돌게 합니다.
3. G8, G9로 키 파일 규칙과 LangSmith 변수 이름을 정합니다.
4. G7(웹 컨테이너)과 G6(인증)은 사용자 결정이 필요하므로 마지막에 둡니다.

## 7. 연결 미확인 항목

추측으로 채우지 않은 항목입니다.

### 7.1 PLAN71 기능 번호와 연결하지 못한 연동

| 항목 | 이유 |
|---|---|
| global-1~15 (Asana, Box, Canva, Dropbox, Figma, Granola, HighLevel, Intuit QuickBooks, Klaviyo, Lovable, Notion, Shopify, Slack, Stripe, Zoom) | 대장의 `feature_bindings`가 비어 있고 기획서와 근거 문서에도 기능 연결이 없습니다. 출처는 후보 열거(`docs/design/agent-manager-smb-expansion.md:34`)뿐이며 API 문서가 아닙니다. |
| data-4 법제처 | 법령은 계산 없이 근거 인용에만 쓰며(`law.py`), 직접 연결된 기능 번호를 찾지 못했습니다. F053과는 지식 플레인 DB와 임베딩 조건만 공유합니다. |
| data-5 국세청 | 소비자가 없습니다(온보딩 사업자 인증이 D10으로 제거됨). |

### 7.2 연동 대상 공급자를 정하지 못한 기능

| 기능 | 이유 |
|---|---|
| F010 이메일·일정·뉴스에서 업무 정리 | 메일·캘린더 공급자가 대장과 후보 37개에 없습니다. |
| F012 음성·전사 | 전사 공급자 설정 이름을 `.env.example`에서 찾지 못했습니다. 보존 정책은 D68-05입니다. |
| F023 입사 준비·계정 인수인계 | 계정 활성·회수 대상 서비스가 정해지지 않았습니다. |
| F040 한산 시간 광고 | 광고 집행 플랫폼이 후보 37개에 없습니다. |
| F062 공개 체험과 실제 상담 접수 | 레포 밖 외부 앱과 상담 수신처를 열람하지 못했습니다. |

### 7.3 레포 밖 공식 문서로 재확인해야 하는 사실

네트워크를 쓰지 않아 확인하지 못했습니다. 모두 '추정' 또는 '과거 기록'으로 취급합니다.

- 토스페이먼츠 live 키 전환에 가맹 계약이나 심사가 필요한지.
- data.go.kr API별 활용신청 승인의 필요 여부와 소요 시간.
- Google 사업 프로필 API의 접근 승인 절차, 쿼터, 다점포 location 관리.
- Meta 앱 심사의 소요와 `instagram_content_publish` 권한 조건. Reels 90초 제한이 현재도 같은지.
- CODEF 데모 이용 절차와 현재 가격. 카페24 앱 등록과 심사 여부. 팝빌 테스트 환경 여부.
- 카카오 알림톡의 현재 단가와 딜러 요건(4절은 2026-06-19 조사 기록 기준).

### 7.4 정의 원문을 찾지 못한 용어

- 'PLAN70 D14 목적 제한'과 '실provider 보류'. `PLAN_71_adlc_engine_product_completion.md:276`의 문장에서만 확인했습니다(`c11` 4절).
- 이 두 용어에 개별 공급자 목록이 연결되어 있는지는 확인하지 못했습니다.

### 7.5 이번에 하지 못한 확인

1. 어떤 시험도 실행하지 않았습니다. 시험 파일 존재와 코드 내용만 읽었습니다.
2. 키의 존재와 유효성을 확인하지 않았습니다. `.env`를 열지 않았습니다.
3. compose 기동과 Docker 빌드를 하지 않았습니다.
4. 6.2절의 G4(런타임 기준선 적용이 dev에 필요한지)와 6.3절의 0번(`storeos_dev` DB 생성 절차)은 근거를 찾지 못했습니다.
5. `c11-external-conditions.md`의 판정을 W 파일로 다시 확인한 범위는 1.4절의 5건과 이 문서가 인용한 파일입니다. 나머지 판정은 `c11`을 그대로 따랐습니다.
