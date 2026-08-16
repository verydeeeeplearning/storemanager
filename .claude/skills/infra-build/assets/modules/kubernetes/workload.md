# kubernetes / workload — 워크로드 템플릿

`compute.service` · `compute.worker` · `compute.job`을 렌더할 때 쓴다.
클라우드와 무관하게 동일하다.

---

## meta

```yaml
module: k8s-workload
capability: [compute.service, compute.worker, compute.job]
option: any
targets: [any]
runtime: [kubernetes]
inputs:
  - { from: "§5 compute.*", as: workload }
  - { from: "§3 요구사항", as: requirements }
  - { from: "§6 delivery.deploy 결정", as: deploy_strategy }
  - { from: "§8 용량 원장", as: capacity }
outputs: [k8s/base/*.yaml, k8s/overlays/*/]
forward_constraints_handled: [node_selector_key, preview_service, resource_requests]
```

---

## 1. 공통 골격 (`compute.service`)

```yaml
apiVersion: apps/v1
kind: Deployment            # 배포 전략이 blue/green·canary면 롤아웃 CRD로 대체
metadata:
  name: {{ service_name }}
  namespace: {{ namespace }}
spec:
  replicas: {{ replicas }}                 # dev 1 / prod는 §3 기준
  selector:
    matchLabels: { app: {{ service_name }} }
  template:
    metadata:
      labels: { app: {{ service_name }} }
    spec:
      nodeSelector:
        {{ platform_nodepool_label_key }}: {{ nodepool }}   # ★ §2 참조
      containers:
        - name: app
          image: {{ registry }}/{{ image }}:{{ tag }}
          ports: [{ containerPort: {{ port }} }]
          envFrom:
            - configMapRef: { name: {{ service_name }}-config }
          env:
            - name: {{ secret_env }}
              valueFrom:
                secretKeyRef: { name: {{ secret_name }}, key: {{ secret_key }} }
          resources:
            requests: { cpu: {{ cpu_request }}, memory: {{ mem_request }} }
            limits:   { memory: {{ mem_limit }} }            # ★ §3 참조
          readinessProbe:
            httpGet: { path: {{ health_path }}, port: {{ port }} }
          livenessProbe:
            httpGet: { path: {{ health_path }}, port: {{ port }} }
      terminationGracePeriodSeconds: 30
```

---

## 2. nodeSelector 키 — 가장 자주 틀리는 곳

**플랫폼이 자동으로 부여하는 노드풀 라벨 키를 그대로 쓴다.** `role`·`workload`·`tier` 같은
임의 키를 쓰면 노드에 그 라벨이 없어 **파드가 영구 대기 상태**가 되고, 원인을 찾기 어렵다.

- 노드풀 생성 시 커스텀 라벨을 추가하지 않는다
- 프로젝트의 **모든** 매니페스트가 같은 키를 쓴다 (워크로드·차트 values·잡·오퍼레이터 전부)
- Helm 차트에 넘길 때도 같은 키를 쓴다. 차트 문서의 예시가 다른 키를 쓰더라도 따라가지 않는다

`spec.md §6`의 `tenancy.isolation` 결정에서 `node_selector_key`가 `forward_constraints`로
확정되므로, 그 값을 그대로 읽어 쓴다.

---

## 3. 리소스 요청·상한

| 항목 | 기본 |
|---|---|
| `requests.cpu` | 실제 필요량. **높게 잡으면 스케줄이 안 되고, 용량 원장이 빨리 마른다** |
| `requests.memory` | 실측 기준 |
| `limits.memory` | 설정한다 (OOM 예측 가능성) |
| `limits.cpu` | **설정하지 않는다** (스로틀링으로 지연이 튄다) |

렌더 전에 `ledger.yaml`의 headroom을 확인한다. **부족하면 렌더하지 않고 infra-spec으로 되돌린다.**

`fixed: true`로 표시된 컴포넌트(관리형 시스템 에이전트)는 조정 대상이 아니다.
플랫폼 컨트롤러가 원래 값으로 되돌리므로 패치 시도 자체를 하지 않는다.

---

## 4. 배포 전략별 리소스 종류

| 전략 | 리소스 | 주의 |
|---|---|---|
| `rolling` | `Deployment` | 기본 |
| `bluegreen` | 롤아웃 CRD + **미리보기 서비스** | 기존 `Deployment`를 **반드시 제거**한다. 남기면 둘 다 배포된다 |
| `canary` | 롤아웃 CRD + 미리보기 서비스 + 가중치 라우팅 | 미리보기 서비스를 지우면 롤아웃이 비정상 상태가 된다 |
| `recreate` | `Deployment` (전략 명시) | 다운타임 발생 |

전략을 전환할 때는 `references/change-types.md`의 `recreate` 절차를 따른다.

---

## 5. `compute.worker`

- `Deployment`이되 서비스·인그레스를 만들지 않는다
- 큐/스트림 소비자이므로 **준비 상태 검사를 HTTP로 하지 않는다** — 앱에 별도 엔드포인트가
  없으면 `exec` 또는 생략
- 복제본 수는 파티션·큐 소비자 수 제약을 따른다

## 6. `compute.job`

```yaml
apiVersion: batch/v1
kind: CronJob
spec:
  schedule: "{{ schedule }}"
  concurrencyPolicy: Forbid        # 멱등하지 않으면 반드시
  successfulJobsHistoryLimit: 3
  failedJobsHistoryLimit: 3
  jobTemplate:
    spec:
      backoffLimit: 2
      template:
        spec:
          restartPolicy: OnFailure
          nodeSelector:
            {{ platform_nodepool_label_key }}: {{ nodepool }}
```

- 스케줄 리소스는 아주 작게 잡는다 (`cpu: 10m` 수준)
- **GitOps 환경에서 새 매니페스트 파일은 컨트롤러가 즉시 인식하지 못한다.** 감지 주기를
  기다리거나 강제 갱신한다. 동기화 명령이 "이미 동기화됨"을 반환해도 새 파일이 반영된 게 아니다

---

## 7. 오버레이

```
k8s/
├── base/                  위 템플릿
└── overlays/
    ├── dev/   replicas 1, 리소스 축소, 삭제 보호 off
    ├── stg/   prod 축소판
    └── prod/  §3 기준
```

**환경 분기를 base 템플릿 안에 넣지 않는다.** 오버레이로만 표현한다.
