# terraform / conventions — 클라우드 리소스 작성 규약

v0에는 클라우드별 완성 모듈이 없다. **이 규약을 따라 작성하고, 작성 결과를
`render-manifest.json`에 기록해 harvest가 모듈로 승격시킨다.**

승격 전까지는 `[UNVERIFIED]` 취급이다. 검증된 것처럼 보이게 하지 않는다.

---

## 1. 파일 배치

```
infra/
├── versions.tf     provider 버전 고정 (범위가 아니라 고정)
├── providers.tf    provider 설정 — 자격증명은 환경에서
├── variables.tf    입력 변수. 전부 description·type 명시
├── main.tf         모듈 호출만. 리소스를 직접 쓰지 않는다
├── outputs.tf
├── modules/        프로젝트 전용 모듈
└── envs/
    ├── dev.tfvars
    ├── stg.tfvars
    └── prod.tfvars
```

**`main.tf`에 리소스를 직접 쓰지 않는다.** 모듈 호출만 둔다. 나중에 모듈로 승격시킬 때
경계가 이미 나뉘어 있어야 한다.

## 2. 상태 관리

- **원격 상태를 첫 렌더에 함께 만든다.** 로컬 상태로 시작하면 팀이 붙는 순간 깨진다
- 상태 버킷은 **버전 관리·삭제 보호를 켠다**
- 상태 잠금을 지원하는 백엔드를 쓴다
- 상태 버킷 자체는 `teardown.md`의 **"삭제하지 말 것"**에 넣는다

## 3. 변수 규칙

```hcl
variable "environment" {
  description = "dev | stg | prod"
  type        = string
  validation {
    condition     = contains(["dev", "stg", "prod"], var.environment)
    error_message = "environment must be dev, stg, or prod."
  }
}
```

- **하드코딩 금지** — 프로젝트 ID·리전·계정·도메인 전부 변수
- **기본값은 가장 안전한 값** — 비공개, 삭제 보호 켜짐, 최소 사양
- **자격증명 값을 변수로 받지 않는다.** 시크릿 저장소 참조만 받는다

## 4. 태그·라벨

모든 리소스에 최소 4개를 붙인다. 비용 배분과 teardown 탐지의 근거다.

```hcl
locals {
  common_tags = {
    project     = var.project_name
    environment = var.environment
    managed_by  = "infra-loop"
    spec_version = var.spec_version
  }
}
```

`managed_by = infra-loop`가 **고아 리소스 탐지의 핵심**이다. 이 태그로 필터하면
"우리가 만든 것 중 상태 파일에 없는 것"을 찾을 수 있다.

## 5. 기본으로 켜는 것

| 항목 | 기본 | 이유 |
|---|:--:|---|
| 저장 시 암호화 | ✅ | 나중에 켜면 재생성 |
| 삭제 보호 (데이터스토어) | ✅ | teardown에서 명시 해제하게 강제 |
| 프라이빗 접근 전용 | ✅ | 퍼블릭으로 시작하면 전환 시 커넥션 문자열·방화벽 전부 교체 |
| 백업 | 환경별 | prod만 |
| 감사 로그 | 규제 있으면 | 비용 발생 |

## 6. 절대 하지 않는 것

- **존재하지 않는 리소스 타입·속성을 쓰지 않는다.** 확실하지 않으면 쓰지 않고
  `# TODO(UNVERIFIED)`로 남긴다. 계획 단계에서 안 걸리고 적용 시점에 터진다
- **`provider` 버전을 범위로 두지 않는다.** 고정한다. 다음 실행에서 결과가 달라지면 안 된다
- **`count`/`for_each`로 환경을 분기하지 않는다.** `tfvars`로 나눈다
- **`local-exec`로 실제 작업을 하지 않는다.** 재현되지 않고 상태에도 안 남는다

## 7. 진행 중 작업 확인

클라우드 리소스는 **이전 작업이 끝나기 전에 다음 작업을 받지 않는 경우가 많다.**
특히 클러스터·노드풀·DB 인스턴스가 그렇다.

렌더가 아니라 **적용(infra-verify) 사전 조건**으로 넣는다.

```
적용 전 확인
  - [ ] 대상 리소스에 진행 중인 작업이 없는가
  - [ ] 있으면 완료를 기다린다. 강제로 진행하면 거부되거나 부분 적용된다
```

## 8. 모듈 승격 기준

같은 조합이 **2회 이상** 렌더되고, `infra-verify`의 plan·정책 검사를 통과했을 때
`assets/modules/<cloud>/<module>/`로 승격한다. 승격은 `infra-harvest`가 한다.

승격 시 함께 만드는 것:
- `meta.yaml` — 카탈로그 `option.id`와 매칭
- `notes.md` — 그동안 밟은 함정
- 카탈로그의 `version_lock` 갱신
