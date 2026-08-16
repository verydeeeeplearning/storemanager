# kubernetes / exposure — 노출·라우팅 템플릿

`network.ingress`를 렌더할 때 쓴다.

---

## meta

```yaml
module: k8s-exposure
capability: [network.ingress]
option: [gateway-api, legacy-ingress]
targets: [any]
runtime: [kubernetes]
inputs:
  - { from: "§5 network.ingress", as: ingress }
  - { from: "§6 network.ingress 결정", as: option }
  - { from: "§6 delivery.deploy 결정", as: deploy_strategy }
outputs: [k8s/base/service.yaml, k8s/base/route.yaml, k8s/base/healthcheck.yaml]
forward_constraints_handled: [health_check_path, weighted_routing]
```

---

## 1. Service

```yaml
apiVersion: v1
kind: Service
metadata:
  name: {{ service_name }}
  namespace: {{ namespace }}
spec:
  type: ClusterIP
  selector: { app: {{ service_name }} }
  ports:
    - port: 80
      targetPort: {{ container_port }}
```

배포 전략이 `bluegreen`·`canary`면 **미리보기 서비스를 함께 만든다.**

```yaml
metadata:
  name: {{ service_name }}-preview
```

**이 미리보기 서비스를 절대 삭제하지 않는다.** 지우면 롤아웃이 비정상 상태로 고착된다.

---

## 2. 게이트웨이 기반 노출

```yaml
# Gateway
spec:
  gatewayClassName: {{ platform_gateway_class }}
  listeners:
    - name: http
      port: 80
      protocol: HTTP
---
# Route
spec:
  parentRefs: [{ name: {{ gateway_name }} }]
  rules:
    - backendRefs:
        - { name: {{ service_name }}, port: 80, weight: 100 }
        # canary/bluegreen이면 preview 백엔드를 weight 0으로 함께 선언한다
```

### 반드시 함께 만드는 것 — 헬스체크 정책

```yaml
# 플랫폼별 HealthCheckPolicy 계열 리소스
spec:
  targetRef: { kind: Service, name: {{ service_name }} }
  config:
    httpHealthCheck:
      requestPath: {{ health_path }}      # ★ 앱의 실제 헬스 경로
      port: {{ container_port }}
```

**이걸 빼면 플랫폼이 루트(`/`)로 헬스체크를 한다.** 앱이 루트에서 200을 주지 않으면
정상 워크로드가 전부 비정상으로 잡히고 "정상 업스트림 없음" 오류가 난다.
증상이 앱 문제처럼 보여서 원인을 찾는 데 오래 걸린다.

### 사전 조건 — 렌더 전에 확인

| 확인 | 없으면 |
|---|---|
| 게이트웨이 기능이 클러스터에 활성화되어 있는가 | 게이트웨이 클래스가 없어 리소스가 생성되지 않는다. **CRD를 수동 설치해도 안 된다** — 클러스터 설정 변경이 필요하다 |
| 프록시 전용 서브넷이 있는가 | 외부 주소가 영원히 할당되지 않는다 |
| 서브넷 대역이 기존 대역과 겹치지 않는가 | 생성이 거부된다 |

`spec.md §6`의 `compute.service` 결정에서 `gateway_api: enabled`가 `forward_constraints`로
확정되어 있어야 한다. 없으면 **렌더를 멈추고** 클러스터 설정 변경이 선행되어야 함을 보고한다.

---

## 3. 전통적 인그레스

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  annotations: {}      # 컨트롤러별 어노테이션은 모듈 notes에 기록
spec:
  ingressClassName: {{ class }}
  rules:
    - http:
        paths:
          - path: /
            pathType: Prefix
            backend:
              service: { name: {{ service_name }}, port: { number: 80 } }
```

가중치 분배가 필요하면 이 옵션을 쓰지 않는다. `spec.md §6`에서 이미 걸러졌어야 한다.

---

## 4. TLS·도메인

- 관리형 인증서를 기본으로 쓴다. 수동 인증서는 갱신을 사람이 책임지게 되므로 피한다
- 도메인 소유권 검증과 DNS 위임은 **`manual` 변경 유형**이다. 자동화하지 않고 절차서로 낸다
- 인증서 발급까지 수 분~수십 분이 걸린다. 검증 단계에서 대기 시간을 안내한다

---

## 5. 렌더 후 확인 항목 (verify로 넘긴다)

- [ ] 외부 주소가 할당되었는가
- [ ] 헬스체크 경로가 앱의 실제 경로와 일치하는가
- [ ] `/` 대신 지정한 경로로 검사하고 있는가
- [ ] 배포 전략이 가중치를 요구한다면 백엔드가 둘 다 선언되어 있는가
- [ ] 미리보기 서비스가 존재하는가 (blue/green·canary일 때)
