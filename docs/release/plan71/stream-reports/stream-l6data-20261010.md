# 흐름 l6data 보고서: data.go.kr 계열 포트·드라이버 계약

상태: 구현과 검증 완료. 작업 트리 `C:/Users/aquap/.codex/worktrees/p71-l6data`, 전용 DB `storeos_p71_l6data`. migration은 만들지 않았다(배정 0269~0270 미사용, 저장 열 추가 없음). git commit, push, 실 네트워크 호출, 키 값 조회는 하지 않았다.

## 목표
- data.go.kr 계열 4개 원천의 포트(Protocol), 응답 DTO, 매퍼, 드라이버 계약을 고정 응답 대역 시험으로 닫는다. 원천은 K-Startup 공고(15125364, F030), 소진공 상가(상권)정보(15012005, F042), 국토부 상업업무용 부동산 매매 실거래가(F042), 기상청 단기예보(15084084, F033)다.
- 소비자 연결은 F030에 K-Startup을 두 번째 원천으로 붙이는 데까지만 했다. F042, F033 소비자 연결은 하지 않았다.
- 라이브 시험은 원천별 1건씩 작성만 했고 실행하지 않았다.

## 설계 결정
1. 구조는 기업마당 드라이버(`bizinfo.py`)와 같다. `BaseDriver`(재시도, stale 캐시, egress, credential_ref) 위에 원천별 드라이버를 올린다. 원천마다 새 모듈이다: `kstartup.py`, `semas_stores.py`, `molit_trade.py`, `kma_forecast.py`. 공통부는 `data_go_kr.py`.
2. 오류 분류를 transport 계층에서 한다. data.go.kr 게이트웨이는 키 오류와 한도 오류를 HTTP 200과 XML(`OpenAPI_ServiceResponse`)로 주는 일이 많은데, `BaseDriver`는 상태 코드만 보므로 이를 성공으로 읽고 캐시에 저장한다. 그래서 `DataGoKrClassifyingTransport`를 `BaseDriver` 안쪽에 두어 오류 본문이 캐시에 닿기 전에 분류한다(시험: 오류 뒤에도 캐시가 바뀌지 않음).
3. 일시 장애와 영구 차단을 타입으로 가른다. `OpenDataTransientError`, `OpenDataBlockedError`(둘 다 `DriverError`의 하위 형이라 기존 호출자는 그대로 동작, 서로의 하위 형이 아님). 분류표는 도메인 서비스 `open_data_codes.classify_gateway_error`가 정본이다(이름이 코드보다 우선, 코드 20은 이름으로 구분).
   - 영구 차단: 키 미등록(30), 만료(31), IP 미등록(32), 키 없음/접근 거부(20), IP 차단(29), 서비스 폐기(12), 잘못된 요청(10, 11), HTTP 4xx, 안전하지 않은 XML(DTD), 모르는 코드(`unknown_code`로 닫고 사람이 보게 함).
   - 일시 장애: 서비스 오류(01, 02, 04, 05), 초당 한도(23), 일 한도(22), 시간 초과, HTTP 429/5xx, HTML 점검 페이지나 알려진 봉투가 없는 응답(`INVALID_RESPONSE`).
   - 일 한도(22)와 로컬 일 한도는 `retry_scope="next_day"`로 재시도 없이 즉시 올린다(같은 날 재시도는 거절만 반복). 나머지 일시 장애는 `BaseDriver` 백오프 재시도 후, 끝내 실패하면 마지막 원인을 타입 있는 오류로 올린다. 낡은 캐시가 있으면 오류 대신 `degraded=True` 결과로 대신한다.
4. 응답 필드 누락은 행을 버리지 않는다. DTO의 `needs_review`에 필드 이름을 남기고 값은 `None`으로 둔다(기본값으로 채우지 않음). 객체가 아닌 행은 `OpenDataPage.unreadable_rows`로 센다. 알려진 봉투가 전혀 없는 응답은 '빈 결과'가 아니라 `INVALID_RESPONSE`로 처리한다(모르는 모양이 '데이터 없음'으로 읽히는 거짓 정상 방지). 기상청 `03 NODATA`만 정상 빈 결과로 취급한다.
5. 데이터 분류: 네 원천은 DCM-000(공공 데이터)이다(`OPEN_DATA_CLASSIFICATION_ROW`, 시험이 `data-classification.md` 행을 읽어 대조). DTO에는 `tenant_id`, `store_id` 등 매장 식별 열을 두지 않는다(시험이 열 이름 검사). 소진공 상가업소번호는 `business_id`로 이름 지어 우리 매장 식별자와 혼동되지 않게 했다. 국토부 거래 당사자 구분(개인/법인)은 담지 않는다(최소 수집). 소진공 반경 조회의 중심 좌표는 매장 위치에서 올 수 있어 소수 셋째 자리(약 100m)로 줄여 보낸다.
6. 서비스 키: `DATA_GO_KR_API_KEY` 하나. `credential_ref`(`cred://datagokr/serviceKey`)로만 드라이버를 지나고 `CredentialInjectingTransport`가 쿼리 `serviceKey`에 주입한다. 인코딩 키(`%2B` 등)가 들어와도 풀어서 이중 인코딩을 막는다. 키가 없으면 네트워크로 나가기 전에 `OpenDataBlockedError(key_missing)`. 오류 메시지와 속성에 키를 싣지 않는다.
7. F030 연결: `composition/open_data.py`의 `ingest_kstartup_grants`. 필수 필드(공고 번호, 제목, 접수 마감일, 상세 주소)가 모두 있는 공고는 소스 기본 신뢰도(0.85)로, 하나라도 비면 `low_confidence`(0.425 < 초안 기준 0.6)로 적재해 사람이 원문을 확인하기 전에는 초안을 만들지 못하게 했다. 마감일이 없는 공고가 '상시 모집'으로 읽혀 조용히 통과하는 것을 막기 위한 장치다. `external_id`는 `kstartup-<pbanc_sn>`로 접두를 붙여 원천 사이 번호 공간 충돌을 피한다(번호가 없으면 제목, 기간, 주소의 해시로 안정적인 임시 번호). 자격 요건(`requirements`)은 읽지 않으므로 `None`이다.
8. 공용 파일은 건드리지 않았다. `parts.py`, `runtime.py`, `composition/__init__.py`, `ports/__init__.py`를 수정하지 않고 새 모듈(`composition/open_data.py`, `ports/open_data.py`)로 두었다(p8c와 충돌 없음). 포트는 드라이버가 명시적으로 상속해 mypy가 적합을 확인하고, `test_declared_surface_has_a_runtime_path`(어댑터 없는 포트 센서)를 통과한다.
9. 배치 연결: `scripts/workers/run_grants_ingest.py`가 기업마당 인입 뒤에 K-Startup 인입을 이어서 돈다. `DATA_GO_KR_API_KEY`가 없으면 건너뛴다고 출력하고 성공(0)으로 끝난다. K-Startup 실패는 일시 장애와 영구 차단을 출력에서 구분하고 Job을 실패(1)로 끝낸다. 상류 메시지 원문은 출력하지 않는다.

### 공식 명세 확인 결과 (라이브 조회 2026-10-10)
- 확인함: 게이트웨이 공통 오류 코드표(data.go.kr 15125364 페이지). K-Startup 서비스 URL `https://apis.data.go.kr/B552735/kisedKstartupService01`, 오퍼레이션 이름 4종, 개발계정 일 10,000건, 소진공 15012005의 데이터 형식(REST, JSON+XML)과 제공 항목(상가업소번호, 상호명, 상권업종, 경도, 위도 등).
- 제3자 문서(NomaDamas/k-skill)로만 확인: K-Startup 공고 항목 필드 이름(`biz_pbanc_nm`, `intg_pbanc_biz_nm`, `supt_regin`, `supt_biz_clsfc`, `aply_trgt`, `pbanc_rcpt_bgng_dt`, `pbanc_rcpt_end_dt`, `detl_pg_url`, `rcrt_prgs_yn`, `pbanc_sn`), 날짜 형식 `YYYYMMDD`, 서비스 키 파라미터를 직접 호출에서 `ServiceKey`로 쓰는 코드.
- 확인하지 못함(추정, 코드 주석에 표시): 공식 활용명세 전부가 이미지와 zip이라 읽지 못했다. 따라서 4개 원천의 요청 파라미터 이름 전부(K-Startup `page`/`perPage`/`returnType`, 소진공 `cx`/`cy`/`radius`/`divId`/`key`, 국토부 `LAWD_CD`/`DEAL_YMD`/`_type`, 기상청의 `numOfRows`/`pageNo`), 서비스 키 파라미터 대소문자(`serviceKey` 대 `ServiceKey`; 상수 `DATA_GO_KR_KEY_PARAM` 하나로 모아 둠), K-Startup 응답 봉투 키(`totalCount`/`matchCount`/`currentCount`), K-Startup 기관 필드 `pbanc_ntrp_nm`, 소진공 중분류 이하와 주소 필드, 국토부 JSON 지원 여부와 영문 태그 이름(JSON과 XML 둘 다 판독하도록 만듦), 기상청 `PTY` 코드 뜻. 옛 소진공/기상청 매퍼(PLAN_70 B7h에서 삭제, git 이력)의 필드 이름을 기준으로 삼았다.

## 변경 파일
새 소스(12):
- `src/domain/errors/open_data.py` 오류 타입 3종
- `src/domain/services/open_data_codes.py` 게이트웨이 코드 분류표
- `src/domain/services/short_forecast_base.py` 단기예보 최신 발표 시각 계산(KST는 `korea_time.KST` 사용)
- `src/domain/value_objects/open_data.py` DTO(`OpenDataPage`, `KStartupAnnouncement`, `CommercialStore`, `CommercialTrade`, `ForecastSlot`, `ShortForecast`)
- `src/domain/interfaces/ports/open_data.py` 포트 4종
- `src/infrastructure/drivers/data_go_kr.py`, `kstartup.py`, `semas_stores.py`, `molit_trade.py`, `kma_forecast.py`
- `src/infrastructure/composition/open_data.py` 조립, egress 정책, `ingest_kstartup_grants`

수정(2):
- `scripts/workers/run_grants_ingest.py` K-Startup 두 번째 원천 호출. 같은 service-role 객체(repo, revisions, scope, extracted_at)를 재사용한다. 이 파일에는 cand4의 기존 미커밋 변경(개정 포트 연결)이 이미 있었고 그 위에 더했다.
- `.env.example` `DATA_GO_KR_API_KEY=` 추가(이름만, 값 없음)

새 시험(13): `test/unit/domain/test_open_data_codes.py`, `test_open_data_value_objects.py`, `test/unit/drivers/test_data_go_kr_gateway.py`, `test_kstartup_driver.py`, `test_semas_store_driver.py`, `test_molit_trade_driver.py`, `test_kma_forecast_driver.py`, `test/unit/mon/test_kstartup_ingest.py`, `test/unit/deploy/test_grants_ingest_kstartup.py`, `test/integration/test_kstartup_ingest_pg.py`, `test/integration/test_data_go_kr_live.py`(작성만), 공용 대역 `test/support/data_go_kr_fakes.py`.

## RED 증거
작업 디렉터리 `p71-l6data`, 환경은 공통 규칙의 export 그대로.
- 명령: `uv run --frozen --no-sync pytest <새 시험 9개 파일> --tb=line` → `9 errors during collection`, EXIT=2. 원인은 모두 `ModuleNotFoundError: No module named 'src.domain.errors.open_data'` 등 구현 모듈 부재다.
- 배치 연결 시험은 구현 후에 작성했다. RED는 구현을 임시로 끄고(`_run_kstartup` 호출을 `return 0`으로 교체) 확인했다: `test/unit/deploy/test_grants_ingest_kstartup.py` → `5 failed, 1 passed`. 이후 복원했다.

## GREEN 증거
- 신규 시험 9개 파일 최초 GREEN: `180 passed, 4 skipped`(skip 4건은 라이브 시험, `DATA_GO_KR_API_KEY 미설정`), EXIT=0.
- 라이브 시험 skip 확인: 키 없이 → `4 skipped (DATA_GO_KR_API_KEY 미설정)`; 더미 키만 있고 `STORE_OS_LIVE_TESTS` 없이 → `4 skipped (live test; set STORE_OS_LIVE_TESTS=1 to opt in)`. 네트워크 호출은 한 번도 없었다.
- 영향 디렉터리: `pytest test/unit/drivers test/unit/mon test/unit/deploy test/unit/domain` → `2888 passed, 1 xfailed`(80초, 상류 변경 반영 전 기준).
- PG(전용 DB `storeos_p71_l6data`): `pytest test/integration/test_kstartup_ingest_pg.py test/integration/test_grant_ingest.py test/integration/test_grant_revision_pg.py test/integration/test_bizinfo_fetch.py` → `25 passed`, EXIT=0. 신규 PG 시험 3건: 전역 행(tenant_id NULL)과 레지스트리 메타 적재, 같은 공고 재수집 시 신규 0건, 마감 연장 시 개정 + 이력 보존.
- 타깃 harness(어댑터 없는 포트, 시간대 단일 출처, 도메인 import 순서, 클린 아키텍처 경계, env 키 패리티 포함) + 신규 시험: `451 passed, 4 skipped`, EXIT=0 (실패 1건은 PG 시험의 Decimal 비교 오류였고 시험을 고쳐 PG 재실행 25 passed).
- `test/harness` 전체 1차: `7 failed, 874 passed, 2 skipped`. 내 변경 때문인 2건(어댑터 없는 포트, 시간대 단일 출처)은 수정 후 위 타깃 실행에서 통과했다. 나머지 5건(`test_memory_citations_resolve.py` 5개)은 이 변경과 무관한 기존 실패다: cand4 복사본에서 `src/application/use_cases/manager_instruction_conflicts.py`가 삭제된 상태(git status ` D`)인데 메모리 인덱스가 그 파일을 읽으려다 `FileNotFoundError`가 난다.

### 최종 검증
- `test/harness` 전체(최종): `uv run --frozen --no-sync pytest test/harness --tb=short` → `5 failed, 876 passed, 2 skipped` (497초), EXIT=1. 실패 5건은 전부 `test_memory_citations_resolve.py`이며 위의 기존 실패와 같다(이 변경과 무관, cand4 복사본의 삭제된 `manager_instruction_conflicts.py`). 내 변경 때문인 실패는 0건이다.
- 영향 디렉터리 + PG + 라이브(skip): `pytest test/unit/domain test/unit/drivers test/unit/mon test/unit/deploy test/integration/test_kstartup_ingest_pg.py test/integration/test_data_go_kr_live.py test/integration/test_grant_ingest.py` → `2896 passed, 4 skipped, 1 xfailed`, EXIT=0 (skip 4건은 라이브 시험, xfail 1건은 기존).
- 변경 소스 12개 + 신규 시험 12개: `ruff check` → `All checks passed!`, `ruff format --check` → `24 files already formatted`.
- `mypy`(변경 소스 12개, 임포트로 따라간 파일 포함): `Success: no issues found in 12 source files`. 마지막 실행은 마지막 docstring 줄바꿈 수정 직전이며 그 수정은 코드를 바꾸지 않았다.

## 미완료·위험
- 요청 파라미터 이름과 응답 필드 이름이 추정이다(위 '추정' 목록). 라이브 시험 실행 결과에 따라 상수 몇 개와 매퍼 필드 이름을 고쳐야 할 수 있다. 라이브 시험은 활용신청 미승인(코드 20, 30 등)을 실패가 아닌 skip으로 보고하므로 승인 여부와 구분해서 읽어야 한다.
- 서비스 키는 코드 30(미등록)을 영구 차단으로 분류한다. 활용신청 승인 직후에는 키 동기화 지연으로 일시적으로 30이 나올 수 있다(추정, 미확인). 이 경우 다음 실행에서 풀린다.
- 국토부 API가 JSON을 지원하지 않으면 요청의 `_type=json`은 무시되고 XML로 온다. XML 판독 경로가 있어 동작은 하지만 확인은 라이브 시험이 한다.
- XML 판독은 표준 라이브러리 `xml.etree`를 쓴다(`defusedxml`은 이 환경에 설치돼 있지 않아 쓰지 못했다). 대신 `<!DOCTYPE`/`<!ENTITY`가 있으면 파싱 전에 거부한다(`unsafe_xml`). 보안 훅이 stdlib XML 파서 사용을 경고했다. 의존성 추가가 가능하면 `defusedxml`로 바꾸는 편이 낫다.
- K-Startup `requirements`(자격 요건)를 읽지 않는다. 지역(`supt_regin`)과 신청 대상(`aply_trgt`)을 자격 축에 매핑하면 적격 판정에 쓸 수 있으나, 지어낸 정보가 되지 않도록 이번에는 하지 않았다.
- 배포 연결은 하지 않았다. Cloud Run 인입 Job이 `DATA_GO_KR_API_KEY`를 받으려면 Secret Manager 항목, `backend-deploy.yml`의 인입 단계 시크릿 주입(`--set-secrets`), `deploy/gcp/bootstrap-production.sh`, `scripts/ops/put_secrets.py`, 그리고 `test_grants_ingest_job.py` 형태의 단언 추가가 필요하다. 지금은 키가 없으면 `kstartup 건너뜀`을 출력하고 성공한다.
- F042(소진공, 국토부)와 F033(기상청) 소비자 연결은 하지 않았다. 드라이버, 포트, 라이브 시험까지다. 소진공은 활용신청 승인이 필요하다.
- 마감일이 `None`인 K-Startup 공고는 낮은 신뢰도로 적재되지만, 마감 기준 매칭(`parse_apply_end`)이 `None`을 마감 없음으로 읽는다. 초안 생성은 막히지만 추천 목록에는 나올 수 있다. 추천 단계에서 신뢰도를 보는지는 확인하지 않았다.
- `ingest_kstartup_grants`는 F030 배치(`run_grants_ingest.py`)에서만 호출된다. 도달성 센서에는 걸리지 않았다(별도 조치 없이 통과).

## 통합 시 주의
- 라이브 시험 실행 명령(통합 담당, W에서):
  ```bash
  cd "C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저"
  set -a; . ./.env; set +a   # DATA_GO_KR_API_KEY 값은 출력하지 않는다
  export UV_PROJECT_ENVIRONMENT="C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/.venv" PYTHONUTF8=1
  STORE_OS_LIVE_TESTS=1 uv run --frozen --no-sync pytest test/integration/test_data_go_kr_live.py -rs --tb=short; echo EXIT=$?
  ```
  `.env` 로더(`load_local_env`)의 allowlist에는 이 키가 없으므로 위처럼 셸에서 올려야 한다(allowlist 내용은 `test_local_env_loading.py`가 고정하므로 건드리지 않음). 원천마다 활용신청이 따로 필요하며, 미승인이면 해당 시험은 skip(사유에 코드와 reason 표시)이다. 실패 시 단언 메시지의 `needs_review`, `unreadable_rows`로 어긋난 필드를 본다.
- 병합 충돌 가능 파일은 `scripts/workers/run_grants_ingest.py`(다른 흐름이 같은 인입 Job을 고치면 충돌)와 `.env.example`(한 줄 추가)뿐이다. 나머지는 전부 새 파일이다.
- `test/support/data_go_kr_fakes.py`는 `test.builders.make_policy`에 의존한다.
- 새 포트 4종은 `ports/__init__.py`에서 다시 내보내지 않았다(`from src.domain.interfaces.ports.open_data import ...`로 직접 import). 다시 내보내면 `test_domain_import_order`의 방향 규칙을 확인해야 한다.
- 이 포트들은 sensors `_declared_ports`가 선언을 읽고 `src/infrastructure/`에서 이름이 나오는지 본다. 드라이버가 포트를 상속하므로 통과한다. 드라이버 상속을 지우면 센서가 실패한다.
