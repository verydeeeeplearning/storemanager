# 렌더 계약

`spec.md` → 코드 변환의 규칙과 산출물 형식.

---

## 1. 출력 배치

```
<project>/
├─ infra/
│  ├─ main.tf  variables.tf  outputs.tf  versions.tf
│  ├─ modules/            프로젝트 전용 모듈
│  └─ envs/{dev,stg,prod}/   환경별 변수
├─ k8s/
│  ├─ base/               공통 매니페스트
│  └─ overlays/{dev,stg,prod}/
├─ helm-values/           차트별 values (환경별 접미사)
├─ .github/workflows/     또는 사용 중인 CI 경로
└─ .infra/
   ├─ teardown.md
   └─ render-manifest.json
```

**환경별 오버레이를 처음부터 만든다.** 나중에 나누면 전면 재배치가 된다.

## 2. `render-manifest.json` — 무엇을 무엇으로 만들었는가

증분 렌더와 stale 판정의 근거다.

```json
{
  "spec_version": 3,
  "rendered_at": "2026-08-06",
  "target": { "cloud": "gcp", "runtime": "kubernetes" },
  "tier": "T1",
  "items": [
    {
      "decision": "D-001",
      "capability": "compute.service",
      "option": "managed-k8s",
      "module": "modules/gcp/gke-standard",
      "version_lock": { "k8s": "1.3x" },
      "outputs": ["infra/main.tf", "k8s/base/deployment.yaml"],
      "change_type": "in-place",
      "forward_applied": ["gateway_api=enabled", "workload_identity=enabled"]
    }
  ],
  "open_items": [
    { "spec_ref": "§9", "text": "기존 VPC 재사용 여부", "rendered_default": "신규 VPC 생성" }
  ]
}
```

## 3. `teardown.md` 형식

생성과 동시에 만든다. **역순 삭제 + 고아 리소스 탐지 + 순서 제약**이 핵심이다.

```markdown
# teardown 계획 — <프로젝트>

> 생성 역순. 각 단계의 사전 확인을 건너뛰지 말 것.
> ⚠️ 상위 리소스를 지워도 남는 것들이 있다. §3을 반드시 실행하라.

## 1. 사전 확인
- [ ] 진행 중인 플랫폼 작업이 없는가 (있으면 삭제가 거부된다)
- [ ] 보존해야 할 데이터의 스냅샷을 떴는가
- [ ] 이 환경을 참조하는 다른 시스템이 없는가

## 2. 역순 삭제
| 순서 | 대상 | 명령 | 주의 |
|:--:|---|---|---|
| 1 | 워크로드·GitOps 애플리케이션 | … | 자동 동기화를 먼저 끈다 |
| 2 | 인그레스·인증서 | … | |
| 3 | 컴퓨트(클러스터·서비스) | … | 비동기 삭제. 완료를 기다린다 |
| 4 | 데이터스토어 | … | 삭제 보호를 먼저 해제 |
| 5 | 시크릿 | … | |
| 6 | 권한 바인딩 | … | **서비스 계정 삭제보다 먼저** |
| 7 | 서비스 계정 | … | |
| 8 | 레지스트리·아티팩트 | … | 다른 프로젝트와 공유 여부 확인 |

## 3. 고아 리소스 — 위를 다 지워도 남고 계속 과금된다
| 종류 | 탐지 | 주의 |
|---|---|---|
| 로드밸런서 전달 규칙 | … | |
| 프록시·URL 맵 | … | |
| 예약 IP 주소 | … | |
| 백엔드 서비스 | … | |
| 헬스체크 | … | **리전/글로벌 구분 필요.** 잘못 지정하면 "없음"으로 실패한다 |
| 볼륨·스냅샷 | … | 워크로드를 지워도 남는다 |
| 프록시 전용 서브넷 | … | |

## 4. 삭제하지 말 것
- 다른 프로젝트와 공유하는 레지스트리·VPC
- 플랫폼 기본 서비스 계정
```

## 4. `[OPEN]` 처리

`spec.md §9`에 열린 항목이 있으면:

1. **보수적 기본값**으로 렌더한다 — 되돌리기 쉬운 쪽, 비용이 낮은 쪽, 노출이 적은 쪽
2. 해당 위치에 `# TODO(OPEN): <spec §9 항목> — 현재 <기본값>으로 렌더됨` 주석
3. `render-manifest.json`의 `open_items`에 기록
4. 마무리 보고에 목록으로 표시

**렌더를 막지 않는다.** 모르는 걸 모른다고 표시한 채로 진행하는 게 지어내는 것보다 낫다.

## 5. `[UNVERIFIED]` 처리

카탈로그에 없는 선택이다. 템플릿이 없으므로:

1. 리소스 골격과 필수 속성만 렌더
2. 나머지는 `# TODO(UNVERIFIED): 이 옵션은 카탈로그에 없습니다. 값을 확인하세요`
3. **지어내지 않는다.** 확실하지 않은 속성은 아예 쓰지 않는다
4. 실제로 동작하면 harvest가 카탈로그 승격 후보로 올린다

## 6. 환경 간 차이

| 축 | dev | stg | prod |
|---|---|---|---|
| 복제본 | 1 | 1~2 | spec §3 기준 |
| HA | off | off | spec §3 기준 |
| 삭제 보호 | off | on | on |
| 백업 | off | 축소 | spec §3 기준 |
| 로그 보존 | 3d | 7d | spec §3 기준 |
| 배포 승인 | 없음 | 없음 | spec §6 기준 |

**dev를 prod의 축소판으로 만든다.** 구조가 다르면 dev 검증이 의미를 잃는다.

## 7. 렌더하지 않는 것

- **애플리케이션 로직** — 계측 SDK 초기화 같은 최소 배선만, 그것도 별도 PR
- **자격증명 값** — 참조만 렌더한다. 실제 값은 사람이 넣는다
- **`spec.md`에 없는 컴포넌트** — "있으면 좋을 것 같아서" 추가하지 않는다
- **상위 티어 리소스** — T2·T3는 `forward_constraints` 반영만 하고 리소스는 만들지 않는다
