# 프로바이더 모듈 — 작성 계약

`infra-build`는 **여기 있는 템플릿만 조합한다.** 없는 리소스 타입·속성을 지어내지 않는다.
LLM이 그럴듯한 속성을 만들어내는 것을 막는 유일한 장치다.

```
modules/
├── kubernetes/     런타임 무관 워크로드 (어느 클라우드에서도 동일)
│   ├── workload.md
│   └── exposure.md
├── terraform/      클라우드 리소스 작성 규약
│   └── conventions.md
└── <cloud>/        클라우드별 모듈 (v0에는 없음 — 아래 §3)
```

## 1. 모듈 하나의 구성

```
modules/<scope>/<module-name>/
├── meta.yaml        어떤 결정 옵션에 대응하는가
├── template.*       실제 템플릿
└── notes.md         알려진 함정 (harvest가 여기 쌓는다)
```

`meta.yaml`:
```yaml
module: gke-standard
capability: compute.service
option: managed-k8s          # 카탈로그의 option.id와 일치해야 한다
targets: [gcp]
runtime: [kubernetes]
inputs:                      # spec.md에서 읽는 값
  - { from: "§5 compute.service.name", as: service_name }
  - { from: "§8 capacity.allocatable", as: node_sizing }
outputs:
  - infra/main.tf
  - k8s/base/deployment.yaml
version_lock:
  k8s: "1.3x"
forward_constraints_handled:  # 이 모듈이 실제로 반영하는 것
  - gateway_api
  - workload_identity
```

## 2. 규칙

- **`option.id`가 카탈로그와 정확히 일치해야 한다.** lint가 이 매칭을 검사한다.
- **입력은 `spec.md`의 섹션 참조로만 받는다.** 모듈이 사용자에게 직접 묻지 않는다.
- **`forward_constraints_handled`에 적힌 것만 반영된 것으로 간주한다.**
  카탈로그가 요구하는데 모듈이 처리하지 않으면 lint가 잡는다.
- **환경별 차이는 오버레이로 표현한다.** 템플릿 안에 `if env == prod`를 넣지 않는다.
- **하드코딩된 이름·리전·계정을 넣지 않는다.** 전부 변수.

## 3. v0 범위 — 정직하게

v0에는 `kubernetes/`와 `terraform/conventions.md`만 있다. 클라우드별 모듈은 없다.

**클라우드 리소스는 `terraform/conventions.md`의 규약을 따라 그때그때 작성하되,
작성한 결과를 `.infra/render-manifest.json`에 기록하고 harvest가 모듈로 승격시킨다.**

이건 타협이다. 3개 클라우드 × 12개 능력 = 36세트를 미리 만드는 건 유지가 불가능하고,
실제로 쓰인 조합만 모듈로 굳히는 편이 낫다. 다만 그 사이에는 **`[UNVERIFIED]` 취급**을 하고
`# TODO` 주석을 남긴다 — 검증된 것처럼 보이게 하지 않는다.

승격 기준: 같은 조합이 **2회 이상** 렌더되고 `infra-verify`의 plan·정책을 통과했을 때.

## 4. 모듈이 없을 때의 렌더

1. 리소스 골격과 필수 속성만 만든다
2. 확실하지 않은 속성은 **아예 쓰지 않는다**
3. `# TODO(UNVERIFIED): 카탈로그·모듈에 없는 조합입니다. 값을 확인하세요`
4. 마무리 보고에 "검증되지 않은 렌더 N건"으로 표시한다
