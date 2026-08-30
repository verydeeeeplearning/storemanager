# 결정 카탈로그 스키마

`assets/catalog/<능력>.yaml` 한 개가 논리 능력 하나의 결정을 담는다.
**카탈로그는 제안기다.** 사용자의 선택이 항상 이긴다.

```yaml
id: datastore.relational          # capability-vocab.md의 어휘와 일치
applies_when: "§5에 datastore.relational이 있을 때"

questions:                        # 이 결정 직전에만 묻는다 (lazy elicitation)
  - key: rpo
    ask: "RPO(허용 데이터 손실)는?"
    options:
      - { value: 24h, label: "24시간", note: "권장 — 일 1회 백업. B2B SaaS 초기에 가장 흔함" }
      - { value: 1h,  label: "1시간",  note: "PITR 필요. 비용 +$30/월 수준" }
      - { value: 0,   label: "0",      note: "동기 복제. 비용 약 2배 + 쓰기 지연 증가" }

options:
  - id: cloud-managed-rdbms
    label: 관리형 관계형 DB
    targets: [aws, gcp, azure, ncp]      # 이 클라우드에서만 가능. any = 무관
    runtime: [managed, kubernetes]       # 어느 런타임에서든 붙일 수 있는가
    fits:                                # 요구·제약과 대조해 점수를 낸다
      ops_capacity: [low, mid, high]
      budget: [mid, high]
      ha: high
    excluded_when:                       # 하나라도 참이면 후보에서 제외
      - "constraints.data_residency == onprem"
    warns:                               # 실전에서 밟힌 함정. harvest가 여기 쌓는다
      - "SA/IAM 바인딩 전파 지연 — 생성 직후 권한 부여 시 수 초 대기 필요"
    version_lock:                        # build가 이 밖의 버전을 쓰지 못한다
      engine: "PostgreSQL 16.x"
    forward_constraints:                 # ★ 지금 심고 나중에 터지는 것
      - set_now: { deletion_protection: true }
        breaks_later: []
        reason: "teardown 시 명시적 해제를 강제해 실수 삭제를 막는다"
    reversal_cost: red                   # red 재구축급 / yellow 부분재작성 / green 설정교체
    cost_hint: "소형 HA 기준 월 $45~70"

  - id: k8s-operator-rdbms
    label: 클러스터 내 오퍼레이터
    targets: [any]
    runtime: [kubernetes]
    fits: { ops_capacity: [high], budget: [low] }
    warns:
      - "백업·업그레이드·장애 복구 책임이 전부 팀으로 넘어온다"
      - "스토리지 클래스와 PVC 확장 정책에 의존한다"
    reversal_cost: red

default: org_standard ?? highest_fit     # 조직 표준이 있으면 그것, 없으면 최고 점수
rationale_template: >-
  {selected}를 채택하고 {rejected}를 쓰지 않는다.
  근거: {reasons}
```

## 필드 규칙

| 필드 | 필수 | 역할 |
|---|:--:|---|
| `targets` | ✅ | `constraints.cloud`로 1차 필터. `any`는 무관 |
| `runtime` | ✅ | `target.runtime`으로 2차 필터 |
| `fits` | ✅ | 요구·제약과 대조해 점수. 배열이면 그중 하나만 맞아도 됨 |
| `excluded_when` | | 참이면 **후보에서 제거**. 경고가 아니라 배제다 |
| `warns` | | 배제하지 않는다. 선택 시 **한 번만** 알린다 |
| `version_lock` | | build가 반드시 지킨다. 없으면 build가 최신 안정판을 쓰되 spec에 기록 |
| `forward_constraints` | | **가장 중요.** `breaks_later`에 적힌 능력이 §5에 T2·T3로라도 있으면 `set_now`를 지금 적용 |
| `reversal_cost` | ✅ | spec §6에 🔴🟡🟢으로 표시 |
| `cost_hint` | | §8 추정의 근거. 정확한 값이 아니라 자릿수를 맞추는 용도 |

## `forward_constraints` 판정 절차

1. 이 능력의 옵션을 고른다
2. 그 옵션의 `forward_constraints[].breaks_later`를 읽는다
3. **거기 적힌 능력이 §5에 있으면 — 티어가 T2·T3여도 —** `set_now` 값을 지금 적용한다
4. 적용한 사실을 spec §6 해당 결정에 한 줄로 남긴다

이 판정을 건너뛰면 지금은 잘 돌고 두세 단계 뒤에 깨진다. 그때는 원인을 찾기 어렵다.

## 카탈로그에 없는 선택을 사용자가 했을 때

1. 그대로 받는다
2. spec §6에 `[UNVERIFIED]`를 붙인다
3. build는 템플릿이 없으므로 **최소 골격만 렌더하고 나머지는 TODO로 남긴다**
4. 실제로 동작하면 harvest가 카탈로그에 새 옵션으로 승격 후보로 올린다

## lint (CI에서 돌린다)

- `id`가 `capability-vocab.md`에 있는가
- 모든 옵션에 `targets`·`runtime`·`fits`·`reversal_cost`가 있는가
- `forward_constraints[].breaks_later`의 능력 이름이 어휘에 있는가
- `excluded_when` 표현식이 `requirements`/`constraints`의 실제 키를 참조하는가
- 같은 `id`의 옵션 중 모든 조합에서 후보가 0이 되는 경우가 있는가 (막다른 길)
