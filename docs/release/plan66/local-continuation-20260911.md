# PLAN66 로컬 후속 구현 — 2026-09-11

> 최종 로컬 검증: 백엔드 8,535건 통과·40건 건너뜀, 별도 보안 989건 전부 통과, 웹 2,620건 통과·6건 건너뜀. 정적 검사·타입·OpenAPI·빌드와 두 실제 로컬 브라우저 흐름이 통과했다. 검증 소스 3,821개를 전후 대조했으며 제품 코드 변경은 없었다.

실제 업체·고객 환경이 필요한 작업과 GCP 배포를 제외한 로컬 구현 묶음이다.
기존 `implementation-status.json`의 45개 작업과 8개 출시 게이트가 판정 정본이며,
이 문서는 전체 PLAN66 완료나 운영 적용을 선언하지 않는다.

## 구현 범위

| 항목 | 연결한 경로 | 검증·제한 |
|---|---|---|
| HQ-02/04 문서 개정 | `/ops/standards/rechecks` → 업로드 → 검증된 페이지 manifest → 기존 기준의 중립적 출처 연결 → 명시적 구/신 문서·쪽 대응 → 기존 worker의 bounded drain → 영향 항목 검토 → 유지 사유 또는 정확한 후속 발행 | 원문 출처 연결은 M3 승격이 아니다. 텍스트와 기존 파서가 검증한 텍스트 페이지를 지원한다. 시각 자료만 있는 페이지는 재검토용 manifest 지원으로 주장하지 않는다. |
| GOV-02 자료 반환 | `/settings/data-return` → 대상·시각·범위 요청 → 승인·이용 종료 → 실제 반환 파일 준비 → SHA 확인 다운로드 → 반환 확인 기록 | 승인 manifest에 건수와 원천 행 ID 해시를 결속한다. 추가/삭제/동일 건수 교체는 새 요청·승인 필요. 파일 준비 후 값이 바뀌면 재준비한다. |
| GOV-03 범위 보호 | 삭제 요청의 계획·조회·승인·실행·결과 기록·대사·재시도마다 현재 멤버십과 명시 매장 범위 검증 | tenant 전체 삭제는 매장에 묶이지 않은 검증된 호출과 활성 tenant 전역 멤버십이 필요하다. 고객 데이터 삭제는 수행하지 않았다. |
| IMP 준비 | 기존 수기 판매량 API를 호출하는 `scripts/ops/import_manual_sales_csv.py` | POS connector·메뉴/원가/직원/alias 대량 도입 완료가 아니다. 원천 업체 형식은 D66-02 확정 후 연결한다. |

추가 마이그레이션은 `0136_document_revision_provenance.sql`,
`0137_governance_return_artifacts.sql`, `0138_return_approved_selection.sql`이다.
기존 migration 이력을 덮어쓰지 않았다. 신규 테이블의 RLS·원자적 저장·정확한 후속 발행
결속과 부모 매장 격리를 검사한다. 기존 반환 요청에는 선택 digest가 없을 수 있으므로
새 파일을 준비하려면 새 요청·승인으로 원천 목록을 확정해야 한다.

반환 파일은 서버에 원문 사본을 중복 보관하지 않는다. 승인한 원천 ID 목록과 파일 seal만
영속화하고, 다운로드·확인 때 현재 원천으로 재생성해 해시를 대조한다. 시간 기준은 원천
이벤트의 선택 기준이며 변경 가능한 값의 과거 상태 복원을 뜻하지 않는다. 선택된 지식
문서 원본은 정규 저장 키와 SHA를 확인한 바이트를 포함한다. 점검 첨부 파일 바이트,
외부 KP 색인과 프레임워크 체크포인트 전체 반환은 별도 검증 어댑터가 필요하다.

## 로컬 수기 판매량 CSV

UTF-8(선택적 BOM), 최대 1 MiB·1,000행이다. 헤더는 다음 네 개만 허용한다.
`menu_id`에는 기존 수기 입력에서 사용하는 메뉴 식별자를 넣는다. 취소·반품·음수,
외부 POS 의미 해석과 alias 자동 매핑은 지원하지 않는다.

```csv
business_date,menu_id,units_sold,source_row_id
2026-09-01,menu-coffee,2,manual-row-001
```

우선 읽기 전용 미리보기를 만든다. 아래 식별자는 실제 대상 매장으로 바꾼다.

```powershell
uv run --frozen --no-sync python scripts/ops/import_manual_sales_csv.py sales.csv --store-id "<store-uuid>" --source-name "manual-opening-sales"
```

미리보기의 대상·정규화 행·오류·`approvalDigest`를 검토한 뒤 같은 명령에
`--approve-digest "<검토한 해시>" --report "sales-progress.json" --batch-size 20`을 붙인다.
적용할 때만 실행 셸에 `STOREOS_IMPORT_API_URL`과 검증된 사용자의
`STOREOS_IMPORT_BEARER_TOKEN`이 필요하다. 토큰을 명령 인자·미리보기·보고서에 적지 않는다.
도구는 기존 `/v1/finance/sales-entries`를 호출하므로 기존 매장 권한·F05 자격을 따른다.
외부 대상은 HTTPS origin만, HTTP는 loopback origin만 허용한다. 리디렉션을 따라가지 않는다.

한 번에 기본 20행, 최대 100행을 시도한다. 같은 report로 재실행하면 실패·미처리 행만
시도하고, 응답이 유실된 행도 같은 서버 멱등키를 재사용한다. Ctrl+C는 현재 요청 결과가
불확실하면 실패로 남기고 추가 전송을 멈춘다. 같은 논리 원천에는 `source-name`과
`source_row_id`를 유지해야 하며, 같은 키에 다른 판매 사실을 보내면 기존 API가 거절한다.
source 이름을 바꾸면 다른 논리 입력으로 취급되므로 중복 회피 수단으로 쓰지 않는다.
오류행이 있으면 기본적으로 적용하지 않으며 `--allow-invalid-rows`는 유효행만 적용한다.
report의 적용/실패/오류/미처리 합계는 전체 행 수와 일치한다. 이 파일은 로컬 재시도 기록이며
고객 도입 인수·완료 증명서가 아니다. 최종 합계는 서버 자료와 대조해야 한다.

## 재현과 증거

전용 Docker State/KP, 사설 소스 사본·`.next`·업로드 저장소에서 실행했다.
외부 토큰 없이 진행했고 기존 공유 DB·고객 자료를 초기화하지 않았다.
검증 결과는 `local-continuation-evidence-20260911.json`과 연결된 로그/JUnit에서 확인한다.
서로 겹치는 테스트 실행의 건수는 더하지 않는다.

- `test/integration/test_document_revision_lifecycle_pg.py`: manifest/processed 원자성,
  purge 중 문서 부활 방지, 철회된 권한, 타 매장 범위, worker 재실행,
  동일 발행 successor와 새 출처 결속, raw authenticated manager/auditor 부모 격리.
- `test/integration/test_governance_return_artifact_pg.py`: 승인 선택 변경·파일 drift,
  원본 바이트·저장 키·해시, caller가 지정한 임의 URL의 반환 완료 거절,
  삭제 요청 전 경로의 매장/tenant 범위 반례.
- `test/integration/test_manual_sales_csv_pg.py`: 실제 HTTP/PG commit 뒤 응답 유실,
  겹치는 파일과 다른 사실의 동일 키, 직원·타 tenant 입력 거절.
- `pnpm run e2e:hq-document`: 실제 업로드·worker·후속 발행·두 매장 수신/수행/본사 마감.
  외부 텍스트 색인만 명시적인 로컬 상태 테이블로 대체했다. 실제 업체·LLM 호출 증거가 아니다.
- `pnpm run e2e:data-return`: 실제 요청·승인·종료·준비·다운로드·해시·확인·재접속.
  이 브라우저 시나리오는 합성 매장 정보 파일이며, 업로드 원본 바이트는 별도 PG 시험이다.

## 남은 조건

| 구분 | 남은 작업·담당 근거 |
|---|---|
| 운영 환경 | IAM 실제 인증 round trip, GCP 후보·승격·rollback·복원, Secret 회전, 운영 Langfuse 전체 런타임 수신·보존/업그레이드. DEP/IAM/OBS, D66-05/06/11 |
| 업체 계약 | 실제 지원 POS 형식·서명·취소/반품·원천 대사, 연결별 credential 검증, 도입 mapping과 대량 실행. POS/IMP, D66-02/07 |
| 업무·상업 결정 | 처리 창·부하/SLO, 가격·효력일·환불/청구, 지원 수신자·대체 담당·독립 CS 인수, 실제 동의/반환/보존 권리. RUN/BIL/BUD/SUP/GOV, D66-03/04/07/08/10 |
| 추가 인수 | 다른 본사 문서 포맷 표본, 도메인 정보구조·기준값, 전체 원천 반환·진행/미확정 결과의 정정 manifest, 격리 복원 AT-15, 독립 tenant 공통 업그레이드 및 실제 파일럿. HQ/GOV/REL, D66-09/10/12 |

`customer-delivery-template.json`은 IMP-04 필수 필드를 빠뜨리지 않도록 마련한 미승인
양식이다. 비어 있는 계약·담당자·실행 digest·증거를 임의 값으로 채우거나 출시 통과로
해석하지 않는다. 이번 로컬 구현은 해당 조건의 준비 작업이며 전체 작업 상태를 자동으로
complete로 올리는 근거가 아니다.
