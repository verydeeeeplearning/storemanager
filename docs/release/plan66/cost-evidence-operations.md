# 계약 원가 증빙 운영

`scripts/ops/manage_cost_evidence.py`는 승인된 원천 증빙과 배부 입력을 저장하고, 저장된 자료로 계약·월별 불변 보고서를 만든다. 공급자 인보이스·고객 수금·도입/지원 노동·모델 예산 추정·공헌이익을 구분한다. 미확인 금액은 `null`로 유지한다.

## 실행 환경과 권한

- 운영 이미지에 스크립트가 포함된다. 전용 운영 실행 환경에서 `STOREOS_SERVICE_DSN`을 주입한다. 공개 API에 관리자 DSN을 추가하지 않는다.
- 원천 파일은 재무/운영 담당자가 검토한 값이어야 한다. 명령은 공급자 API를 호출하거나 가격·세금·시급을 결정하지 않는다.
- `source_ref`, `source_version`, `allocation_key_ref`에는 권한이 관리되는 원문/승인 기록을 찾아갈 수 있는 참조를 사용한다. 토큰, 원본 인보이스 본문, 직원 개인정보를 넣지 않는다.
- 마이그레이션 `0116`, `0122`, `0124`가 적용된 환경이 필요하다. 이 문서 작성 과정에서 실제 운영 DB에 명령을 실행하지 않았다.

## 증빙 입력

하나의 JSON 객체를 파일로 전달한다. 필수 필드는 `tenant_id`, `period`(YYYY-MM), `evidence_ref`, `evidence_version`(1 이상), `kind`, `basis`, `source_ref`, `source_version`이다.

| 필드 | 의미 |
|---|---|
| `kind` | `model_budget_estimate`, `provider_invoice`, `subscription_charge`, `onboarding_labor`, `support_labor`, `contribution_margin` |
| `basis` | `estimate`, `measured`, `invoiced`, `charged`, `declared` |
| `amount_minor`, `currency` | 확인된 정수 최소 화폐 단위와 통화. 미확인은 둘 다 `null`. 공헌이익만 음수 허용 |
| `contract_ref` | 계약 직접 귀속. `null`은 공통 증빙이므로 계약별 배부 필요 |
| `quantity`, `quantity_unit` | 측정량과 단위. 노동 시간은 승인된 금액과 별도로 보존 가능 |
| `captured_at` | 시간대가 있는 ISO 시각. 같은 시점의 UTC/KST 표현은 동일하게 처리 |

```powershell
uv run --frozen python scripts/ops/manage_cost_evidence.py record-evidence --file approved-evidence.json
```

동일 참조·버전·내용은 재전송할 수 있다. 같은 참조·버전에 다른 값을 쓰면 오류다. 정정은 새 버전으로 기록한다. 성공 출력은 저장된 증빙 hash이며 실패 출력은 오류 종류만 포함한다.

## 공통 비용 배부

배부 JSON에는 `tenant_id`, `period`, `allocation_ref`, `allocation_version`, `source_evidence_ref`, `source_evidence_version`, `target_contract_ref`, `basis`, `allocation_key_ref`, `allocated_amount_minor`, `currency`를 넣는다. `basis`는 `explicit`, `store_count`, `model_usage`, `support_minutes` 중 하나다. 실제 비율이나 금액은 승인된 규칙에 따라 입력한다.

```powershell
uv run --frozen python scripts/ops/manage_cost_evidence.py record-allocation --file approved-allocation.json
```

새 배부 버전은 이전 버전을 대체하며 과거 행을 삭제하지 않는다. 원천 변경으로 해제된 금액은 다시 배부할 수 있다. 모든 계약의 현재 배부 합계가 해당 원천 금액을 넘으면 동시 요청에서도 거부한다. 같은 배부 참조의 회계 월 변경은 허용하지 않는다.

## 계약 보고서

```powershell
uv run --frozen python scripts/ops/manage_cost_evidence.py report --tenant-id TENANT_UUID --period 2026-09 --contract-ref CONTRACT_REF --report-ref REPORT_REF --report-version 1
```

출력에는 분류별 금액, 공급자 청구와 모델 추정의 차이, 공통 공급자 비용의 미배부액, 관련 원천·배부의 정확한 버전과 hash가 포함된다. 동일 보고서 ID의 재실행 결과는 같아야 한다. 원천/배부가 바뀌면 새 보고서 버전이 필요하며 과거 보고서는 그대로 남는다.

`source_trace_complete`는 저장된 관련 증빙의 참조가 존재한다는 뜻이다. 원문 진위나 FIN 승인 여부를 자동 인증하지 않는다. 과거 보고서에 버전 연결이 없으면 미확인 상태로 읽으며 출처를 만들어 채우지 않는다.

## 검증과 잔여 인수

`.omx/plan66/cost-operator-linux-final.xml`: PostgreSQL 저장/보고서·배부 경합·원천 버전·음수 공헌이익·명령 함수와 관련 도메인 회귀 **30 passed**. 이 초기 시험은 명령 함수를 import해서 호출했다.

독립 검토에서 파일 직접 실행의 import 경로와 없는 배부 원천의 오류 처리가 빠진 것을 발견하여 수정했다. `cost-cli-subprocess-green.xml` **4 passed**는 레포 밖 작업 디렉터리에서 문서의 Python 파일 명령을 실제 subprocess로 실행한다. 원천·배부 저장→보고서→재실행 및 원천 없음의 JSON 오류를 실제 PostgreSQL로 검증했다. `cost-entrypoint-red.xml`, `cost-cli-subprocess-red.xml`에 수정 전 실패를 남겼다.

실제 공급자/고객 자료 자동 수집, 운영 접근 배포, 승인 원가율·근무기록 대사와 REL-03 파일럿 공헌이익 인수는 남아 있다. 이 결과로 BUD-03이나 출시 게이트를 완료 처리하지 않는다.
