```json
{
  "id": "HB-95-mission-control",
  "title": "(부록) Mission Control: self-hosted LangSmith day-2 운영",
  "status": "stub",
  "depth_tier": "appendix",
  "part": "PART-10",
  "chapter": "CH-95",
  "topic_tags": [
    "deployment_fleet"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/mission-control-operating-self-hosted-langsmith-on-kubernetes/article.md",
      "url": "https://www.langchain.com/blog/mission-control-operating-self-hosted-langsmith-on-kubernetes",
      "title": "mission-control-operating-self-hosted-langsmith-on-kubernetes",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# (부록) Mission Control: self-hosted LangSmith day-2 운영

self-hosted LangSmith를 Kubernetes 위에 올리면 인프라·네트워크 경계·보안 정책·배포 토폴로지에 대한 통제권을 손에 넣는다. 그러나 그 통제권은 곧 "운영할 것이 늘어남"을 뜻한다 [src: mission-control-operating-self-hosted-langsmith-on-kubernetes]. 이 부록은 LangSmith를 직접 호스팅하는 팀이 day-2 운영(배포 이후의 일상적 관리·진단·업그레이드)을 어떻게 한곳으로 모으는지를, Mission Control이라는 in-cluster 운영 애플리케이션을 패턴 증거로 삼아 설명한다. 우리 제품(내 가게 매니저)의 관점에서 보면, 이는 "에이전트 커널을 어디에 배포하느냐"보다 "관측·트레이싱 백엔드를 자가 호스팅할 때 운영 부담을 어떻게 통제하느냐"의 문제다. 정확한 Helm 차트 키·CLI 플래그·API 시그니처는 이 블로그 범위 밖이므로, 그런 항목은 공식 docs 캐싱이 필요(discovery-only)함을 명시한다.

## 핵심 개념 (Mental Model)

self-hosted LangSmith 운영의 기본 모델은 "Kubernetes에 가깝게 머무는" 여러 도구의 조합이다: Helm 배포와 `values.yaml`, `kubectl logs`/`describe`/이벤트 점검, 관측 대시보드와 모니터링 스택, 그리고 진단·지원용 내부 스크립트 [src: mission-control-operating-self-hosted-langsmith-on-kubernetes]. 이 모델은 동작하지만, 운영자가 배포 상태에 관한 기본적인 질문 하나에 답하거나 한 건의 이슈를 트러블슈팅하기 위해 Helm·kubectl·대시보드·로그·스크립트·문서 사이를 끊임없이 오가야 하는 **context switching** 비용을 만든다 [src: mission-control-operating-self-hosted-langsmith-on-kubernetes].

Mission Control의 멘탈 모델은 이 비용을 줄이기 위한 "운영 레이어(operational layer)"다. 핵심 설계 명제는 세 가지다.

1. **추상화가 아니라 덧입힘이다.** Mission Control은 Kubernetes primitive(Helm, pod, service, namespace, log, event)를 직접 사용하고, 그 위에 LangSmith 배포를 이해하는 운영 레이어를 얹는다 [src: mission-control-operating-self-hosted-langsmith-on-kubernetes]. 운영자는 여전히 같은 리소스를 다루되, LangSmith 맥락에서 더 쉽게 점검·조치한다.

2. **경계 안에 머문다(in-cluster).** 클러스터 안에서 실행되고 로컬로 접근하며, ingress 없음·외부 control plane 없음·추가 데이터베이스 요구 없음을 표방한다 [src: mission-control-operating-self-hosted-langsmith-on-kubernetes]. 이는 private·regulated·air-gapped 환경을 1급 시민으로 본다는 뜻이다.

3. **라이브 운영 뷰를 유지한다.** 클러스터의 운영 상태를 살아 있는 형태로 유지해, 팀이 여러 도구에 흩어진 상태를 수동으로 상관(correlate)하는 시간을 줄인다 [src: mission-control-operating-self-hosted-langsmith-on-kubernetes].

요컨대 멘탈 모델은 "단일 인터페이스에서 health 검토 → pending/failed 배포 점검 → namespace 별 CPU/메모리 확인 → 승격(promotion) 전 release 검증"이라는 가장 흔한 운영 루프를 닫는 것이다 [src: mission-control-operating-self-hosted-langsmith-on-kubernetes]. day-2 운영의 정본 메커니즘(durable execution/checkpoint, eval, 메모리 정책)은 각각 CH-11, Part 8, Part 5가 다루며, 이 부록은 그 백엔드를 **운영**하는 표면에 한정한다.

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TB
  subgraph K8s["Kubernetes Cluster (보안 경계 내부)"]
    subgraph MC["Mission Control (in-cluster, no ingress)"]
      QS["Quick Start / Quick Features"]
      CFG["Config Mgmt (양방향 values 편집기)"]
      PF["Preflight Checks"]
      HEALTH["Health & Observability"]
      REL["Release Management"]
      ASSIST["Operator Assistant (Chat LangChain)"]
      ALERT["Alerts & Signals (audit trail)"]
      EXTRA["Search · DB tools · Diagnostics bundle"]
    end
    subgraph LS["self-hosted LangSmith workloads"]
      PODS["pods / services / namespaces"]
      DEPS["Redis · PostgreSQL · ClickHouse"]
    end
  end
  OP["운영자 (로컬 접근)"] --> MC
  MC -- "K8s primitives 직접 사용" --> PODS
  MC -- "connectivity preflight / 큐레이션 스크립트" --> DEPS
  ASSIST -. "outbound secret scrub 후" .-> CHAT["Chat LangChain (문서/known issues)"]
```

다이어그램의 핵심은 경계선이다. 운영자는 ingress 없이 로컬로 접근하고, Mission Control은 클러스터 내부에서 LangSmith 워크로드와 외부 데이터베이스를 다루되, operator assistant가 클러스터 밖으로 데이터를 보내기 전에 outbound secret을 scrub한다는 점이 단일 신뢰 경계를 보존한다 [src: mission-control-operating-self-hosted-langsmith-on-kubernetes].

## 코드 워크스루 (annotated)

Mission Control은 UI 중심 in-cluster 앱이므로 이 블로그는 코드/명령 시그니처를 제공하지 않는다. 따라서 아래는 **개념적 의사 흐름**이며, 실제 명령·차트 키는 공식 docs 캐싱이 필요(discovery-only)하다. 운영 루프의 형태만 코드로 형상화한다.

```text
# 개념적 day-2 운영 루프 (의사코드, 실제 CLI 아님)
01  onboard:
02      features = select(ingress, gateway_api, deployments, insights, agent_tooling)
03      values = generate_minimum_values(features)      # 손으로 YAML 편집 대신 생성
04
05  configure:
06      base = pull_upstream_values_from_github()        # air-gapped면 file_upload()
07      proposed = edit(base, mode="simple|advanced")
08      mask(proposed, ["fernet_key", "salt", "token"])  # 민감값 마스킹
09      show_diff(current, proposed, secret_aware=True)  # 적용 전 안전 diff
10
11  preflight:
12      assert node_capacity_ok() and k8s_version_compatible()
13      assert dns_resolves() and storage_class_available()
14      assert namespace_quota_ok()                      # 실패 지점을 배포 전에 차단
15
16  deploy_and_observe:
17      release = helm_apply(proposed)                   # 버전 인지 배포
18      watch(pod_cpu_mem, service_readiness, logs, pvc_pressure)
19
20  on_incident:
21      bundle = collect(logs, cluster_metadata, describe, timelines)
22      export(bundle)                                   # 단일 아티팩트로 패키징
```

이 흐름에서 주목할 설계점은 "적용 전 검증을 앞당기는 것(shift-left)"이다. 구성 변경은 적용 전에 secret-aware diff로 미리 보고, 배포 실패의 흔한 원인(node capacity, k8s 버전, DNS, storage class, namespace quota)은 preflight로 배포 이전에 잡아 rollback·디버깅 사이클을 줄인다 [src: mission-control-operating-self-hosted-langsmith-on-kubernetes]. 03행의 "최소 values 생성"과 09행의 "secret-aware diff"는 각각 onboarding 마찰과 구성 실수를 줄이는 두 축이다 [src: mission-control-operating-self-hosted-langsmith-on-kubernetes]. 21행의 진단 bundle은 pod logs(여러 namespace)·cluster metadata snapshot·`kubectl describe` 출력·배포/이벤트 타임라인을 하나의 다운로드 가능한 아티팩트로 묶어 인시던트 중 수동 수집 작업을 줄인다 [src: mission-control-operating-self-hosted-langsmith-on-kubernetes]. 정확한 명령·플래그는 discovery-only다.

## 결정 표 · Use-When / Avoid-When

| 상황 | 권고 | 근거 |
|------|------|------|
| LangSmith를 private·regulated·air-gapped에서 self-host | Mission Control류 in-cluster 운영 레이어 도입 | ingress·외부 control plane·추가 DB 없이 경계 안에 머묾 [src: mission-control-operating-self-hosted-langsmith-on-kubernetes] |
| 운영이 Helm/kubectl/대시보드/스크립트로 흩어져 context switching이 큼 | 단일 인터페이스로 health·배포·release 루프 통합 | 상태를 수동 상관하는 시간 절감이 목적 [src: mission-control-operating-self-hosted-langsmith-on-kubernetes] |
| 배포 실패가 반복(노드 용량·버전·DNS·스토리지·쿼터) | Preflight를 표준 게이트로 | 실패 지점을 배포 전에 차단 [src: mission-control-operating-self-hosted-langsmith-on-kubernetes] |
| 운영자에게 DB 무제한 접근을 주기 어려움(managed DB 등) | 큐레이션된 DB 도구·connectivity preflight·CSV export | 무제한 접근 없이 감사 가능한 워크플로 [src: mission-control-operating-self-hosted-langsmith-on-kubernetes] |
| LangChain Cloud/managed로 충분하고 self-host 필요 없음 | Avoid — in-cluster 운영 레이어는 과잉 | 운영 레이어의 가치는 self-host 운영 부담에서 나옴 [src: mission-control-operating-self-hosted-langsmith-on-kubernetes] |
| 에이전트 런타임 메커니즘(checkpoint/durable exec) 설계 | Avoid — 여기 아님, CH-11 참조 | 본 부록은 백엔드 운영 표면에 한정 |
| eval·promotion 게이트 로직 자체 | Avoid — Part 8 참조 | 메커니즘 정본은 Part 8 |

## Failure Modes & Troubleshooting

self-hosted LangSmith day-2에서 반복적으로 나타나는 실패 양상과, 블로그가 시사하는 완화 패턴을 정리한다.

- **배포 실패가 "사후"에 드러남.** 노드 스케줄링 제약, k8s 버전 비호환, DNS 미해결, storage class 부재, namespace 쿼터 초과가 배포 후에야 보인다. 완화: 이들을 preflight 항목으로 표준화해 배포 전에 차단한다 [src: mission-control-operating-self-hosted-langsmith-on-kubernetes].
- **구성 drift와 위험한 적용.** 환경별 values를 손으로 편집하다 secret을 노출하거나 무엇이 바뀌는지 모른 채 apply한다. 완화: upstream values를 GitHub에서 끌어오고(air-gapped는 업로드), Fernet key·salt·token을 마스킹하며, 적용 전 secret-aware diff를 본다 [src: mission-control-operating-self-hosted-langsmith-on-kubernetes].
- **장애 시 책임 레이어 식별 지연.** workload·service·namespace·network path·storage 중 어디가 문제인지 좁히기 어렵다. 완화: pod CPU/메모리, service readiness, 라이브 로그, 서비스 간 network topology, PVC 용량/압력을 한 화면에서 본다 [src: mission-control-operating-self-hosted-langsmith-on-kubernetes].
- **업그레이드 불투명성.** 현재 배포된 버전·버전 간 변경·과거 배포 시도 결과가 흩어져 rollback 경로가 불명확하다. 완화: chart 버전+changelog, 현재 버전, release history, 배포 시도별 다운로드 로그를 release management에서 본다 [src: mission-control-operating-self-hosted-langsmith-on-kubernetes].
- **인시던트 중 수동 수집 과부하.** 로그·메타데이터·describe·타임라인을 손으로 모으느라 escalation이 느려진다. 완화: 단일 진단 bundle로 패키징한다 [src: mission-control-operating-self-hosted-langsmith-on-kubernetes].
- **운영자 질문이 K8s가 아니라 LangSmith-specific.** 설정 동작·문서화 여부·적용 가이드가 docs/지원 티켓/노트에 흩어진다. 완화: in-cluster chat assistant가 Chat LangChain으로 현재 문서·known issues에 정렬된 답을 주되, outbound secret을 scrub하고 대화 이력을 인스턴스별로 scope한다 [src: mission-control-operating-self-hosted-langsmith-on-kubernetes].

운영 이벤트(workload degradation, node pressure, HPA scaling constraint, resource exhaustion)는 rule-based alert로 잡히고 persistent audit trail로 남아, 무엇이 언제 일어났는지에 대한 공유 기록이 된다 [src: mission-control-operating-self-hosted-langsmith-on-kubernetes].

## Worked Example

상황: 한 플랫폼 팀이 air-gapped 클러스터에서 self-hosted LangSmith를 운영하며, 다음 마이너 버전으로 업그레이드하려 한다. 직접 DB 접근은 보안상 금지되어 있다.

1. **구성 준비(air-gapped).** GitHub에서 upstream `values.yaml`을 직접 끌어올 수 없으므로 파일 업로드 경로를 사용하고, Advanced 모드에서 환경별 값을 편집한다. Fernet key·salt·token은 마스킹된 채로 다뤄진다 [src: mission-control-operating-self-hosted-langsmith-on-kubernetes].
2. **적용 전 diff.** 현재 vs 제안 구성을 secret-aware diff로 확인해, 의도치 않은 변경이나 노출이 없는지 검토한다 [src: mission-control-operating-self-hosted-langsmith-on-kubernetes].
3. **Preflight.** 노드 용량·k8s 버전 호환·DNS·storage class·namespace 쿼터를 검증한다. 버전 비호환이 잡히면 여기서 멈추고 차트 버전을 재선택한다 [src: mission-control-operating-self-hosted-langsmith-on-kubernetes].
4. **Release 검증.** release management에서 가용 chart 버전과 changelog, 현재 버전, release history, 과거 배포 시도 로그를 보고 승격 여부를 판단한다 [src: mission-control-operating-self-hosted-langsmith-on-kubernetes].
5. **DB 사전 점검(무제한 접근 없이).** Redis·PostgreSQL·ClickHouse에 대해 auto-discovery와 connectivity preflight를 돌리고, 필요한 쿼리는 큐레이션된 support script로 수행하며 결과를 CSV로 export한다 [src: mission-control-operating-self-hosted-langsmith-on-kubernetes].
6. **배포 후 관측.** Health 뷰에서 pod CPU/메모리, service readiness, 라이브 로그, PVC 압력을 본다. "지금 LangSmith가 건강한가, 아니라면 어디가 실패인가"에 빠르게 답한다 [src: mission-control-operating-self-hosted-langsmith-on-kubernetes].
7. **이상 시 대응.** alert(예: HPA scaling constraint)가 audit trail에 남고, 필요 시 진단 bundle을 생성해 escalation에 첨부한다 [src: mission-control-operating-self-hosted-langsmith-on-kubernetes].

이 루프 전체가 클러스터 내부, 기존 보안 경계 안에서 끝난다는 점이 air-gapped/regulated 팀에게 핵심 가치다 [src: mission-control-operating-self-hosted-langsmith-on-kubernetes]. 위 단계의 정확한 명령·차트 키·스크립트 이름은 공식 docs 캐싱이 필요(discovery-only)하다.

## 근거 (Sources)
- [src: mission-control-operating-self-hosted-langsmith-on-kubernetes]
