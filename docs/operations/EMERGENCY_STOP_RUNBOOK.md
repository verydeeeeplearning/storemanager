# 운영자 긴급 정지 절차

작성: 2026-10-08 (PLAN_70 Phase 3 D-44). 대상: 서비스 운영자.

## 1. 이 절차가 하는 일

사고가 났을 때 한 회사의 '승인은 났지만 아직 나가지 않은 발송'을 즉시 막습니다. 도구는 `scripts/ops/emergency_stop.py`이고, `delegation_policy_revocations` 표에 다음 epoch 행을 하나 추가합니다.

행이 추가되면 발송 경로가 두 가지를 검사해 막습니다.

- epoch가 바뀐 경우. 승인 시점의 정책 스냅샷에 얼려 둔 epoch와 현재 epoch가 다르면 `aggregate_safety_revocation_drift`로 막습니다. 금지 목록에 무엇을 적었는지와 상관없이, 정지 이전에 승인된 발송은 모두 이 검사에 걸립니다.
- 금지 목록에 해당하는 경우. 금지 목록에 그 도구 이름, capability 이름(예: `mon03`), `aggregate_saga`, 또는 `*`가 있으면 `aggregate_action_revoked`로 막습니다.

막힌 발송은 외부 효과 없이 끝납니다. outbox 항목은 `dead_letter` 상태가 됩니다.

## 2. 하지 못하는 일

- 이미 나간 발송을 되돌리지 못합니다.
- 모델 호출이나 점주 화면 조회를 막지 않습니다. 막는 대상은 승인된 발송 실행뿐입니다.
- 정지된 발송이 점주 화면에서 어떻게 보이는지는 확인하지 못했습니다. 보안 시험은 발송 효과가 0건인지만 확인합니다.
- `tenant_policies.effect_kill_switch`는 이 도구가 다루지 않습니다. 같은 모양의 두 번째 정지 장치이고, 쓰는 도구는 아직 없습니다. 자세한 내용은 6절에 있습니다.
- 운영 DB에서 이 도구를 실행해 본 적이 없습니다. 운영 환경이 아직 한 번도 뜨지 않았고, 시험은 로컬 PostgreSQL에서만 했습니다.

## 3. 실행 전에 정해 둘 것

- 누가 정지를 지시하고 누가 실행하는지는 운영 담당이 정합니다. 이 문서는 승인자 규칙을 정하지 않습니다.
- 소유자 역할 DSN을 쓸지, 이 표에만 쓰는 전용 DB 역할을 따로 둘지도 운영 담당이 결정합니다. 지금 도구는 기존 소유자 역할 DSN을 씁니다. 전용 역할을 두기로 하면 새 migration으로 그 역할에만 INSERT를 줍니다. `app` 역할에는 주지 않습니다.
- 도구는 배포 이미지에 들어 있지 않습니다. 레포를 내려받아 `uv sync --frozen`으로 환경을 만든 기기에서 실행하고, 그 기기에서 데이터베이스에 닿는 경로(예: Cloud SQL 프록시)가 열려 있어야 합니다. 사고 중에 이 준비를 처음 하지 않도록, 운영 환경을 처음 띄울 때 한 번 실행해 보는 것을 권합니다. 이미지에 넣으려면 `deploy/api/Dockerfile`의 `COPY` 목록을 고쳐야 하는데, 이번 변경에서는 하지 않았습니다.
- `app` 역할은 이 표를 읽을 수만 있고 쓸 수 없습니다. 도구를 `app` 연결로 실행하면 `permission_denied`로 끝나고 아무것도 쓰이지 않습니다.

## 4. 절차

### 4.1 연결 정보 준비

환경 변수 `STOREOS_SERVICE_DSN`에 소유자 역할 DSN을 넣습니다. 없으면 `STOREOS_MIGRATION_DSN`을 씁니다. DSN은 화면, 티켓, 채팅에 붙이지 않습니다. 도구도 DSN을 출력하지 않습니다.

### 4.2 점검 실행 (기본, 쓰지 않음)

```
uv run python scripts/ops/emergency_stop.py \
  --tenant-id <회사 UUID> \
  --reason-ref incident:<사고 번호> \
  --created-by ops:<실행자 ID> \
  --all
```

정지 방식은 아래 셋 중 정확히 하나를 고릅니다.

| 옵션 | 의미 |
|---|---|
| `--forbid <이름>` | 도구 이름 또는 capability 이름을 금지 목록에 추가합니다. 여러 번 쓸 수 있습니다. |
| `--all` | 금지 목록에 `*`를 추가해 그 회사의 모든 승인된 발송을 막습니다. |
| `--release` | 금지 목록을 빈 목록으로 바꾸는 행을 씁니다. 8절을 먼저 읽습니다. |

`--reason-ref`는 공백 없는 참조 문자열이어야 합니다. 사고 번호나 티켓 번호를 씁니다. 개인정보나 사고 내용을 직접 적지 않습니다.

출력(JSON)에서 다음을 확인합니다.

- `tenant.name`이 정지하려는 회사가 맞는지 확인합니다. UUID를 잘못 입력하면 다른 회사의 이름이 나옵니다.
- `current`는 지금 적용 중인 epoch와 금지 목록입니다.
- `planned`는 쓰게 될 행입니다. 금지 목록은 지금 목록에 이번 요청을 합친 결과입니다. 읽는 쪽이 가장 최근 행 하나만 보기 때문에, 도구가 앞선 금지 항목을 지우지 않도록 합칩니다.
- `impact.unsent_approved_steps`는 이 회사에서 아직 나가지 않은 승인된 단계의 수입니다. 정지하면 이 단계들이 막힙니다.
- `status`가 `planned`면 쓸 행이 있다는 뜻이고, `no_change`면 이미 같은 금지 목록이라 쓸 것이 없다는 뜻입니다.

점검 실행은 데이터베이스 트랜잭션을 읽기 전용으로 열고 끝에서 되돌립니다. 몇 번을 실행해도 아무것도 바뀌지 않습니다.

### 4.3 실행

점검 결과가 맞으면 같은 명령에 `--apply`를 붙입니다.

```
uv run python scripts/ops/emergency_stop.py \
  --tenant-id <회사 UUID> \
  --reason-ref incident:<사고 번호> \
  --created-by ops:<실행자 ID> \
  --all --apply
```

성공하면 `status`가 `written`이고, `written.epoch`와 `written.forbidden_actions`에 실제로 저장된 값이 나옵니다. 종료 코드는 0입니다.

### 4.4 확인

운영 DB에서 가장 최근 행을 조회합니다.

```sql
SELECT revocation_epoch, forbidden_actions, reason_ref, created_by, created_at
FROM delegation_policy_revocations
WHERE tenant_id = '<회사 UUID>'
ORDER BY revocation_epoch DESC
LIMIT 1;
```

그 회사의 승인된 발송이 막혔는지는 outbox에서 확인합니다. 정지 이전에 승인된 항목은 다음 발송 시도에서 `dead_letter`가 됩니다.

## 5. 오류와 종료 코드

종료 코드 2는 아무것도 쓰지 않았다는 뜻입니다. 출력에 `error` 값이 들어 있습니다.

| `error` | 의미와 조치 |
|---|---|
| `dsn_required` | `STOREOS_SERVICE_DSN`과 `STOREOS_MIGRATION_DSN`이 모두 비어 있습니다. |
| `connection_failed` | 데이터베이스에 연결하지 못했습니다. 도구는 DSN이나 주소를 출력하지 않습니다. |
| `tenant_not_found` | 그 UUID의 회사가 없습니다. UUID를 다시 확인합니다. |
| `permission_denied` | 이 연결의 역할이 표에 쓸 권한이 없습니다. 소유자 역할 DSN으로 실행합니다. |
| `epoch_conflict` | 계획을 읽은 뒤 다른 운영자가 먼저 행을 썼습니다. 점검 실행부터 다시 합니다. 표가 같은 회사의 epoch를 1씩 올리도록 강제하므로 덮어쓰지 않습니다. |
| `failed` | 그 밖의 오류입니다. `kind`에 예외 종류만 나옵니다. |

입력 형식이 틀리면(UUID 형식, 공백 있는 참조 문자열, 정지 방식 0개 또는 2개 이상) 사용법과 함께 종료 코드 2로 끝납니다.

## 6. 두 번째 정지 장치: `effect_kill_switch`

`tenant_policies.effect_kill_switch`가 참이면 발송 경로가 `aggregate_effect_kill_switch`로 막습니다. 이 값은 epoch와 무관하게 그 회사의 승인된 발송 실행을 모두 막습니다. 쓰는 도구는 없고, 시험(`test/security/test_dispatch_revoked_membership.py`)이 관리자 연결로 아래 문장을 실행해 막힘을 확인합니다.

```sql
UPDATE tenant_policies SET effect_kill_switch = true WHERE tenant_id = '<회사 UUID>';
```

이 문장은 이 절차의 도구로 실행하거나 확인하지 않았습니다. 이 장치를 도구에 넣을지는 후속 결정입니다.

## 7. 코드 쪽 보장

- `src` 안에는 이 표에 INSERT, UPDATE, DELETE, TRUNCATE를 쓰는 코드가 없습니다. `scripts` 안에서 이 표에 쓰는 파일은 이 도구 하나입니다. `test/harness/test_revocation_table_has_a_single_writer.py`가 확인합니다.
- 표는 행 추가만 가능합니다. 수정과 삭제는 트리거가 막습니다. 해제도 새 행을 추가하는 방식입니다.
- 도구가 쓴 행이 승인된 발송을 막는지는 `test/security/test_emergency_stop_pg.py`가 실제 PostgreSQL에서 확인합니다.

## 8. 해제

`--release`는 금지 목록이 빈 새 epoch 행을 씁니다. 이후 새로 승인되는 발송은 정상으로 나갑니다.

해제해도 정지 이전에 승인된 발송은 되살아나지 않습니다. 그 발송이 얼려 둔 epoch는 현재 epoch와 다르므로 계속 `aggregate_safety_revocation_drift`로 막힙니다. 필요하면 해제 뒤에 승인을 새로 받아야 합니다.

금지 목록이 이미 비어 있으면 `--release`는 `no_change`로 끝나고 행을 쓰지 않습니다.
