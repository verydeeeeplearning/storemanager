# 프로덕션 출시 잔여 작업 · 실측 2026-09-06

> **무엇인가.** 출시를 막는 것이 무엇인지 13개 축으로 나눠 실측하고, 각 축의 결론을 별도
> 검증자가 반증하고, 마지막에 빠진 축을 찾는 점검자를 한 번 더 돌린 결과다. 확정 잔여는
> **180건**이고 그중 출시를 막는 것은 **84건**이다.
>
> **선행 문서.** `docs/operations/REMAINING_WORK_20260903.md` 를 대체하지 않고 갱신한다.
> 그 문서의 그룹 1 항목 1.1(누락 env 7개)은 이미 해소됐고, 시크릿 총수는 그 문서 안에서
> 21과 22로 어긋난다. 계정 교체 절차의 정본은 여전히
> `docs/operations/HANDOFF_20260904_계정교체.md` 다.
>
> **근거 규약.** 각 항목의 `근거` 줄은 파일 경로와 줄번호, 또는 실행한 명령과 그 출력이다.
> 계획서의 자기신고는 근거로 세지 않았다. 확인하지 못한 것은 그렇다고 적었다.
>
> **읽는 법.** 체크박스를 그대로 작업 목록으로 쓴다. `🔴 차단` 은 그것이 없으면 실제 매장에
> 서비스를 열 수 없다는 뜻이고, 표시가 없으면 출시 후에 해도 된다는 뜻이다.
> `검증자 정정` 은 조사자의 주장을 별도 검증자가 실물과 대조해 고친 내용이다.
>
> 🔴 **2026-09-06 추가 · §7 을 먼저 본다.** 이 조사 뒤 같은 날 PLAN_65 가 샌드박스 제어
> 서비스를 세웠다. 코드와 배포 선언이 생기면서 `[gcp-deploy-8]`·`[secret-10]` 의 성격이
> **코드 구현에서 값 입력으로** 바뀌었고, 새로 사람 몫 14건이 생겼다(§7.3 의 세 걸음은
> 그중 한 건을 푸는 절차라 체크박스는 17개다). 위 총계 180/84 는 조사 시점의 값이며
> 그 14건은 포함돼 있지 않다.
>
> 🔴 **다음에 무엇을 구현할지는 §8 에 있다.** §4 에 흩어진 코드 구현 항목 중 GCP 계정
> 없이 지금 할 수 있고 출시를 막는 것을 순서로 묶었다. §7 이 사람 몫이면 §8 은 코딩 몫이다.

---

## 0. 먼저 확인할 것 · 회전했다고 기록된 키 두 개가 아직 살아 있다

키 회전 A묶음 12개는 2026-09-05 에 완료로 기록됐고, 런북은 옛 키로 호출이 거부되는 것까지
확인했다고 적는다. 그런데 같은 날 22:03 UTC 에 `live-adapter-checks` 의 모델 공급자 스모크가
통과했다.

```
MODEL_PROVIDER_SMOKE_PASS model=deepseek-v4-flash tokens=114 dimension=1536
```

그 잡이 쓰는 GitHub 시크릿 `OPENAI_API_KEY`·`DEEPSEEK_API_KEY` 의 마지막 갱신 시각은
**2026-08-19** 다(`gh secret list` 실측). 따라서 회전 이전 값이 그대로 저장돼 있고, 그 값으로
두 공급자가 정상 응답했다. 즉 둘 중 하나가 사실이다. 하나는 그 두 키의 폐기가 실제로는
이뤄지지 않았다는 것이고, 다른 하나는 폐기한 대상이 다른 값이었다는 것이다.

- [ ] 🔴 OpenAI·DeepSeek 콘솔에서 옛 키가 목록에 남아 있는지 확인하고, 살아 있으면 폐기한다
- [ ] 🔴 회전이 끝난 값으로 GitHub 저장소 시크릿을 다시 넣는다

회전이 실제로 안 됐다면 `.env.bak.20260815` 의 값이 지금도 유효하고, 그 블롭은 커밋
`461b1ae0` 으로 `origin/main` 에서 여전히 도달할 수 있다.

---

## 1. 임계 경로

단계 사이에 실제 선행 관계가 있다. 예를 들어 GitHub 변수 35개는 `terraform apply` 출력에서
파생되므로 3단계가 끝나야 채워지고, 배포 워크플로는 그 변수가 하나라도 비면 첫 스텝에서
종료한다. 반면 2단계는 대기 시간이 길어 지금 시작해야 하므로 3단계와 병렬로 진행한다.

| 단계 | 내용 | 기간 |
|---|---|---|
| 1 | 위 보안 확인, 회전 B묶음 3건(HMAC 키 2개·범위 자격증명 1개) 생성 | 반나절 |
| 2 | 대기가 긴 외부 절차 착수: 노무사 Ed25519 서명, 통신판매업 신고, 개인정보 위수탁 계약, 토스 상점 계약, 법무 문안, 가격 확정, 파일럿 매장 협의 | 2~4주 대기 |
| 3 | GCP 재구축: 새 계정·프로젝트·상태 버킷, 프로젝트 식별자 9곳 교체, 부트스트랩과 Terraform 소유권 정리, `:bootstrap` 이미지 태그 생성, apply 162개, 시크릿 22개, GitHub 변수 53개 | 1~2주 |
| 4 | 배포가 성립하려면 먼저 존재해야 하는 서비스: self-host Langfuse, 샌드박스 제어 서비스, worker 배포 경로, outbox 배달 수신 서비스, ops-relay 배포 경로 | 2~3주 |
| 5 | 제품 성립: 웹 인증 Identity Platform 전환, 이메일 발송 공급자, 정기 청구, 유료 API 결제 게이트, 개인정보 파기, 약관·처리방침·공개 페이지, 문의 응답, 초기 데이터 일괄 등록 | 3~4주 |
| 6 | 첫 배포 리허설: 브랜치 머지와 CI 초록, 취약점 게이트 첫 실행, 배포 워크플로 관통 | 1주 |

---

## 2. 숫자

| 축 | 잔여 | 출시 차단 |
|---|---:|---:|
| GCP 배포 인프라 | 16 | 13 |
| 시크릿·키 회전 | 14 | 9 |
| 데이터 평면 이전 | 13 | 5 |
| 인증·온보딩 | 13 | 8 |
| 과금·결제 | 12 | 7 |
| 웹↔백엔드 결선 | 8 | 3 |
| 미배선 구현 | 13 | 1 |
| 출시 게이트·사인오프 | 9 | 7 |
| 관측·운영 | 15 | 4 |
| 지식 플레인 | 9 | 5 |
| CI·공급망 | 15 | 3 |
| 법·개인정보 | 12 | 9 |
| 외부 연동 | 14 | 2 |
| 누락 점검 | 17 | 8 |
| **합계** | **180** | **84** |

| 성격 | 잔여 | 출시 차단 |
|---|---:|---:|
| 코드 구현 | 94 | 33 |
| 사업 판단 | 32 | 10 |
| 외부 인프라 | 25 | 20 |
| 법무 | 11 | 9 |
| 시크릿 값 | 9 | 5 |
| 사람 서명 | 9 | 7 |

---

## 3. 조사가 정정한 것

검증자가 조사 결과 15건을 과장으로 정정하고 2건을 이미 완료로 기각했다. 그중 결론이 바뀐 것을
적는다.

- `origin/main` 에 인프라 코드가 없다는 결론은 **틀렸다.** 조사자가 낡은 로컬 `main` 을 읽었다.
  실제 `origin/main`(`70e1a678`)에는 `infra/` 아래 43개 파일과 `scripts/ops/` 6개 파일이 있다.
- `PLAN_47` 이 적은 마이그레이션 73~74건은 **낡았다.** 실제로는 상태 평면 106건, 계약 2건,
  지식 플레인 4건이다.
- `PLAN_47` 의 *"온보딩·인증은 `src` 내 0파일"* 주장도 실측과 어긋난다.
- 배포 워크플로가 요구하는 변수 47개 중 19개는 `vars.X || '기본값'` 형태라 비어 있어도 배포가
  돈다. 반드시 채워야 하는 것은 그보다 적다.
- 직원 목적별 동의 네 가지 중 `location_verification` 을 쓰는 기능은 **실재하지 않는다.**
  구현된 것은 `attendance_tracking` 과 `photo_evidence` 둘이다.

---

## 4. 전체 목록

### GCP 배포 인프라 · 16건 (차단 13)

- [ ] **[gcp-deploy-1] 새 GCP 계정에 프로젝트·결제·상태 버킷이 아직 하나도 없다**
  - 🔴 차단 · 외부 인프라 · 사용자 0.5일 + 할당량 승인 대기(불확실)
  - 남은 것: 인계 문서 §2 의 6단계(계정 선택, 결제 계정 생성, 프로젝트 생성, 결제 연결, Terraform 상태 버킷 생성과 버전 관리 켜기, ADC 로그인)가 전부 미착수다. 오늘 직접 재 보니 옛 소유 계정은 여전히 토큰이 죽어 있고, 접근 가능한 두 계정 어디에도 store-os-prod 가 없으며 새 프로젝트도 만들어져 있지 않다. 따라서 이 축의 다른 모든 작업이 여기서 막힌다. 또한 신규 계정은 기본 할당량이 낮아 Cloud SQL·GCE 생성이 지원 요청 대기에 걸릴 수 있고, 그 대기는 예측할 수 없다.
  - 근거: 실행 2026-09-06: `gcloud projects list --account=orchardlab1@gmail.com --filter=projectId:store-os-prod` → `ERROR: ... invalid_grant: Bad Request`. `gcloud projects list --account=aquaphobian123@gmail.com` → `acp-demo-2026`, `project-16ebd30d-c78c-4fa3-b16` 만 반환. `gcloud projects list --account=aquaphobian1@gmail.com` → `ds-agent-oauth`, `linear-aviary-493601-q3`, `gen-lang-client-0634802150`, `arched-album-457202-n3`, `e-analogy-395514`, `r-practice-329611`. 절차 정본: docs/operations/HANDOFF_20260904_계정교체.md:51-75

- [ ] **[gcp-deploy-10] 인프라 코드 전체가 main 에 없어서 배포 워크플로가 인증조차 하지 못한다**
  - 🔴 차단 · 코드 구현 · 1~2일
  - 남은 것: Workload Identity 공급자의 속성 조건이 refs/heads/main 을 요구하므로 배포는 main 에서만 인증에 성공한다. 그런데 main 에는 infra/ 디렉터리가 통째로 없고, backend-deploy.yml 도 OKF Job 이 들어가기 전의 옛 판이며, infra-drift.yml 과 scripts/ops/ 도 없다. 현재 작업 브랜치는 main 보다 48 커밋 앞서 있고 인프라 표면에서만 5,768줄이 추가돼 있다. 따라서 머지가 배포의 선행 조건이고, 머지 전에 웹 E2E 와 백엔드 테스트를 초록으로 만드는 시간이 함께 든다.
  - 근거: `git ls-tree --name-only main infra/` → 빈 결과. `git show main:.github/workflows/backend-deploy.yml | wc -l` → 771(현재 브랜치는 1,024줄 이상), 같은 파일에 `OKF_INGEST_JOB` 0건. `git ls-tree --name-only main scripts/ops/` → 빈 결과. `git rev-list --count origin/main..HEAD` → 48. WIF 조건: infra/terraform/modules/identity/main.tf:99-103
  - 검증자 정정: 핵심 전제가 틀렸다. 조사자는 낡은 로컬 `main` 참조를 읽었다. 로컬 main(e30979f0)은 원격보다 274 커밋 뒤에 있고, 실제 기본 브랜치인 origin/main(70e1a678, `git ls-remote origin refs/heads/main` 와 일치)에는 infra/ 아래 43개 파일, scripts/ops/ 6개 파일, infra-drift.yml, ops-remediation.yml 이 전부 들어 있다. origin/main 의 backend-deploy.yml 은 771줄이 아니라 1,034줄이고 OKF_INGEST_JOB 이 4번 나온다. 따라서 '인프라 코드 전체가 main 에 없다'와 '인증조차 하지 못한다'는 둘 다 거짓이다. 실제로 main 에서 도는 infra-drift 가 auth 단계까지 도달한 뒤 변수 부재로 실패한다. 남은 것은 훨씬 작다. HEAD 는 origin/main 보다 48 커밋 앞서 있고 인프라 표면 차이는 8개 파일 263줄이다(5,768줄이 아니다). 그 263줄 중 배포에 실제로 필요한 것은 `storage_bucket_name` output 과 그것을 GCS_STORAGE_BUCKET 으로 옮기는 파생기 경로이며, 그것이 없으면 배포는 성공한 채로 저장소가 Supabase 로 되돌아간다. 따라서 머지는 여전히 선행 조건이지만 사유와 규모가 보고된 것과 다르다.

- [ ] **[gcp-deploy-11] 배포 워크플로가 한 번도 성공한 적이 없는 검증되지 않은 경로다**
  - 🔴 차단 · 코드 구현 · 2~3일
  - 남은 것: 백엔드 배포 워크플로는 2026-07-13 에 단 한 번 실행돼 실패했고 그 뒤로 실행 기록이 없다. 웹 배포 워크플로는 한 번도 실행된 적이 없다. 그 사이에 잡 하나에 인라인 셸 750줄 이상이 쌓였고 그 전부가 실행으로 검증된 적이 없으므로, 첫 관통 실행에서 이미지 빌드, 마이그레이션 Job, 후보 리비전 검증, 승격, 롤백 복원까지 순차로 실패를 만나며 고쳐 나가는 시간을 따로 잡아야 한다. 이것을 인프라가 준비된 뒤의 잔여 시간으로 계산에 넣지 않으면 일정이 밀린다.
  - 근거: 실행 2026-09-06: `gh run list --repo verydeeeeplearning/storemanager --workflow backend-deploy.yml --limit 5` → 1행 `completed failure ... backend-deploy main push 29256300183 6m4s 2026-07-13T14:03:14Z`. `gh run list --workflow web-deploy.yml --limit 5` → 빈 결과. 같은 진단: docs/audits/AUDIT_agent_ready_20260904.md:508 (DX-7)
  - 검증자 정정: '그 뒤로 실행 기록이 없다'는 backend-deploy 에 한정하면 맞다. 다만 같은 저장소의 infra-drift 는 main 에서 2026-09-03·09-04·09-05 에 예약 실행돼 세 번 다 실패했으므로, main 의 인프라 워크플로가 통째로 미실행 상태인 것은 아니다.

- [ ] **[gcp-deploy-12] 부트스트랩 스크립트와 Terraform 이 같은 리소스를 두 주인으로 만든다**
  - 🔴 차단 · 코드 구현 · 0.5~1일
  - 남은 것: 인계 문서 §4 는 부트스트랩을 먼저 돌려 서비스 계정·VPC·Artifact Registry·Workload Identity·시크릿 껍데기를 만든 뒤 terraform apply 를 하라고 지시한다. 그런데 Terraform 이 같은 리소스를 선언하고 있고 import 나 moved 블록이 하나도 없으므로, 그 순서대로 하면 apply 가 이미 존재하는 자원에서 충돌로 거절된다. 부트스트랩과 Terraform 은 tick 청중 값도 서로 다르게 적고 있어 어느 쪽이 정본인지 코드가 말하지 못한다. 인계 순서를 Terraform 단독으로 정정하거나, 부트스트랩이 만든 것을 import 블록으로 받아들이게 하는 결정이 필요하다.
  - 근거: deploy/gcp/bootstrap-production.sh:310(서비스 계정), :326·:339(VPC·서브넷), :354(Artifact Registry), :368-400(WIF 풀·공급자), :418(시크릿). 같은 것의 Terraform 선언: infra/terraform/modules/identity/main.tf:47,80,86 · modules/network/main.tf · modules/registry/main.tf · modules/secrets/main.tf. `grep -rn --include=*.tf "^import\|moved {" infra/terraform/` → 0건. 순서 지시: docs/operations/HANDOFF_20260904_계정교체.md:128. 청중 불일치: deploy/gcp/bootstrap-production.sh:16 `https://store-os.internal/tick` 대 infra/terraform/envs/prod/terraform.tfvars:18 `https://store-os-tick.storeos.internal`
  - 검증자 정정: 청중 불일치는 두 곳이 아니라 세 곳으로 갈린다. 부트스트랩(:16)과 워크플로 기본값이 `https://store-os.internal/tick` 로 같고, terraform.tfvars:18 만 `https://store-os-tick.storeos.internal` 이다. 파생기는 Terraform 출력에서 GCP_TICK_AUDIENCE 를 만들므로, 변수를 채우면 tfvars 쪽이 이기고 채우지 않으면 부트스트랩 쪽이 이긴다.

- [ ] **[gcp-deploy-13] Identity Toolkit 쓰기 권한이 어느 서비스 계정에도 붙어 있지 않다**
  - 🔴 차단 · 외부 인프라 · 0.5일(라이브 조회 필요)
  - 남은 것: 소속 배정 경로가 Identity Toolkit 의 accounts:update 를 부르는데 그것이 요구하는 firebaseauth.users.update 권한이 api·worker 서비스 계정 어디에도 없다. 이 권한이 없으면 가입은 성공한 것처럼 보이고 다음 토큰부터 소속이 비어, 사용자는 로그인은 되는데 모든 요청에서 막힌다. 그 권한을 담은 사전 정의 역할 id 를 아직 확인하지 못했고, 틀린 역할 id 는 apply 전체를 거절시키므로 자격증명이 있는 자리에서 라이브로 조회한 뒤 넣어야 한다. 공백을 등재한 센서가 지금도 초록이므로 권한은 여전히 붙지 않은 상태다.
  - 근거: test/unit/deploy/test_identity_platform_layout.py:198-222 `test_the_membership_write_still_lacks_its_iam_grant` 가 `assert "firebaseauth" not in identity_tf` 로 부재를 고정하고, 실행 2026-09-06 에 통과했다(58 passed). 작업 항목: docs/operations/REMAINING_WORK_20260903.md 그룹 5 항목 5.4a

- [ ] **[gcp-deploy-14] 도메인·TLS 인증서·로드밸런서가 어디에도 선언돼 있지 않고 허용 도메인이 localhost 하나다**
  - 🔴 차단 · 사업 판단 · 0.5일(run.app 만) · 1~2일(커스텀 도메인·인증서·로드밸런서)
  - 남은 것: Terraform 트리와 배포 워크플로 전체에 도메인 매핑, 관리형 SSL 인증서, URL 맵, HTTPS 프록시, 전역 전달 규칙이 한 건도 없다. 즉 지금 구성으로 열면 주소가 run.app 자동 생성 URL 이다. 더 중요한 것은 Identity Platform 의 허용 리디렉트 도메인이 localhost 하나라는 점이고, 그 상태로는 프로덕션 로그인 리디렉트가 거부된다. 최소한 실제 웹 호스트를 허용 목록에 넣어야 하고, 커스텀 도메인을 쓸지는 사업 판단이며 그 경우 인증서와 로드밸런서 선언이 추가로 필요하다.
  - 근거: `grep -rn "domain_mapping\|google_compute_managed_ssl\|url_map\|target_https\|global_forwarding" infra/terraform/ .github/workflows/web-deploy.yml deploy/gcp/` → 0건(주석 4건만 검출). infra/terraform/envs/prod/terraform.tfvars:26-28 `auth_authorized_domains = ["localhost"]`. 적용 지점: infra/terraform/modules/identity/main.tf:133-134

- [ ] **[gcp-deploy-2] Terraform 이 선언한 162개 리소스가 새 프로젝트 기준으로 전부 미생성이다**
  - 🔴 차단 · 외부 인프라 · 0.5~1일(대부분 Cloud SQL 생성 대기)
  - 남은 것: 원장이 apply 0회를 기록하고 PLAN_62 진척표의 적용(GCP) 열이 Phase 1~8 전부 보류다. 레포 안의 .terraform/terraform.tfstate 는 백엔드 설정 포인터일 뿐 리소스 state 를 담지 않으며, 실제 state 는 잃어버린 계정의 gs://store-os-tfstate 에 있다. 따라서 어느 리소스가 apply 됐는지를 state 로 대조할 방법이 없고, 새 프로젝트에서는 처음부터 162개를 전부 만들어야 한다. 실행 자체는 명령 세 줄이지만 Cloud SQL 인스턴스 생성이 대부분의 시간을 차지한다.
  - 근거: .infra/ledger.yaml:56 `total: 162`, .infra/ledger.yaml:59 "프로젝트는 2026-09-03 에 만들었고 결제를 연결했다. apply 는 아직 0회다"; docs/plans/PLAN_62_production_platform_v2.md:894-901 적용(GCP) 열 전부 `⏸ 보류`; infra/terraform/envs/prod/.terraform/terraform.tfstate 는 `"backend": {"type": "gcs"}` 포인터만 담고 resources 키가 없다
  - 검증자 정정: 수치와 차단 사유는 맞으나 한 가지가 빠졌다. Terraform 이 이미지 태그를 `:bootstrap` 으로 고정해 두었는데(infra/terraform/envs/prod/main.tf:290-292 의 store-os-api:bootstrap·store-os-okf-worker:bootstrap·store-os-web:bootstrap, :361 의 ops-relay 용 store-os-api:bootstrap) 그 태그를 만드는 곳이 레포 어디에도 없다. 워크플로는 `:${GITHUB_SHA}` 로만 빌드한다(.github/workflows/backend-deploy.yml:362,380). 따라서 새 프로젝트에서의 첫 `terraform apply` 는 Cloud Run 서비스 4개와 Job 9개를 만들 때 이미지를 당겨오지 못해 거절된다. 즉 이 항목의 잔여는 '명령 세 줄'이 아니라 부트스트랩 이미지를 먼저 밀어 넣는 단계를 포함한다.

- [ ] **[gcp-deploy-3] 레포와 GitHub 설정의 프로젝트 식별자 9곳이 접근 불가한 옛 프로젝트를 가리킨다**
  - 🔴 차단 · 코드 구현 · 0.5일
  - 남은 것: 인계 문서가 레포에서 고칠 8곳을 표로 적어 두었고 그 값이 전부 아직 `store-os-prod` 다. 여기에 더해 GitHub production 환경 변수 `GCP_PROJECT_ID` 도 같은 값이라 실제로는 9곳이다. 운영 스크립트 3개는 프로젝트 id 를 모듈 상수로 박아 두어, 두 프로젝트에 모두 접근할 수 있는 상태에서 돌리면 성공한 채로 엉뚱한 곳에 시크릿과 설정을 쓴다. 원장을 읽게 바꾸면 다음 교체 때 같은 함정이 사라지므로, 새 id 를 정하는 시점에 함께 하는 편이 낫다.
  - 근거: infra/terraform/envs/prod/terraform.tfvars:8, infra/terraform/envs/prod/variables.tf:46,52, infra/terraform/envs/prod/backend.tf:14, deploy/gcp/bootstrap-production.sh:4,8,9, scripts/ops/put_secrets.py:32, scripts/ops/provision_db_credentials.py:70, scripts/ops/seed_structural_config.py:38, .infra/ledger.yaml:65. 실행 2026-09-06: `gh variable list --repo verydeeeeplearning/storemanager --env production` → `GCP_PROJECT_ID  store-os-prod  2026-07-13`
  - 검증자 정정: 자리 수를 세는 방식만 느슨하다. backend.tf:14 의 값은 프로젝트 식별자가 아니라 상태 버킷 이름(`store-os-tfstate`)이므로, 엄밀히는 '프로젝트 식별자 9곳'이 아니라 '옛 계정에 묶인 식별자가 박힌 파일 8개 + GitHub 변수 1개'다. 실제 줄 수로 세면 레포 안에서 11줄이다.

- [ ] **[gcp-deploy-4] worker Cloud Run 서비스를 배포하는 경로가 없고 tick Scheduler 가 api 를 가리킨다**
  - 🔴 차단 · 코드 구현 · 1~2일
  - 남은 것: Terraform 은 worker 서비스를 선언하고 tick Scheduler 의 대상을 worker 의 /tick 으로 잡는데, 배포 워크플로에는 worker 를 만드는 단계가 한 줄도 없고 같은 이름의 Scheduler 를 api 서비스 URL 로 다시 설정한다. 그런데 코드는 /tick 을 api 에서 떼어 worker 로 옮겨 두었으므로, 워크플로를 그대로 돌리면 승격 단계의 `POST {api}/tick` 스모크가 404 로 실패하고 배포가 중단된다. 또한 worker 가 서지 않으면 그 URL 에서 파생되는 OUTBOX_DISPATCH_ENDPOINT 도 만들 수 없다. 워크플로에 worker 배포 단계를 더하고 Scheduler 대상을 worker 로 바꾸는 작업이 남았다.
  - 근거: `grep -rn "store-os-worker\|WORKER_SERVICE" .github/workflows/` → 0건. infra/terraform/modules/runtime/main.tf:566 `uri = "${google_cloud_run_v2_service.shared_image["worker"].uri}/tick"`. .github/workflows/backend-deploy.yml:712,719,749 는 `${{ steps.rollout.outputs.service_url }}/tick` 이고 그 service_url 은 :665 `gcloud run deploy "$API_SERVICE"` 의 출력이다. src/infrastructure/api/worker_main.py:138 `@app.post("/tick")`. 공백 등재 센서: test/unit/deploy/test_runtime_definition_parity.py:128-141
  - ✅ 2026-09-10 로컬 코드 경로 보강: backend workflow가 `WORKER_SERVICE` candidate를 API와 동일 digest·`SERVICE_VERSION`·manifest로 배포하고, Scheduler/active tick smoke를 worker URL에 결속한다. worker `internal` ingress 호출은 같은 VPC 임시 Cloud Run Job(`scripts/checks/smoke_worker_route.py`)에서 scheduler OIDC로 수행하고 EXIT trap으로 정리한다. API·worker·Scheduler snapshot/restore 및 parity/bootstrap/emitter 센서를 추가했다. 실제 GCP candidate/traffic/IAM 도달성은 아직 실행하지 않았다.

- [ ] **[gcp-deploy-5] 배포 워크플로가 요구하는 GitHub 변수 47개 중 실재하는 것이 2개다**
  - 🔴 차단 · 외부 인프라 · 0.5일(단, gcp-deploy-2 선행)
  - 남은 것: 백엔드 배포 워크플로는 첫 단계에서 변수 47개가 비어 있지 않은지 확인하고 하나라도 비면 즉시 중단한다. 오늘 재 보니 저장소 수준 변수는 0개이고 production 환경 변수는 2개뿐이며, 그 둘마저 죽은 프로젝트를 가리킨다. 이 중 35개는 `emit_github_variables.py` 가 Terraform 출력에서 파생하므로 apply 뒤에 스크립트를 돌리고 그 결과를 사람이 실행하면 채워진다. 나머지는 아래 별도 항목의 파생 불가 값이다.
  - 근거: 실행 2026-09-06: `gh variable list --repo verydeeeeplearning/storemanager` → 빈 결과. `gh variable list --repo verydeeeeplearning/storemanager --env production` → 2행(GCP_PROJECT_ID, GCP_REGION). 필수 목록: .github/workflows/backend-deploy.yml:132-155 의 `for name in ...` 루프. 파생기: scripts/ops/emit_github_variables.py:154-222
  - 검증자 정정: 검사 대상이 47개인 것은 맞으나 그중 19개는 워크플로가 `vars.X || '기본값'` 으로 기본값을 갖고 있어 GitHub 변수가 없어도 비지 않는다(REGION, API_SERVICE, MIGRATION_JOB, CHECKPOINTER_SETUP_JOB, RUNTIME_BOOTSTRAP_JOB, TICK_JOB, GRANTS_INGEST_JOB/SCHEDULE, DOSSIER_WORKER_JOB/SCHEDULE, OBSERVATION_JOB/SCHEDULE, AUTOMATION_JOB/SCHEDULE, OKF_INGEST_JOB/SCHEDULE, OKF_PURGE_JOB/SCHEDULE, TICK_AUDIENCE). 따라서 실제로 사람이 채워야 하는 GitHub 변수는 28개이고, 그중 실재하는 것은 GCP_PROJECT_ID 하나다(GCP_REGION 은 기본값이 있는 쪽이라 세지 않는다). 또한 파생기가 만드는 것은 35개가 아니라 36개다. 여기에 web-deploy.yml:69-73 이 요구하는 STOREOS_API_URL·NEXT_PUBLIC_SUPABASE_URL·NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY·NEXT_PUBLIC_TOSS_CLIENT_KEY 4개가 47 목록 밖에 따로 있다.

- [ ] **[gcp-deploy-6] 파생할 수 없는 GitHub 변수 18개가 사람 결정과 미구축 서비스에 걸려 있다**
  - 🔴 차단 · 사업 판단 · 0.5~1일(사람 결정 시간 제외)
  - 남은 것: 이미터가 파생 불가 항목 18개를 이유와 함께 등재해 두었고, 그 전부가 워크플로의 필수 목록에 들어 있다. 성격이 셋으로 갈린다. 첫째, 사람이 값을 가져오는 것(토스 클라이언트 키, Supabase 값 2개)이다. 둘째, 사람이 검토해 확정하는 계약(RUNTIME_ARTIFACTS_JSON, RUNTIME_BASELINE_ROUTES_JSON, PLAN40 플래그 2종)이다. 셋째, 대상 서비스가 아직 없어서 값 자체가 존재하지 않는 것(Langfuse 3개, 샌드박스 5개)이고 그 둘은 아래 별도 항목이다.
  - 근거: scripts/ops/emit_github_variables.py:51-100 의 `UNDERIVABLE` 지도 18개 항목. 이 목록과 워크플로 필수 목록의 대조는 test/unit/deploy/test_github_variable_coverage.py 가 강제한다(58건 실행 전부 통과, 즉 공백이 여전히 등재 상태다)
  - 검증자 정정: 등재된 파생 불가 항목은 18개가 아니라 17개다. 또한 '그 전부가 워크플로의 필수 목록에 들어 있다'는 backend-deploy 하나만 볼 때 틀리다. 17개 중 backend-deploy 의 필수 목록에 있는 것은 14개이고, 나머지 3개(NEXT_PUBLIC_SUPABASE_URL, NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY, NEXT_PUBLIC_TOSS_CLIENT_KEY)와 STOREOS_API_URL 은 web-deploy.yml:69-73 이 요구한다. 성격 구분도 하나 어긋난다. OUTBOX_DISPATCH_ENDPOINT 와 STOREOS_API_URL 은 '사람이 정하는 값'이 아니라 서비스가 Ready 가 되면 파생기가 스스로 채우는 값이다(emit_github_variables.py:215-221 의 `if uris.get(...)` 분기).

- [ ] **[gcp-deploy-7] self-host Langfuse 스택이 Terraform 에 한 줄도 선언돼 있지 않다**
  - 🔴 차단 · 코드 구현 · 3~5일
  - 남은 것: 관측·평가 싱크를 self-host Langfuse 하나로 단일화한 결정(D34-11)이 배포 대상을 서비스 하나 늘렸는데, 인프라 코드에는 그 스택이 없다. Terraform 트리에서 langfuse 는 전부 주석이고 리소스는 0건이며, 실물은 로컬 개발용 docker compose 파일 하나뿐이다. 그런데 배포 워크플로는 LANGFUSE_OTLP_ENDPOINT·LANGFUSE_PUBLIC_KEY·LANGFUSE_OTLP_HOSTS 셋을 필수로 요구하므로, 이 스택이 서기 전에는 배포가 첫 단계에서 거부된다. 서비스 본체(web·worker)와 의존 저장소(PostgreSQL·ClickHouse·Redis·S3 호환) 넷을 서울 리전 안에 세우는 작업이 남았다.
  - 근거: `grep -rn --include=*.tf langfuse infra/terraform/` → 리소스 0건, 주석만(infra/terraform/envs/prod/main.tf:125-140). 실물은 deploy/local/langfuse/compose.yaml:43-64. 필수 요구: .github/workflows/backend-deploy.yml:151 `LANGFUSE_OTLP_ENDPOINT LANGFUSE_PUBLIC_KEY LANGFUSE_OTLP_HOSTS`. 파생 불가 사유: scripts/ops/emit_github_variables.py:63-69. 근거 계획: docs/plans/PLAN_00_index.md:96 "D34-11·A.13 ... 잔여는 in-region 호스팅"

- [ ] **[gcp-deploy-8] 샌드박스 제어 서비스가 없는데 워크플로가 SANDBOX_ENABLED=true 를 고정한다**
  - 🔴 차단 · ~~코드 구현 · 3~4일~~ → **값 입력 · 반나절** (2026-09-06 갱신)
  - 🔴 **2026-09-06 정정.** PLAN_65 가 이 항목의 코드 부분을 끝냈다. 제어 서비스
    (`src/infrastructure/api/sandbox_control_main.py`), 실행 엔진 둘
    (`src/infrastructure/sandbox/executors.py`), 러너
    (`scripts/workers/run_sandbox_task.py`), 내구 원장(마이그레이션 0107), Terraform
    선언(서비스 1·Job 1·신원 2·버킷 1·시크릿 2), 배포 워크플로 배선이 모두 들어갔다.
    **남은 것은 전부 사람 몫이며 §7 에 있다** — 시크릿 값 4건, 정책값 4건, GCP 4건.
    ⚠️ 파생 불가 5종 중 넷은 여전히 남는다. 이유가 *'백엔드가 없어서'* 에서 *'사람이
    검토해 정하는 값이라서'* 로 바뀌었다 — 허용 목록을 자동 파생시키면 그 검토가
    사라진다. 나머지 여섯은 새로 파생된다.
  - 남은 것: 배포 워크플로의 런타임 env 가 SANDBOX_ENABLED=true 를 무조건 싣고, 테스트가 그 문자열을 고정한다. 그런데 그 값이 가리킬 제어 서비스는 아직 만들어지지 않았고, 시크릿 sandbox-control-endpoint 도 비어 있어 api·worker 조립이 첫 줄에서 거부된다. 설계는 이미 정해져 있다. 즉 Cloud Run 서비스 하나가 엔드포인트 5개와 요청 원장을 들고, Cloud Run Job 하나가 실행 엔진이 되며, 출력은 응답에 실을 수 없으므로 GCS 참조로 돌려준다. 남은 작업은 제어 서비스 구현, Job 트리거와 완료 대기, Terraform 배선이다.
  - 근거: .github/workflows/backend-deploy.yml:664 runtime_env 에 `MCP_ENABLED=true|SANDBOX_ENABLED=true`; test/unit/deploy/test_backend_deploy_workflow.py:128 이 그 문자열을 단언한다. 파생 불가 5종: scripts/ops/emit_github_variables.py:65-83(SANDBOX_CONTROL_CREDENTIAL_REF·SANDBOX_ALLOWED_NETWORK_HOSTS_JSON·SANDBOX_ALLOWED_SECRET_REFS_JSON·SANDBOX_EXECUTION_PROFILES_JSON·RUNTIME_LIVE_DEPENDENCY_PROBES_JSON). 작업 분해: docs/operations/REMAINING_WORK_20260903.md 그룹 3 항목 3.1~3.4

- [ ] **[gcp-deploy-15] 예산 알림과 지출 상한이 인프라 코드에 없다**
  - 코드 구현 · 0.5일
  - 남은 것: 원장이 월 50달러 상한을 적어 두었으나 그것을 강제하거나 알리는 리소스가 Terraform 에 없다. 공개 LLM 표면이 열리는 배포이므로 상한 없는 지출은 실제 위험이고, 감사도 같은 항목을 높음으로 올렸다. google_billing_budget 리소스 하나와 알림 채널 연결로 닫을 수 있다. 서비스를 여는 것 자체를 막지는 않으므로 차단 항목은 아니다.
  - 근거: `grep -rn --include=*.tf billing_budget infra/terraform/` → 0건(바이너리 공급자 파일만 매치). 상한 선언: .infra/ledger.yaml:80 `budget_cap: 50`. 감사 지적: docs/operations/PRODUCTION_READINESS_20260903.md:525-534 §14.2 "예산 알림이 없다. 공개 LLM 표면에 지출 상한이 없다"

- [ ] **[gcp-deploy-16] Cloud SQL 이 단일 영역으로 고정돼 있어 영역 장애가 곧 전면 중단이다**
  - 사업 판단 · 결정 + 0.5일 재적용
  - 남은 것: 주 데이터베이스의 가용성 유형 기본값이 ZONAL 이고 환경에서 덮어쓰지 않는다. 파일럿 단계의 의도적 선택이라고 변수 설명에 적혀 있으나, 실제 매장에 서비스를 여는 시점에는 그 선택을 다시 확인해야 한다. REGIONAL 로 올리면 비용이 대략 두 배가 되므로 이것은 기술 결정이 아니라 사업 판단이다. 결정 뒤 변수 하나를 바꾸고 재적용하면 된다.
  - 근거: infra/terraform/modules/data/variables.tf:46-50 `variable "sql_availability_type" { ... default = "ZONAL" }`. 환경에서의 재정의 없음: `grep -n sql_availability_type infra/terraform/envs/prod/*.tf*` → 0건. 감사 지적: docs/operations/PRODUCTION_READINESS_20260903.md:525-534 §14.2

- [ ] **[gcp-deploy-9] MCP 서버 진입점이 의도적으로 SystemExit 를 던져 배포할 수 없다** (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
  - 코드 구현 · 1.5일
  - 남은 것: 워크플로가 MCP_ENABLED=true 를 고정하는데 MCP 서버의 main() 은 배선이 없다는 이유로 스스로 종료한다. 도너 코드의 자체 DSN 경로에 테넌트 개념이 없어 데이터베이스 RLS 를 지나지 않고 체크포인터 규약도 다르므로, 테넌시를 아는 store 를 넘기는 배선을 composition root 위에 만들어야 한다. 그다음 Cloud Run 서비스로 세우고 매니페스트를 조립해 넣는 순서다. 다만 주 도구 경로는 인프로세스 도구이므로 MCP 가 없어도 도구 호출 자체는 되고, 따라서 이것은 기능 축소이지 부팅 차단은 아니다.
  - 근거: src/infrastructure/agents/mcp/server.py:126-127 `raise SystemExit("MCP 서버 진입점은 아직 배선되지 않았습니다(PLAN_45 Phase 5). ...")`. 워크플로 강제: .github/workflows/backend-deploy.yml:664. 작업 분해와 비차단 근거: docs/operations/REMAINING_WORK_20260903.md 그룹 2 항목 2.1~2.3 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
  - 검증자 정정: 잔여 작업 자체는 사실이지만 제목의 '배포할 수 없다'는 과장이다. api·worker 컨테이너는 MCP 서버 프로세스를 필요로 하지 않는다. 조립이 요구하는 것은 MCP_ENABLED=true 와 MCP_MANIFEST_JSON 이고(src/infrastructure/composition/runtime.py:676-684), 그 매니페스트는 Secret Manager 의 `mcp-manifest-json` 에서 온다(infra/terraform/envs/prod/main.tf:154, backend-deploy.yml:482). 따라서 막히는 것은 MCP 서버를 서비스로 세우는 일이고, 제품 배포는 매니페스트 값만 있으면 진행된다. blocks_launch=false 판정은 옳다.

### 시크릿·키 회전 · 14건 (차단 9)

- [ ] **[secret-1] Secret Manager 시크릿 22개 전부에 값이 없다 — 값을 담고 있던 GCP 프로젝트가 정지됐다**
  - 🔴 차단 · 외부 인프라 · 새 프로젝트 생성·부트스트랩 후 값 입력 1일 (외부 발급 대기 별도)
  - 남은 것: Terraform 은 시크릿 그릇 22개를 선언한다(런타임 18 + 마이그레이션 전용 3 + ops 전용 1). 문서는 그중 16개가 채워졌다고 적지만, 그 값은 전부 `store-os-prod` 프로젝트 안에 있고 그 프로젝트는 지금 정지 상태다. 따라서 새 프로젝트를 만든 뒤 22개를 처음부터 다시 만들고 값을 다시 넣어야 한다. 문서가 말하는 '남은 시크릿 6개'는 더 이상 참이 아니며, 실제로 남은 것은 22개 전부다.
  - 근거: 실행: `gcloud secrets list --project=store-os-prod` → `ERROR ... Permission denied: Consumer 'projects/store-os-prod' has been suspended. reason: CONSUMER_SUSPENDED, consumer: projects/254715048040`. 실행: `gcloud projects list --format="value(projectId,lifecycleState)"` → `acp-demo-2026 ACTIVE` / `project-16ebd30d-c78c-4fa3-b16 ACTIVE` (store-os-prod 없음). 선언 위치: infra/terraform/envs/prod/main.tf:145-195 (runtime_secret_by_env 18 + migration_only 3 + ops_only 1). 문서의 종전 주장: docs/operations/PRODUCTION_READINESS_20260903.md:402 "남은 시크릿 6개 (22개 중 16개 찼다)" — 대조 결과 무효.

- [ ] **[secret-10] 대상이 없어 값을 만들 수 없는 시크릿 3개 — 샌드박스 제어 서비스가 미착수다**
  - 🔴 차단 · ~~코드 구현 · 3~5일~~ → **값 입력 · 반나절** (2026-09-06 갱신)
  - 🔴 **2026-09-06 정정.** `sandbox-control-endpoint` 가 가리킬 대상이 생겼다. 다만
    그 값은 **서비스가 배포된 뒤에야** 존재하므로 첫 배포에는 순서 함정이 있다(§7.3).
    시크릿이 셋에서 **다섯**으로 늘었다 — `sandbox-control-shared-secret` 과
    `sandbox-control-dsn` 이 새로 생겼고, 둘 다 값은 사람이 넣는다.
  - 남은 것: `sandbox-control-endpoint`·`mcp-manifest-json`·`storeos-scoped-credentials-json` 셋은 가리킬 대상이 없어 값을 지어낼 수 없다. 특히 샌드박스 제어 서비스는 Cloud Run Jobs 로 짓기로 정했으나 착수하지 않았고, 그것이 서야 엔드포인트 값이 생긴다. 같은 공백이 GitHub 변수 쪽에도 나타나 `SANDBOX_CONTROL_CREDENTIAL_REF`·`SANDBOX_ALLOWED_NETWORK_HOSTS_JSON`·`SANDBOX_ALLOWED_SECRET_REFS_JSON`·`SANDBOX_EXECUTION_PROFILES_JSON`·`RUNTIME_LIVE_DEPENDENCY_PROBES_JSON` 다섯이 파생 불가로 등재돼 있다. `storeos-scoped-credentials-json` 은 동시에 회전 B묶음 대상이므로 안에 담긴 개별 자격증명도 각각 회전해야 한다.
  - 근거: docs/operations/HANDOFF_20260904_계정교체.md:175 "⚠️ 대상 부재 | mcp-manifest-json · sandbox-control-endpoint · storeos-scoped-credentials-json | 대상이 없어 값을 만들 수 없다", :220-221 "샌드박스 제어 서비스. Cloud Run Jobs 기반으로 짓기로 정했으나 미착수다". scripts/ops/emit_github_variables.py:66-82 (SANDBOX 4종 + RUNTIME_LIVE_DEPENDENCY_PROBES_JSON 파생 불가 사유). docs/runbooks/key-rotation-20260815-leak.md:69.
  - 검증자 정정: 한 가지만 정밀하게 한다. 조립 자체는 실제로 도는 서비스를 요구하지 않는다 — `_prod_env()` 의 SANDBOX_CONTROL_ENDPOINT 값은 `https://sandbox.invalid` 다. 진짜 차단은 두 겹이다. 첫째, backend-deploy.yml 이 SANDBOX_ENABLED=true 를 하드코딩하므로 끌 수 없다. 둘째, SANDBOX_EXECUTION_PROFILES_JSON 과 RUNTIME_LIVE_DEPENDENCY_PROBES_JSON 은 워크플로가 jq 로 계약을 검사하므로 임의값이 거부된다.

- [ ] **[secret-11] LANGFUSE 변수 3개가 배포 필수인데 self-host Langfuse 가 아직 없다**
  - 🔴 차단 · 외부 인프라 · Langfuse 구축 2~3일 또는 필수 목록에서 제외 0.5일
  - 남은 것: `backend-deploy.yml` 의 필수 변수 목록에 `LANGFUSE_OTLP_ENDPOINT`·`LANGFUSE_PUBLIC_KEY`·`LANGFUSE_OTLP_HOSTS` 셋이 들어 있고, 하나라도 비면 배포가 종료된다. 그런데 self-host Langfuse 는 아직 배포되지 않았으므로 그 URL 과 키가 존재하지 않는다. 따라서 둘 중 하나를 해야 한다. 하나는 Langfuse 를 실제로 세우는 것이고, 다른 하나는 세 변수를 필수 목록에서 빼는 것이다. 다만 관측 정본이 self-host Langfuse 하나로 정해져 있으므로 빼면 트레이스가 어디에도 가지 않는다. 되살릴 때는 `langfuse-secret-key` 를 네 등록부에 함께 되살리고 `OTEL_EXPORTER_OTLP_ENDPOINT` 도 같은 배포에서 설정해야 한다.
  - 근거: .github/workflows/backend-deploy.yml:148 (required 목록에 세 이름), :154-157 (빈 값이면 `exit 1`), :664 (`OTEL_EXPORTER_OTLP_ENDPOINT=${LANGFUSE_OTLP_ENDPOINT}`). scripts/ops/emit_github_variables.py:61-65 "self-host Langfuse 가 아직 배포되지 않았다". test/unit/deploy/test_runtime_secret_parity.py:151-163 (`test_the_langfuse_secret_stays_out_until_langfuse_exists`).

- [ ] **[secret-12] 토스페이먼츠 키 2개는 상점 계약 뒤에만 얻는다 — 시크릿 키는 조립 필수다**
  - 🔴 차단 · 사업 판단 · 외부 대기 · 개발 0일
  - 남은 것: `PAYMENT_GATEWAY_API_KEY`(Secret Manager `payment-gateway-api-key`, `live_sk_` 모양)는 prod 조립이 요구하는 33개 키에 들어 있으므로 없으면 API 가 뜨지 않는다. 웹 빌드 변수 `NEXT_PUBLIC_TOSS_CLIENT_KEY`(`live_ck_` 모양)도 필요하고, 웹 배포 워크플로가 키 모양을 검사하므로 위젯 키를 넣으면 거부된다. 두 값 모두 토스 상점 계약과 개발자센터 발급이 선행이며 코드 작업은 남아 있지 않다. 요금·플랜 수치는 여전히 사람 결정이고, 청구 경로는 아직 코드에 없다.
  - 근거: 실행: `_prod_env()` 33개 키에 `PAYMENT_GATEWAY_API_KEY` 포함. scripts/ops/emit_github_variables.py:56-60. .github/workflows/web-deploy.yml:88-91 (`NEXT_PUBLIC_TOSS_CLIENT_KEY must be a Toss API client key (live_ck_/test_ck_)`). docs/operations/PRODUCTION_READINESS_20260903.md:223-226.

- [ ] **[secret-13] lab01-trusted-reviewer-keys 시크릿은 외부 노무사 서명 없이는 채울 수 없다**
  - 🔴 차단 · 사람 서명 · 외부 대기 · 개발 0일
  - 남은 것: 마이그레이션 Job 이 이 시크릿을 마운트하므로 값이 없으면 Job 이 서지 못한다. 값의 출처는 `docs/release/lab01/2026-approval.json` 인데 어느 브랜치에도 없고, README 는 독립 노무 전문가가 자신의 Ed25519 개인키로 서명해야 하며 그 개인키를 저장소·GitHub·GCP 에 올리지 않는다고 못박는다. 코딩 에이전트가 만들면 안 되는 값이다. 배포 워크플로도 `LAB_REVIEW_KEYS_SECRET_REF` 를 필수 변수로 요구한다.
  - 근거: docs/operations/HANDOFF_20260904_계정교체.md:198-201. docs/operations/PRODUCTION_READINESS_20260903.md:244-254. infra/terraform/envs/prod/main.tf:181-185 (`migration_only_secret_ids` 에 `lab01-trusted-reviewer-keys`). .github/workflows/backend-deploy.yml:146 (`LAB_REVIEW_KEYS_SECRET_REF` 필수).

- [ ] **[secret-2] 무작위 시크릿 4개를 만들어 주는 스크립트가 없다 — 사람이 직접 생성해 넣어야 한다**
  - 🔴 차단 · 시크릿 값 · 0.5일
  - 남은 것: `at-rest-key`·`storeos-phone-hash-pepper`·`outbox-dispatch-hmac-key`·`tool-receipt-hmac-key` 넷은 외부 발급처가 없는 무작위 값이고, 레포의 어떤 스크립트도 만들어 주지 않는다. `put_secrets.py` 가 다루는 것은 벤더 키 5개뿐이다. 넷 중 HMAC 키 둘은 유출 목록에도 있으므로 옛 값을 재사용하면 안 되고 새 난수여야 한다. 인계 문서가 적은 파이프 형태 명령을 사람이 네 번 실행해야 한다.
  - 근거: docs/operations/HANDOFF_20260904_계정교체.md:170 "🙋 손으로 만든다 | at-rest-key · storeos-phone-hash-pepper · outbox-dispatch-hmac-key · tool-receipt-hmac-key | 무작위 값. **레포의 어떤 스크립트도 만들어 주지 않는다**(실측)". scripts/ops/put_secrets.py:35-45 (WANTED 튜플에 openai-api-key·deepseek-api-key·naver-client-secret·bizinfo-crtfc-key·ops-issue-tracker-token 5개만 있다).

- [ ] **[secret-3] 회전 B묶음 3건이 미완이고 그 값은 origin/main 히스토리에 그대로 살아 있다**
  - 🔴 차단 · 시크릿 값 · 0.5일 (HMAC 전환 확인 포함)
  - 남은 것: `OUTBOX_DISPATCH_HMAC_KEY`·`TOOL_RECEIPT_HMAC_KEY`·`STOREOS_SCOPED_CREDENTIALS_JSON` 셋은 아직 새 값으로 바뀌지 않았다. 런북이 이 셋을 살아 있는 키로 확인했고(`src/` 가 읽고 배포 설정에도 있다), 유출 파일 `.env.bak.20260815` 의 블롭은 커밋 `461b1ae0` 에 그대로 남아 `origin/main` 에서 도달 가능하다. 즉 추적 해제는 끝났지만 값의 유효성은 그대로다. HMAC 키를 바꾸면 옛 키로 서명된 영수증과 발송 기록이 검증에 실패하므로, 전환 시점에 미검증 항목이 없는지 함께 확인해야 한다.
  - 근거: docs/runbooks/key-rotation-20260815-leak.md:49-58,69 (표에 세 키가 살아 있다고 적고 체크박스가 비어 있다). 실행: `git rev-parse 461b1ae:.env.bak.20260815` → `cf14b36a92f3ffc53cf7148bb7cb57c1ecc74ba7`, `git cat-file -s` → `15540`. 실행: `git branch -r --contains 461b1ae` → `origin/main` 포함.

- [ ] **[secret-6] STOREOS_SERVICE_DSN — 조립이 prod 에서 요구하는데 배포 어디에도 공급자가 없다**
  - 🔴 차단 · 사업 판단 · 결정 0.5일 + 좁은 롤 선택 시 구현 1~2일
  - 남은 것: 결제 쓰기용 소유자 롤 DSN 이다. `build_onboarding_service` 가 prod 에서 이 값을 요구하는데(`billing_subscriptions` 에 app 롤은 SELECT 권한만 있다) 배포 워크플로도 Terraform 도 이 이름을 주지 않는다. 한 번 배선했다가 되돌렸는데, `storeos-migration-dsn` 은 migration 서비스 계정에만 grant 돼 있고 부트스트랩이 api 계정 접근을 명시적으로 회수하기 때문이다. 따라서 이것은 배선 누락이 아니라 권한 결정이다. 사람이 둘 중 하나를 골라야 한다. 하나는 api 서비스 계정에 마이그레이션 DSN 접근을 주는 것이고(컨테이너 폭발 반경이 소유자 롤로 넓어진다), 다른 하나는 `billing_subscriptions` 만 쓸 수 있는 좁은 DB 롤과 전용 시크릿을 새로 만드는 것이다(DB 롤 생성과 grant 마이그레이션이 필요하다). 그전까지 prod 온보딩·결제 경로는 조립 단계에서 거부된다.
  - 근거: test/unit/deploy/test_deploy_covers_prod_requirements.py:74-89 (`_REGISTERED_GAPS["STOREOS_SERVICE_DSN"]`). 실행: `uv run python -c "from test.readiness.test_prod_assembly import _prod_env; ..."` → 33개 키에 `STOREOS_SERVICE_DSN` 포함. 실행: `uv run python -m pytest test/unit/deploy/test_deploy_covers_prod_requirements.py -q` → 28 passed (즉 `test_the_registered_gaps_are_still_open` 이 통과했고, 그 단언은 이 공백이 **여전히 열려 있다**는 뜻이다).
  - 검증자 정정: '배포 워크플로도 Terraform 도 이 이름을 주지 않는다'는 틀렸다. 둘 다 준다 — 다만 **Job 에만** 준다. .github/workflows/backend-deploy.yml:502 가 grants-ingest Job 에, :982 가 automation-scheduler Job 에 `STOREOS_SERVICE_DSN=${MIGRATION_SECRET_REF}` 를 싣고, infra/terraform/modules/runtime/main.tf:122·164 가 같은 두 Job 에 같은 값을 건다. 실제 잔여 범위는 '공개 API 서비스 컨테이너가 service-role DSN 을 받지 못한다' 하나이며, RUNTIME_SECRET_MAP 에서 의도적으로 빼 둔 결과다. 또한 이름도 하나가 아니다 — src/infrastructure/batch_env.py:23 `SERVICE_DSN_ENV = ('STOREOS_SERVICE_DSN','STOREOS_MIGRATION_DSN')` 로 후보가 둘이므로, 필요한 것은 특정 이름이 아니라 api 컨테이너가 읽을 수 있는 소유자 롤 DSN 이다. 증거 하나도 틀렸다 — 해당 파일은 28개가 아니라 5개를 수집한다. 권한 결정이 남아 있고 prod 온보딩·결제 경로가 조립에서 거부되는 것은 사실이므로 blocks_launch 는 유지한다.

- [ ] **[secret-7] GitHub 변수 53개 중 실재 2개 — 배포 워크플로가 첫 검증 스텝에서 죽는다**
  - 🔴 차단 · 외부 인프라 · 파생 35개는 스크립트 1회 · 사람 입력 17개는 0.5일 (선행 항목 해소 후)
  - 남은 것: `backend-deploy.yml` 은 기본값 없이 변수 47개를 요구하고 하나라도 비면 즉시 종료한다. `web-deploy.yml` 은 11개를 요구하며 5개가 겹치므로 필요한 서로 다른 변수는 53개다. 실측하면 저장소 변수는 0개이고 `production` 환경 변수가 둘뿐이며, 그 둘의 값도 정지된 옛 프로젝트를 가리킨다. 35개는 `emit_github_variables.py` 가 Terraform 출력에서 파생하므로 `terraform apply` 이후 자동으로 채워지지만, 17개는 파생할 수 없어 사람이 직접 넣어야 한다. 같은 공백 때문에 `infra-drift` 워크플로가 매일 실패하고 있다.
  - 근거: 실행: `gh variable list --repo verydeeeeplearning/storemanager` → 빈 결과. 실행: `gh api repos/.../environments/production/variables` → `GCP_PROJECT_ID=store-os-prod` · `GCP_REGION=asia-northeast3` 둘뿐. .github/workflows/backend-deploy.yml:133-158 (required 47개 이름과 `exit 1`). 실행: `grep -ohE "vars\.[A-Z0-9_]+" .github/workflows/backend-deploy.yml | sort -u | wc -l` → 47. scripts/ops/emit_github_variables.py:51-98 (UNDERIVABLE 17개). 실행: `gh run view 33991651050 --log-failed` → `google-github-actions/auth failed with: the GitHub Action workflow must specify exactly one of "workload_identity_provider" or "credentials_json"`.

- [x] **[secret-14] PAYMENT_GATEWAY_WEBHOOK_SECRET 은 코드가 읽는데 어느 배포 설정에도 공급자가 없다** (PLAN_70 Phase 3 D-22에서 해소, 필요하면 git 이력에서 복원)
  - 코드 구현 · 0.5시간
  - 남은 것: `build_payment_gateway_adapter` 가 이 값을 읽어 결제 전송 계층의 자격증명으로 넘긴다. 그런데 이 이름은 Secret Manager 항목에도, 배포 워크플로의 runtime env 에도, GitHub 변수에도 없다. 빈 문자열로 떨어지므로 조립은 통과하고 실패가 드러나지 않는다. 토스 웹훅에는 서명이 없어 검증을 API 재조회로 한다는 조사 결과가 있으므로 실제로 쓰이지 않을 가능성이 높으나, 그 판단이 코드나 문서에 명시돼 있지 않다. 쓰지 않는 값이면 `.env.example` 에서 내리고, 쓰는 값이면 공급 경로를 만들어야 한다.
  - 근거: src/infrastructure/composition/parts.py:609 (`PAYMENT_WEBHOOK_SECRET_ENV = "PAYMENT_GATEWAY_WEBHOOK_SECRET"`), :645 (`(values.get(PAYMENT_WEBHOOK_SECRET_ENV) or "").strip()`). .env.example:247 (문서화됨). 실행: `grep -rn "PAYMENT_GATEWAY_WEBHOOK_SECRET" --include=*.yml --include=*.tf --include=*.sh .` → 히트 0건. 실행: `_prod_env()` 33개 키에 없음(조립 필수 아님).
  - 검증자 정정: 결함의 모양을 한 줄 더 좁힐 수 있다. parts.py:604-606 의 주석은 '셋이 함께 있어야 한다 — 벤더만 있고 자격증명이 없으면 설정했다고 믿는 미설정이 된다'고 적는데, :641 의 실제 분기는 `if vendor and api_key:` 로 둘만 본다. 즉 주석이 주장하는 불변식을 코드가 강제하지 않고, 그 어긋남이 이 값에 공급자가 없는데도 아무 신호가 나지 않는 이유다.
  - 처리(2026-10-08 PLAN_70 Phase 3 D-22): 위 '남은 것'과 '근거'는 조사 시점(2026-09-06)의 값이다. 사용자가 쓰지 않는 값으로 판단하는 쪽(선택지 A)을 정했다. 토스는 일반 결제 웹훅에 서명을 싣지 않으므로 `PAYMENT_GATEWAY_WEBHOOK_SECRET` 읽기(`parts.py`의 `PAYMENT_WEBHOOK_SECRET_ENV`와 전송 자격증명의 `webhook_secret`), `.env.example`의 해당 키, 그 값을 쓰던 `verify_webhook_signature`를 모두 지웠다. 전송 자격증명은 `api_key` 하나만 받으며, 환경에 이 값이 남아 있어도 전송에 실리지 않는다는 시험이 있다(`test_toss_billing_transport.py`의 `test_composition_hands_the_transport_the_api_key_and_nothing_else`). 검증자 정정이 짚은 주석과 분기의 어긋남(주석은 셋, 분기는 둘)은 주석을 '둘이 함께'로 고쳐 해소했다.

- [ ] **[secret-4] 회전 C묶음 DB 자격증명 3건은 GCP 이전이 끝나야 해소된다**
  - 외부 인프라 · GCP 이전에 종속 · 구 Supabase 암호 변경만 0.5시간
  - 남은 것: `STOREOS_APP_DSN`·`KP_DATABASE_URL`·`KP_APP_DATABASE_URL` 은 새 Cloud SQL 인스턴스와 새 지식 플레인 VM 을 세우면 자격증명이 새로 생기므로 별도 회전이 필요 없다는 것이 런북의 판단이다. 다만 이전이 끝날 때까지 구 Supabase DB 가 살아 있고 그 자격증명은 노출된 상태이므로, 구 DB 의 암호를 따로 바꾸는 작업이 남는다. 새 프로젝트에서 인스턴스를 다시 세워야 하므로 이 항목은 secret-1 에 종속된다.
  - 근거: docs/runbooks/key-rotation-20260815-leak.md:74-80 (C 절 체크박스 3개 전부 미체크). docs/runbooks/key-rotation-20260815-leak.md:118-119 "C 는 새 Cloud SQL 인스턴스 생성과 함께 해결되므로 GCP 이전에 묶여 있다".
  - 검증자 정정: 체크박스 3개가 비어 있는 것은 사실이지만, 이 항목 자체가 남긴 고유 작업은 '구 Supabase DB 암호 변경' 하나이고 그것은 신규 매장 오픈을 막지 않는다(보안 위생 작업이다). 새 자격증명은 새 Cloud SQL 을 세우는 순간 생기므로 실제 차단 요인은 secret-1 의 GCP 이전이며, 이 항목은 독립된 차단이 아니라 secret-1 의 중복 계상이다. 따라서 blocks_launch 는 false 로 내린다.

- [ ] **[secret-5] 회전 E묶음 — git 히스토리에서 유출 파일을 지울지 아직 정하지 않았다**
  - 사업 판단 · 결정 0.5시간 · 실행 선택 시 0.5일
  - 남은 것: 런북 E 절의 네 항목 중 둘은 끝났고(`_KNOWN_TRACKED` 예외 삭제, `git rm --cached`) 둘이 남았다. 하나는 Secret Manager 에 값을 넣는 것이고(secret-1 과 같은 작업이다), 다른 하나는 `git filter-repo` 로 히스토리에서 값을 지울지 정하는 결정이다. 모든 커밋 해시가 바뀌므로 대가가 크고, A~C 회전이 전부 끝나면 히스토리에 남은 값은 무효가 되므로 지우지 않는 선택도 성립한다. 지금은 B·C 가 미완이라 이 결정을 미룰 근거가 아직 없다.
  - 근거: docs/runbooks/key-rotation-20260815-leak.md:96-105 (E 절: 첫 항목과 마지막 항목이 미체크, 가운데 둘은 체크됨).

- [ ] **[secret-8] CI 저장소 시크릿이 4개뿐이고 회전 뒤에도 갱신되지 않았다 — 그런데 옛 키로 라이브 호출이 통과했다**
  - 시크릿 값 · 확인 0.5시간 · 재입력 0.5시간
  - 남은 것: 저장소 시크릿은 `DEEPSEEK_API_KEY`·`OPENAI_API_KEY`·`DISCORD_WEBHOOK_URL`·`DISCORD_TODO_WEBHOOK_URL` 넷뿐이고 갱신 시각이 각각 2026-08-19 와 2026-06-28 이다. 회전 A묶음은 2026-09-05 에 끝났다고 기록돼 있으므로, GitHub 에 저장된 값은 회전 이전 값이다. 그런데 2026-09-05 22:03 UTC 실행에서 provider 스모크가 그 값으로 통과했다. 따라서 두 문장 중 하나는 거짓이다. 하나는 런북의 '옛 키로 호출 시 거부됨' 이고, 다른 하나는 GitHub 시크릿이 옛 값이라는 추론이다. 어느 쪽이든 확인이 필요하고, 회전이 실제로 됐다면 네 시크릿을 새 값으로 다시 넣어야 한다.
  - 근거: 실행: `gh secret list --repo verydeeeeplearning/storemanager` → `DEEPSEEK_API_KEY 2026-08-19T01:23:21Z` · `DISCORD_TODO_WEBHOOK_URL 2026-06-28T14:02:32Z` · `DISCORD_WEBHOOK_URL 2026-06-28T12:39:36Z` · `OPENAI_API_KEY 2026-08-19T01:23:09Z`. 실행: `gh run view --job 101383263903 --log` → `2026-09-05T22:03:05Z MODEL_PROVIDER_SMOKE_PASS model=deepseek-v4-flash tokens=114 dimension=1536`. 대조 대상: docs/runbooks/key-rotation-20260815-leak.md:5-6,116 (A묶음 12개 · 2026-09-05 · 옛 키로 호출 시 거부됨).
  - 검증자 정정: 모순은 조사자가 적은 것보다 강하다. 회전 완료를 기록한 커밋 f32ceac0 은 2026-09-05 18:06 KST(09:06 UTC)인데, provider 스모크는 그로부터 약 13시간 뒤인 2026-09-05T22:03:05Z 에 2026-08-19 자 GitHub 시크릿으로 통과했다. 그리고 그 스모크는 DeepSeek 채팅과 OpenAI 임베딩을 **둘 다** 라이브로 호출한다. 따라서 '옛 키로 호출 시 거부됨' 기록은 최소한 이 두 키에 대해서는 성립하지 않는다.

- [ ] **[secret-9] live-adapter-checks 의 데이터플레인 잡이 매일 실패한다 — 시크릿 5개가 없고 환경 시크릿 하나는 도달 불가다**
  - 외부 인프라 · LAW_OC 등록 0.5시간 · KP 둘은 호스팅 이후
  - 남은 것: `live-data-plane` 잡은 `SUPABASE_URL`·`SUPABASE_SERVICE_ROLE_KEY`·`KP_DATABASE_URL`·`KP_APP_DATABASE_URL`·`LAW_OC` 다섯을 요구하는데 다섯 다 없어서 매일 첫 게이트에서 종료된다. 이 다섯 중 KP 둘은 GitHub 러너가 도달할 수 있는 호스팅 DB 가 생겨야 채울 수 있고, `LAW_OC` 는 한 번도 등록된 적이 없다. 또한 `live-adapter-checks` 환경에 `OPENAI_API_KEY` 가 등록돼 있으나 워크플로가 `environment:` 를 선언하지 않으므로 그 값은 어느 잡에도 도달하지 않는다. 즉 등록돼 있으면서 죽어 있는 시크릿이다.
  - 근거: 실행: `gh run view 33994765914 --log-failed` → `SUPABASE_URL is required for the live data-plane checks` 외 4줄, `Process completed with exit code 1`. 실행: `gh run list --workflow=live-adapter-checks.yml --limit 8` → 8회 연속 failure(2026-08-29 ~ 2026-09-05). 실행: `gh api repos/.../environments/live-adapter-checks/secrets` → `OPENAI_API_KEY 2026-08-19T01:08:10Z` 하나. .github/workflows/live-adapter-checks.yml:14-31 (environment 선언을 뺀 기록), :92-119 (live-data-plane 잡과 게이트).
  - 검증자 정정: '환경 시크릿 하나는 도달 불가다'는 사실이지만 배선 누락으로 읽으면 안 된다. .github/workflows/live-adapter-checks.yml:14-31 은 `environment:` 를 뺀 것이 2026-08-19 의 의도적 결정이고 그 근거(길이 진단으로 잰 대조군)를 적어 둔다. 즉 live-adapter-checks 환경의 OPENAI_API_KEY 는 고아 잔여물이며, 잡 실패의 원인은 그것이 아니라 레포 시크릿 5개의 부재다.

### 데이터 평면 이전 · 13건 (차단 5)

- [ ] **[data-plane-1] 프로덕션 Cloud SQL 인스턴스와 지식 플레인 VM 이 접근 불가 프로젝트에 있어 데이터 평면을 처음부터 다시 세워야 한다**
  - 🔴 차단 · 외부 인프라 · 사람 개입 0.5~1일 + 할당량 승인 대기(예측 불가)
  - 남은 것: 주 DB(Cloud SQL)와 지식 플레인 DB(GCE)는 `store-os-prod` 프로젝트에 만들어졌으나, 그 프로젝트의 소유 계정(`orchardlab1@gmail.com`)에 접근할 수 없다. 따라서 새 구글 계정과 새 프로젝트를 만들고, 결제 계정을 연결하고, Terraform 상태 버킷을 만든 뒤 `terraform apply` 로 리소스 57개를 다시 세워야 한다. Terraform 선언 자체는 완성돼 있으므로 이 작업은 코드 작성이 아니라 콘솔 조작과 대기다. 신규 계정은 기본 할당량이 낮아 Cloud SQL 이나 GCE 생성이 막히면 지원 요청과 대기가 추가된다.
  - 근거: docs/operations/HANDOFF_20260904_계정교체.md:12-24 (계정 3개 모두에서 `gcloud projects list --filter=projectId:store-os-prod` 가 실패하거나 빈 결과) · 같은 파일 41-45 ("옛 프로젝트를 지울 수 없다 … 이 문서에서 유일하게 되돌릴 수 없는 손해다") · infra/terraform/modules/data/main.tf:26-96(Cloud SQL), 100-176(GCE kp VM)
  - 검증자 정정: 핵심 주장(데이터 평면을 새 프로젝트에 다시 세워야 한다)은 유지된다. 다만 세 가지를 정정한다. 첫째, '리소스 57개'는 HANDOFF 산문의 값이고, `.infra/ledger.yaml:40-54` 는 2026-09-03 `terraform plan` 실측으로 **162개**(IAM 바인딩 67 · 관측 18 포함)를 적는다. 공수를 57 로 잡으면 3배 작다. 둘째, 같은 원장이 'apply 는 아직 0회다' 라고 적지만 커밋 `616c0fbc`(2026-09-04)가 지식 플레인 VM 을 실제로 세웠으므로 그 줄은 낡았다. 셋째, HANDOFF 자신이 §0 에서 '`invalid_grant` 는 대개 계정 상실이 아니라 리프레시 토큰 만료다 … 브라우저 로그인이 된다면 이 문서 전체가 필요 없다' 고 적는다. 즉 이 항목의 전제(계정 상실)는 아직 확정 사실이 아니며 나는 GCP 상태를 직접 확인할 수 없다. 그럼에도 '데이터베이스가 서야 한다' 는 잔여는 프로젝트 소속과 무관하게 성립한다.

- [ ] **[data-plane-2] 레포가 아직 죽은 프로젝트 id 를 가리키므로 여덟 자리를 새 값으로 바꿔야 한다**
  - 🔴 차단 · 코드 구현 · 0.5일
  - 남은 것: `terraform.tfvars` 와 `.infra/ledger.yaml` 이 `store-os-prod` 를 정본으로 고정하고 있고, 운영 스크립트 3개는 `PROJECT = "store-os-prod"` 를 모듈 상수로 박아 두었다. 두 프로젝트에 모두 접근할 수 있는 상태에서 그 스크립트를 돌리면 오류 없이 성공한 채로 옛 프로젝트에 값이 들어간다. 원장과 tfvars 의 일치는 센서가 강제하므로 한쪽만 고치면 그 자리에서 실패한다. 다음 교체를 대비해 세 스크립트가 원장을 읽게 바꾸는 작업도 함께 남아 있다.
  - 근거: infra/terraform/envs/prod/terraform.tfvars:8 `project_id = "store-os-prod"` · scripts/ops/provision_db_credentials.py:70 · scripts/ops/put_secrets.py:32 · scripts/ops/seed_structural_config.py:38 (모두 `PROJECT = "store-os-prod"`) · docs/operations/HANDOFF_20260904_계정교체.md:88-118
  - 검증자 정정: 사실이다. 다만 evidence 가 네 자리만 들었고 실제 여덟 자리는 `.infra/ledger.yaml`(project_id·billing_account·tfstate_bucket) · `terraform.tfvars:8` · `variables.tf:46,52`(VPC 이름 기본값 둘) · `backend.tf`(bucket) · `bootstrap-production.sh:4,8,9` · 운영 스크립트 셋이다. 여기에 **아홉 번째**가 있다 — `deploy/gcp/production.env` 는 추적되지 않고 `.example` 만 있는데 HANDOFF §4 의 부트스트랩 명령이 그 파일을 인자로 받는다. 센서 주장도 확인했다: `test_the_environment_pins_the_project_the_ledger_records` 가 실재하고 지금 초록이다(원장과 tfvars 가 둘 다 아직 죽은 id 라서 초록이다 — 한쪽만 고치면 그 자리에서 빨개진다).

- [ ] **[data-plane-3] 프로덕션에 적용해야 할 마이그레이션은 106건이며 계약 2건과 지식 플레인 4건이 별도로 있다**
  - 🔴 차단 · 외부 인프라 · 대상 DB 가 선 뒤 1시간
  - 남은 것: 상태 평면 마이그레이션은 `src/infrastructure/persistence/migrations/` 에 106건, 계약 SQL 은 `contracts/` 에 2건, 지식 플레인은 `kp_migrations/` 에 4건이다. PLAN_47 이 적은 73~74 는 낡은 수치이므로 그 숫자로 공수를 잡으면 안 된다. 상태 평면 106건과 계약 2건은 배포 워크플로가 전용 신원의 Cloud Run Job 으로 자동 적용하므로 코드 작업이 남아 있지 않고, 남은 것은 대상 데이터베이스가 서는 것뿐이다.
  - 근거: `ls src/infrastructure/persistence/migrations/*.sql | wc -l` → 106 · `ls src/infrastructure/persistence/kp_migrations/*.sql | wc -l` → 4 · contracts/ 2건(0048, 0087) · .github/workflows/backend-deploy.yml:432-448(migrate_storeos.py Job), 828(contract_runtime_executable_digest.py Job) · docs/plans/PLAN_47_app_delivery.md:65 이 스스로 "73개" 서술을 정정한다
  - 검증자 정정: 숫자 셋을 직접 세어 전부 일치했다(106 · 4 · 2). 한 가지만 보탠다: 계약 2건은 마이그레이션 스텝과 같은 자리에서 돌지 않는다. `.github/workflows/backend-deploy.yml:815` 의 'Activate the atomic post-drain executable-digest contract' 스텝이 100% 컷오버·드레인 뒤에 별도로 돌리므로, 배포가 중간에 멈추면 106 은 들어갔는데 계약 2건은 안 들어간 상태가 남는다.

- [ ] **[data-plane-4] LAB-01 노무 서명이 없으면 마이그레이션 Job 이 실행조차 되지 않는다**
  - 🔴 차단 · 사람 서명 · 외부 대기 · 개발 0일
  - 남은 것: 배포 워크플로는 `LAB_REVIEW_KEYS_SECRET_REF` 가 `이름:숫자버전` 형식인지 검사하고 아니면 배포를 중단한다. 따라서 `lab01-trusted-reviewer-keys` 시크릿에 버전이 없는 지금 상태에서는 마이그레이션 스텝에 도달하기 전에 워크플로가 죽는다. 임시로 자리표시자 버전을 넣으면 컨테이너는 뜨고 스키마 106건이 커밋된 뒤 규칙 적재에서 죽으므로, PLAN_47 §0.3 이 적은 "스키마는 최신인데 규칙만 미프로비저닝" 상태가 남는다. 두 경우 모두 필요한 것은 외부 노무 전문가의 Ed25519 서명(`docs/release/lab01/2026-approval.json`)과 그 공개키 keyring 이다.
  - 근거: .github/workflows/backend-deploy.yml:324-328 (`! "$LAB_REVIEW_KEYS_SECRET_REF" =~ ^[A-Za-z0-9_./-]+:[1-9][0-9]*$` 이면 exit 1) · scripts/db/migrate_storeos.py:174-185 (`apply_migrations` 뒤에 `provision_reviewed_lab01_rules`) · `ls docs/release/lab01/` → `2026-approval.json.example` 만 있고 실제 승인 파일이 없다
  - 검증자 정정: 기전을 코드로 확인했다. 워크플로 게이트도, 실행 순서도 적힌 그대로다. evidence 한 줄만 부정확하다 — `docs/release/lab01/` 에는 `.example` 말고도 `2026-review-package.json` 과 `README.md` 가 있다. 실제 승인 파일 `2026-approval.json` 이 없다는 요지는 맞다.

- [ ] **[data-plane-5] DRAFT 시드 2건은 적용 경로가 아예 없고 승인 번들 loader 로만 운영에 들어간다**
  - 🔴 차단 · 사람 서명 · 외부 대기 · 개발 0일
  - 남은 것: `labor_rate_set_2026.sql` 과 `holiday_calendar_2026.sql` 은 머리말이 스스로 "seeds/는 마이그레이션이 아니다" 라고 적었고, 이 두 파일을 실행하는 코드는 레포에 없다. 두 파일의 실제 역할은 검토 대상 digest 의 입력이며, 운영 적재는 `2026-review-package.json` 을 읽는 `provision_reviewed_lab01_rules` 가 담당한다. 확정에 필요한 것은 두 가지다. 첫째, 검토자가 자기 개인키로 서명한 `2026-approval.json` 을 커밋해야 한다. 둘째, 대응하는 공개키 keyring 을 `lab01-trusted-reviewer-keys` 시크릿에 넣어야 한다.
  - 근거: src/infrastructure/persistence/seeds/labor_rate_set_2026.sql:1-4 · src/infrastructure/persistence/seeds/holiday_calendar_2026.sql:1-4 · src/infrastructure/persistence/lab01_rules.py:24-38(LAB01_REVIEW_PATHS 가 두 시드를 digest 대상으로 포함), 376-495(labor_rate_set·holiday_calendar 적재) · docs/release/lab01/README.md:1-38(4단계 절차)
  - 검증자 정정: 맞다. 두 시드를 SQL 로 실행하는 코드가 레포에 없음을 전수로 확인했다 — `seeds/` 를 언급하는 파이썬은 `lab01_rules.py:37-38`(digest 대상)과 `test/unit/lab01/test_review_package.py:44-45` 둘뿐이다. 다만 effort '개발 0일'은 낙관이다. `review_target_sha256` 이 런타임에 14개 파일의 바이트로 다시 계산되므로(아래 missed 참조), 서명 뒤에 그 목록의 어느 파일이든 바뀌면 승인이 무효가 되어 외부 대기가 다시 열린다.

- [ ] **[data-plane-10] 운영 데이터베이스에서 RLS 와 테넌트 격리를 확인하는 장치가 배포 후에 없다**
  - 코드 구현 · 1일
  - 남은 것: 표 단위 `FORCE ROW LEVEL SECURITY` 를 단언하는 시험은 전부 CI 의 임시 `postgres:16` 컨테이너를 향해 돌고, 실제 Cloud SQL 을 향해 도는 검사는 없다. 운영에서 실행되는 확인은 `provision_production_app_role` 이 `app` 역할의 SCRAM 검증자와 무권한 속성을 되읽는 것 하나뿐이며, 그것은 역할 속성이지 표 단위 정책이 아니다. 이전 도구는 소유자 경로에서 FORCE 를 풀고 되돌린 뒤 복원을 재단언하지만, 그 재단언 역시 이전 트랜잭션 안에서만 돈다. 배포 뒤에 운영 DB 를 향해 한 번 도는 격리 확인 잡을 만드는 작업이 남아 있다.
  - 근거: .github/workflows/backend-tests.yml:128-144 (services.postgres image postgres:16, STOREOS_TEST_ADMIN_DSN 이 127.0.0.1:5433) · scripts/db/migrate_storeos.py:60-92(역할 속성만 되읽는다) · src/infrastructure/persistence/data_migration.py:235-262(복원 재단언은 이전 경로 안에 있다) · test/integration/test_supabase_to_cloudsql_migration.py:208-240
  - 검증자 정정: '운영에서 실행되는 확인은 역할 속성 되읽기 하나뿐이며 표 단위 정책이 아니다' 는 틀렸다. 배포 워크플로의 'Initialize LangGraph checkpointer schema and tenant RLS' 잡이 운영 DB 를 향해 `checkpoint_schema_ready` 를 돌리고, 그 질의는 `relrowsecurity AND relforcerowsecurity`, 테넌트 정책 본문(`storeos_checkpoint_thread_tenant` 포함), `app` 의 SELECT/INSERT/UPDATE/DELETE 권한, 그리고 `app` 이 `NOT rolsuper AND NOT rolbypassrls` 임을 **한 문장으로 단언**한다. 실패하면 배포가 죽는다. 즉 표 단위 FORCE RLS 검증이 운영에 이미 하나 있다. 정확한 잔여 범위는 '검증이 아예 없다' 가 아니라 '그 검증의 대상이 LangGraph 체크포인트 표 4개뿐이고, 나머지 애플리케이션 표(문서 기준 173개)로 넓히는 일이 남았다' 다.

- [ ] **[data-plane-11] 라이브 데이터 평면 CI 잡이 여전히 Supabase 와 개발 PC 의 kp-db 를 가리켜 영구히 실패한다**
  - 코드 구현 · 0.5일
  - 남은 것: `live-data-plane` 잡은 `SUPABASE_URL`·`SUPABASE_SERVICE_ROLE_KEY`·`KP_DATABASE_URL` 을 요구하는데, 그중 `KP_DATABASE_URL` 은 개발 PC 의 도커 컨테이너를 가리켜 GitHub 러너에서 도달할 수 없다. 잡 주석이 스스로 그 상태를 인정하고 있으며, 지금은 실패가 provider 스모크를 가리지 않도록 잡만 분리해 둔 상태다. 새 데이터 평면이 서면 이 잡의 대상을 새 kp VM 과 GCS 로 다시 겨눠야 한다. 겨누지 않으면 라이브 어댑터가 실제로 도는지 말해 주는 유일한 장치가 계속 비어 있다.
  - 근거: .github/workflows/live-adapter-checks.yml:82-90(주석: "지금 kp-db 는 개발 PC 의 도커 컨테이너다"), 92-128(env 와 필수 시크릿 게이트)
  - 검증자 정정: 맞다. 개수만 정정한다 — 게이트가 요구하는 시크릿은 3종이 아니라 **5종**이다(`SUPABASE_URL` · `SUPABASE_SERVICE_ROLE_KEY` · `KP_DATABASE_URL` · `KP_APP_DATABASE_URL` · `LAW_OC`). 주석이 스스로 상태를 인정한다는 서술과 잡 분리의 사유(영구 빨강이 provider 스모크를 가렸다)는 그대로 확인된다.

- [ ] **[data-plane-12] 런타임 시크릿 필수 목록이 아직 Supabase 3종을 요구해 데이터 평면 이탈이 끝나지 않는다**
  - 코드 구현 · PLAN_63 Phase C·E 기준 3일
  - 남은 것: 배포 워크플로의 `required` 배열이 `SUPABASE_URL`·`SUPABASE_PUBLISHABLE_KEY`·`SUPABASE_SERVICE_ROLE_KEY` 를 여전히 요구하고, 개수가 맞지 않으면 배포가 중단된다. 따라서 새 프로젝트에서도 Supabase 시크릿 3종에 값을 넣어야 컨테이너가 뜬다. PLAN_63 Phase E 가 이 3종 제거를 소유하지만 Phase C(웹 인증 교체)가 0%라 착수할 수 없다. 데이터 평면만 옮겨도 Supabase 의존이 0이 되지는 않는다는 뜻이다.
  - 근거: .github/workflows/backend-deploy.yml:305-317 (`required=(… SUPABASE_URL SUPABASE_PUBLISHABLE_KEY SUPABASE_SERVICE_ROLE_KEY …)` 와 개수 불일치 시 exit 1) · docs/plans/PLAN_63_supabase_exit_to_gcp.md:340-346(Phase C 0%, Phase E 0%)
  - 검증자 정정: `required` 배열과 개수 불일치 시 exit 1 은 코드 그대로 확인했다. 그러나 이것이 **출시를 막는다는 판정은 과장이다.** 세 가지 이유다. 첫째, 웹 인증이 아직 Supabase 이므로(PLAN_63 Phase C 0%) Supabase 는 어차피 살아 있어야 하고, 이 목록은 그 구조를 반영한 것이지 추가 차단이 아니다. 둘째, 노출됐던 키 3종 중 회전이 필요한 둘(`SUPABASE_SERVICE_ROLE_KEY`·`SUPABASE_SECRET_KEY`)은 이미 회전이 끝났다(런북 체크박스 [x]). 나머지는 설계상 공개 식별자다. 셋째, 새 프로젝트에서 해야 할 일은 시크릿 세 칸에 기존 값을 붙여 넣는 것이고 이는 분 단위다 — PLAN_63 Phase C·E 3일이 아니다. Supabase 3종 제거는 공급업체 축소 목표이지 매장을 여는 조건이 아니다.

- [ ] **[data-plane-13] 지식 플레인 VM 이 부팅 시점에 GitHub 에서 Apache AGE 를 빌드한다**
  - 코드 구현 · 1일
  - 남은 것: 기동 스크립트는 VM 안에서 `deploy/local/kp-db/Dockerfile` 로 이미지를 빌드하고, 그 Dockerfile 은 `github.com/apache/age` 를 `release/PG16/1.5.0` 브랜치로 클론해 컴파일한다. 즉 데이터베이스가 서는 조건에 Debian 저장소와 GitHub 의 가용성, Cloud NAT 의 송신 경로가 들어간다. 브랜치 이름은 가변 참조이므로 같은 레시피가 시점에 따라 다른 판을 만들 수 있고, 그 차이는 부팅 성공 여부가 아니라 확장 동작으로 드러난다. Artifact Registry 에 이미지를 미리 구워 두고 VM 은 pull 만 하게 바꾸는 작업이 남아 있다.
  - 근거: deploy/local/kp-db/Dockerfile:6-19 (`git clone --depth 1 --branch release/PG16/1.5.0 https://github.com/apache/age.git`) · infra/terraform/modules/data/kp_startup.sh.tftpl:92-101 (`docker build --pull -t "$IMAGE" "$RECIPE_DIR"`) · infra/terraform/modules/data/main.tf:145-160
  - 검증자 정정: 세 인용 다 실물과 일치한다(줄 번호만 미세하게 다르다: git clone 은 Dockerfile:12-13, docker build 는 kp_startup.sh.tftpl:99-101, metadata 지도는 main.tf:150-157). 위험의 크기만 한정한다 — 레시피 내용 해시가 이미지 태그이고 `docker image inspect` 로 건너뛰므로, 재빌드는 **VM 을 새로 세우거나 레시피를 고칠 때만** 일어난다. 즉 상시 부팅 의존이 아니라 재생성 시점의 의존이다. 그럼에도 지금이 바로 그 재생성 시점(data-plane-1)이라 실질적이다.

- [ ] **[data-plane-6] Supabase 이전 CLI 가 배포 이미지에 실리지 않아 문서가 정한 실행 경로로는 돌릴 수 없다**
  - 코드 구현 · 0.5일
  - 남은 것: `deploy/api/Dockerfile` 은 `scripts/` 를 파일 단위로만 복사하며 그 목록에 `migrate_supabase_to_cloudsql.py` 가 없다. 그런데 운영 문서는 "`store-os-migrate` Cloud Run Job 이 이미 만들어져 있으므로 그것을 쓴다" 를 실행 경로로 정해 두었다. Cloud SQL 은 사설 IP 전용이라 로컬에서 직접 붙을 수도 없으므로, 지금 상태로는 이전을 실행할 수단이 없다. Dockerfile 에 한 줄을 더하거나 별도 이미지를 만드는 작업이 남아 있고, 그 누락을 잡는 센서도 없다.
  - 근거: deploy/api/Dockerfile:15-25 (복사 목록에 bootstrap_storeos_runtime.py·contract_runtime_executable_digest.py·migrate_storeos.py·setup_storeos_checkpointer.py 등만 있고 migrate_supabase_to_cloudsql.py 는 없다) · docs/operations/REMAINING_WORK_20260903.md:224-227 · `grep -rn migrate_supabase_to_cloudsql test/` → 0건(센서 부재)
  - 검증자 정정: 확인했다. 네 개 Dockerfile 의 COPY 목록을 전수로 뽑았고 `migrate_supabase_to_cloudsql.py` 는 어디에도 없다. 센서 부재도 맞다 — 레포 전체에서 그 이름을 언급하는 파일은 PLAN_62, 스크립트 자신, 감사 문서 셋뿐이고 test/ 에는 0건이다. 참고로 `test/unit/deploy/test_gate_scope_covers_the_image.py`(신규, 미추적)가 같은 Dockerfile 파서를 쓰지만 묻는 것은 '실리는 파일이 타입 게이트 안에 있는가'이지 '실려야 할 파일이 실렸는가'가 아니므로 이 누락을 잡지 못한다.

- [ ] **[data-plane-7] Supabase 실데이터 이전 절차가 계획서 조각으로만 있고 계정 교체 이후로 낡았다**
  - 사업 판단 · 결정 후 0.5일(런북 작성) + 실행 1~2시간
  - 남은 것: 이전 절차의 정본에 해당하는 것은 `REMAINING_WORK_20260903.md` 그룹 6의 네 줄과 이전 스크립트의 머리말이며, `docs/runbooks/` 에는 이전 런북이 없다. 그 네 줄은 2026-09-03 기준이라 계정 교체(09-04) 이전을 전제하고, 지목한 실행 경로도 위 항목처럼 성립하지 않는다. 또한 프로덕션 사용자가 0명이므로 옮길 대상이 시연 데이터뿐인지, 그것을 옮길 가치가 있는지 자체가 아직 결정되지 않았다. 옮기지 않기로 정한다면 이 항목은 사라지지만, 그 결정을 명시적으로 기록해야 한다.
  - 근거: `ls docs/runbooks/` → dependency-failure.md · key-rotation-20260815-leak.md · security-incident.md (이전 런북 없음) · docs/operations/REMAINING_WORK_20260903.md:199-227(그룹 6 · 4단계) · scripts/db/migrate_supabase_to_cloudsql.py:1-26(사용법 머리말) · docs/plans/PLAN_63_supabase_exit_to_gcp.md:24-27(프로덕션 사용자 0명)
  - 검증자 정정: 맞다. 인용 위치만 하나 정정한다 — '프로덕션 사용자가 0명' 은 PLAN_63:20 이지 24-27 이 아니다. 그룹 6 은 199-206(표 4행)과 222-224(실행 경로)다.

- [ ] **[data-plane-8] 지식 플레인 데이터를 옮기는 작업을 소유한 항목이 없고 이전 도구는 그것을 다루지 못한다**
  - 사업 판단 · 결정 0.5일 + 재색인 실행(비용·시간 미산정)
  - 남은 것: 이전 도구의 `real_tables` 는 `schemaname='public'` 으로 고정돼 있어 AGE 가 쓰는 `ag_catalog` 와 그래프별 스키마를 목록에 넣지 못한다. 따라서 이 도구를 지식 플레인에 겨누면 그래프 전체가 누락된 채 "전부 일치" 로 보고될 수 있다. 실제로는 표 집합이 달라 거부되지만, 그것은 설계가 막는 것이 아니라 부수 효과다. 지식 플레인 데이터는 재색인으로 채우는 것이 유일한 경로이며, 그 재색인의 임베딩 비용과 대상 말뭉치를 정하는 일이 남아 있다.
  - 근거: src/infrastructure/persistence/data_migration.py:265-274 (`schemaname='public'` 고정, 상태 평면 여부를 확인하는 단언 없음) · docs/audits/production_readiness_20260903/migration.md §2 첫 항목("지식 플레인 데이터를 `storeos-kp-db` 로 옮기는 작업을 소유한 항목이 없다") · docs/operations/REMAINING_WORK_20260903.md:199-206(그룹 6 네 항목이 모두 Cloud SQL 대상)
  - 검증자 정정: 코드와 감사 양쪽을 확인했고 둘 다 맞다. 보탤 것은 감사가 제시한 세 고침 중 **두 개가 아직 열려 있다**는 점이다 — (1) 양쪽 DSN 이 상태 평면인지 확인하는 단언은 여전히 없고, (2) `lightrag[_]%` 제외가 아직 `real_tables` 안에 있어 '이 도구가 LightRAG 도 다룬다' 는 오독을 계속 유발한다. 셋째(지식 플레인 이전을 별도 항목으로 등재)만 이 조사로 등재되는 셈이다.

- [ ] **[data-plane-9] 지식 플레인 마이그레이션에 자동 실행 경로가 없어 사람이 IAP 터널로 돌려야 한다**
  - 코드 구현 · 0.5~1일
  - 남은 것: 배포 워크플로에는 `kp` 관련 스텝이 하나도 없고, `kp_migrations/` 4건은 운영자가 `provision_db_credentials.py kp` 를 로컬에서 실행할 때만 적용된다. 그 경로는 `roles/iap.tunnelResourceAccessor` 와 OS Login sudo 권한을 요구하며 프로젝트 소유자 계정으로만 성립한다. 다섯 번째 kp 마이그레이션을 추가하면 배포로는 적용되지 않고, 그 부재는 오류가 아니라 침묵으로 나타난다. Cloud Run Job 으로 승격하거나, 승격하지 않기로 한 것을 센서로 등재하는 작업이 남아 있다.
  - 근거: `grep -n "kp\|KP_MIGRATION" .github/workflows/backend-deploy.yml` → 체크포인터 잡 3줄만 나오고 kp 마이그레이션 스텝은 0건 · scripts/db/migrate_kp.py:26-30(실행 경로 서술: 운영은 provision_db_credentials.py 가 IAP 터널 안에서 부른다) · scripts/ops/provision_db_credentials.py:355-380
  - 검증자 정정: 맞다. 다만 잔여 범위가 조사자가 적은 것보다 넓다. Cloud Run Job 으로 승격하려면 워크플로 스텝만으로는 안 된다 — `scripts/db/migrate_kp.py` 는 **네 개 Dockerfile 어디에도 COPY 되지 않는다.** 따라서 그 파일 머리말이 적은 '운영: Cloud Run Job 으로 돌리려면 kp-database-url 을 KP_MIGRATION_DSN 으로 마운트한다' 는 지금 실행 불가능한 서술이다(data-plane-6 과 같은 함정이 kp 쪽에도 있다).

### 인증·온보딩 · 13건 (차단 8)

- [ ] **[auth-1] 웹 인증 표면 전체가 아직 Supabase다 (PLAN_63 Phase C 0%)**
  - 🔴 차단 · 코드 구현 · 2~3일
  - 남은 것: 웹의 로그인·세션·토큰 갱신이 전부 `@supabase/ssr` 위에 서 있고, 계획서가 만들기로 한 `web/lib/identity/*` 는 존재하지 않는다. 사용자 결정(2026-08-19)으로 Supabase 콘솔 실셋업을 폐기했으므로, 이 경로를 그대로 두면 실매장 사용자가 로그인할 공급자 자체가 없다. `lib/supabase/{client,server,proxy}.ts` 를 Identity Platform 클라이언트로 바꾸고 auth 경로 3개(callback·confirm·signout)와 `LoginForm`·`OAuthButtons` 를 함께 옮겨야 한다. 백엔드 전환과 반드시 같은 배포 묶음이어야 한다.
  - 근거: `ls web/lib/identity` → NO web/lib/identity · `ls web/lib/supabase` → client.ts, proxy.ts, server.ts · web/package.json:17-18 (`@supabase/ssr 0.12.0`, `@supabase/supabase-js 2.110.2`) · docs/plans/PLAN_63_supabase_exit_to_gcp.md:364 (`Phase C: 0%`)
  - 검증자 정정: 핵심 주장은 실측과 일치한다. 다만 '이 경로를 그대로 두면 실매장 사용자가 로그인할 공급자 자체가 없다'는 절은 조건부다. docs/operations/PRODUCTION_READINESS_20260903.md §12.1 이 인증 문을 'IDENTITY_PLATFORM_PROJECT_ID 또는 SUPABASE_* 세 개' 중 하나로 만들었고, 같은 절이 '그래도 지금은 채워야 한다'로 Supabase 를 채워 먼저 여는 길을 권한다. 따라서 auth-1 이 차단이 되는 것은 auth-10 의 결정이 Identity Platform 쪽으로 났을 때다.

- [ ] **[auth-10] Supabase 시크릿 3개를 채울 것인지 여부가 사용자 결정과 정면으로 충돌한다**
  - 🔴 차단 · 사업 판단 · 결정 즉시 · 개발 0일
  - 남은 것: 프로덕션 준비 문서는 배포 순서 5b 로 `supabase-url`·`supabase-publishable-key`·`supabase-service-role-key` 를 사용자가 채우라고 적고, 웹 배포 워크플로는 `NEXT_PUBLIC_SUPABASE_URL`·`NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` 가 비면 배포를 거부한다. 반면 사용자 결정(2026-08-19)은 Supabase 콘솔 실셋업 폐기다. 지금 여는 길(Supabase 값을 채워 먼저 뜬 뒤 나중에 이관)과 Phase C 를 먼저 끝내는 길 중 하나를 정해야 배포가 한 걸음도 나가지 못한다.
  - 근거: docs/operations/PRODUCTION_READINESS_20260903.md §12 표(supabase 3종 · 담당 🙋 사용자)와 §13 배포 순서 `5b Supabase 시크릿 3개를 넣는다` · .github/workflows/web-deploy.yml:70-79 (필수 변수 검사 목록에 두 값 포함)
  - 검증자 정정: 인용은 정확하나 한 가지를 좁혀야 한다. 2026-08-19 결정문의 대상은 'Supabase 콘솔 실셋업(PLAN_25 W0.6)'이고 적힌 사유는 'GCP 마이그레이션 때 다른 DB 로 이전할 예정이라 콘솔 작업이 무의미'로, 문면상 DB 를 겨냥한다. 인증을 금지한 문장은 아니다. 그럼에도 충돌은 실재한다. 콘솔 셋업 없이는 채울 anon 키·service role 키가 존재하지 않기 때문이다. 또한 readiness 문서는 이미 한쪽을 권하고 있다(§12.1 '그래도 지금은 채워야 한다'). 따라서 남은 것은 '무엇을 할지 모른다'가 아니라 '권고와 결정 중 어느 쪽을 따를지 사용자가 확정한다'다.

- [ ] **[auth-2] 매직링크는 신규 가입을 만들지 않고, 카카오 이메일 미동의 사용자를 이을 경로가 없다**
  - 🔴 차단 · 코드 구현 · 1.5~2일 (Phase C 안에 포함)
  - 남은 것: `LoginForm` 이 `shouldCreateUser: false` 로 보내므로 매직링크는 기존 사용자 전용이고, `/auth/confirm` 도 프로비저닝을 하지 않는다. 따라서 신규 점주는 OAuth 경로로만 가입할 수 있는데, 기본 공급자가 카카오 하나다. 카카오는 이메일 필수 동의에 비즈 앱 심사를 요구하고 사용자가 그 전환을 보류했으므로, 이메일 없이 들어온 계정을 초대·기존 계정과 이을 수단이 없다(Q63-04 열림). 로그인 직후 이메일을 받아 확인 메일로 검증해 계정에 잇는 화면과 서버 경로를 만들어야 한다.
  - 근거: web/components/LoginForm.tsx:31 (`shouldCreateUser: false`) · web/app/auth/confirm/route.ts:11-14 ("매직링크는 기존 사용자 전용…신규 가입은 /auth/callback") · docs/plans/PLAN_63_supabase_exit_to_gcp.md:118 (Q63-04 열림) · .env.example:81 (`NEXT_PUBLIC_OAUTH_PROVIDERS=kakao`)
  - 검증자 정정: 주장은 맞고, 실제로는 더 나쁘다. 배포 워크플로가 `NEXT_PUBLIC_OAUTH_PROVIDERS` 를 env 에도 `docker build --build-arg` 에도 넘기지 않으므로(.github/workflows/web-deploy.yml:37-55·118-121), 배포된 번들에서 `startableProviders(undefined)` 가 빈 배열을 돌려주어 카카오 버튼조차 그려지지 않는다. 즉 '신규 점주는 OAuth 경로로만 가입할 수 있다'가 아니라 현재 배포 구성에서는 가입 경로가 0개다.

- [ ] **[auth-3] Identity Toolkit 쓰기 권한(firebaseauth.users.update)이 어느 서비스 계정에도 없다**
  - 🔴 차단 · 외부 인프라 · 0.5일 (역할 id 확인 포함)
  - 남은 것: `IdentityPlatformAuthDirectory.assign_tenant` 가 `accounts:update` 를 호출하는데 그 권한을 담은 역할이 api·worker 서비스 계정에 붙어 있지 않다. 없으면 가입은 성공한 것처럼 보이고 다음 토큰부터 소속 클레임이 비어, 사용자는 로그인은 되는데 모든 tenant-scope 호출에서 막힌다. 사전 정의 역할 id 를 gcloud 로 확인한 뒤 `modules/identity` 에 api·worker 둘 다 붙여야 한다.
  - 근거: test/unit/deploy/test_identity_platform_layout.py:198-222 (`test_the_membership_write_still_lacks_its_iam_grant`, `assert "firebaseauth" not in identity_tf`) · `grep -rn firebaseauth infra/terraform/` → 0건 · src/infrastructure/auth/identity_platform_directory.py:69-104

- [ ] **[auth-4] `IDENTITY_PLATFORM_PROJECT_ID` 가 배포 워크플로에 실려 있지 않다**
  - 🔴 차단 · 코드 구현 · 0.5일
  - 남은 것: 이 값이 있으면 백엔드가 Identity Platform 검증기를 먼저 고르는데, 워크플로 어디에도 없어 배포된 백엔드는 계속 Supabase 검증기다. 반대로 웹 전환 없이 이 값만 실으면 전 사용자의 로그인이 거부된다. `backend-deploy.yml` 의 env·필수 목록·`runtime_env` 세 곳에 넣는 작업을 웹 전환(auth-1)과 같은 배포 묶음으로 처리해야 한다.
  - 근거: `Grep IDENTITY_PLATFORM_PROJECT_ID` 전체 히트: .env.example:55, docs 3건, test 4건, src/infrastructure/composition/parts.py:120·172 — `.github/workflows/` 히트 0건 · 결합 센서: test/unit/deploy/test_identity_platform_layout.py:225-260

- [ ] **[auth-5] Identity Platform 공급자 실등록과 실로그인이 한 번도 되지 않았다**
  - 🔴 차단 · 외부 인프라 · 사용자 30분 + 확인 1시간
  - 남은 것: Terraform 은 카카오·네이버 OIDC 를 선언하지만 `client_secret` 과 `response_type` 을 `ignore_changes` 로 콘솔에 넘긴다. 두 공급자를 code flow 로 바꾸고 시크릿을 넣는 작업, 개발자 콘솔에 콜백 주소를 등록하는 작업, 구글·애플 공급자를 추가하는 작업이 전부 남았다. 그 뒤 공급자 5종으로 실제 로그인을 한 번씩 해야 Q63-01 이 닫힌다.
  - 근거: infra/terraform/modules/identity/main.tf:159-187 (`ignore_changes = [client_secret, response_type]`) · 같은 파일 125 ("구글·애플은 여기에 없다") · docs/plans/PLAN_63:196-216 (Phase A GREEN 미완 체크박스 2개) · docs/operations/REMAINING_WORK_20260903.md:170-172 (5.1·5.2·5.3)

- [ ] **[auth-6] `auth_authorized_domains` 가 `["localhost"]` 뿐이라 프로덕션 도메인에서 로그인 리디렉트가 거부된다**
  - 🔴 차단 · 외부 인프라 · 0.2일 (도메인 확정 후)
  - 남은 것: Identity Platform 은 이 목록에 없는 도메인에서 온 로그인 리디렉트를 거부한다. 현재 값은 `localhost` 하나이므로 웹을 Identity Platform 으로 옮기는 순간(auth-1) 프로덕션 도메인에서 로그인이 전부 막힌다. 배포 도메인이 정해지는 시점에 tfvars 에 더하고 apply 해야 한다.
  - 근거: infra/terraform/envs/prod/terraform.tfvars:26-28 (`auth_authorized_domains = ["localhost"]`) · infra/terraform/modules/identity/main.tf:134 (`authorized_domains = var.auth_authorized_domains`)

- [ ] **[auth-7] GCP 계정 교체가 실행되지 않아 Phase A 의 apply 결과가 접근 불가 프로젝트에 있다**
  - 🔴 차단 · 외부 인프라 · 사용자 반나절 + 재적용 0.5일
  - 남은 것: PLAN_63 Phase A 는 2026-09-03 에 `apply` 38개 성공을 기록하지만, 그 대상 프로젝트 `store-os-prod` 는 소유 계정 토큰이 죽어 접근할 수 없고 Terraform 상태 버킷도 그 안에 있다. 인계 문서는 새 계정·새 프로젝트·새 상태 버킷으로 다시 시작하라고 적는데, tfvars 와 ledger 는 여전히 옛 project_id 를 가리킨다. 따라서 Identity Platform 리소스 3종은 새 프로젝트에서 처음부터 다시 세워야 한다.
  - 근거: docs/operations/HANDOFF_20260904_계정교체.md:9-24 (계정별 `invalid_grant`·빈 결과 표), 42-48 ("Terraform 상태… 버리고 새로 시작한다") · infra/terraform/envs/prod/terraform.tfvars:9 (`project_id = "store-os-prod"`) · .infra/ledger.yaml:65-66 (project_id: store-os-prod · billing_account orchardlab1 소유)
  - 검증자 정정: 두 가지를 덧붙여야 한다. 첫째, 인계 문서 자신이 §0 끝에서 '🔴 한 번 더 확인할 것. invalid_grant 는 대개 계정 상실이 아니라 리프레시 토큰 만료다. orchardlab1 으로 브라우저 로그인이 된다면 이 문서 전체가 필요 없다'라고 적는다. 따라서 '접근할 수 없다'는 확정 사실이 아니라 재확인이 남은 상태다. 둘째, PLAN_63:190 은 'apply 38개 성공'을 적지만 .infra/ledger.yaml:59 은 'apply 는 아직 0회다'로 적어 두 정본이 어긋난다. 어느 쪽이든 새 프로젝트에서 리소스를 다시 세워야 한다는 결론은 같다.

- [ ] **[auth-11] 네이버 로그인은 백엔드만 선언돼 있고 웹에 시작 경로가 없다**
  - 코드 구현 · 0.5일
  - 남은 것: Terraform 은 네이버 OIDC 공급자를 선언하지만, 웹 카탈로그는 네이버를 `custom-oidc` 로 두고 `startableProviders` 가 네이티브만 반환하므로 버튼 자체가 그려지지 않는다. 즉 env 로 켜도 네이버로는 로그인을 시작할 수 없다. 열려면 Identity Platform 용 시작 경로 구현이 Phase C 안에 함께 와야 한다.
  - 근거: web/lib/oauth-providers.ts:39·45 (`mechanism: 'custom-oidc'`), 74-84 (`startableProviders` 가 native 만 통과) · infra/terraform/modules/identity/main.tf:174-187 (네이버 OIDC 선언)

- [ ] **[auth-12] PLAN_63 헤더와 PLAN_00 등록부가 실제 코드보다 두 Phase 뒤처져 있다**
  - 코드 구현 · 0.2일
  - 남은 것: PLAN_63 헤더는 `Draft · 미착수`, PLAN_00 §1.1 은 `미착수 · 총 5 Phase · 7 개발일` 로 적지만, 커밋 3cdb2a7a 가 Phase B(백엔드 어댑터 3종·composition 배선·포트 계약 시험)와 Phase D(GCS 어댑터·runtime env 경로)를 이미 구현했고 같은 파일 §9 는 A 40%·B 85%·D 80% 로 적는다. 다음 작업을 등록부로 결정하면 이미 끝난 Phase 를 다시 잡게 된다. 헤더·등록부를 §9 와 맞추고 남은 코드 규모를 7 개발일이 아니라 Phase C·E 기준으로 다시 적어야 한다.
  - 근거: docs/plans/PLAN_63_supabase_exit_to_gcp.md:3 (`**Status** Draft · 미착수`), 5 (`Last Updated 2026-09-03`) vs 360-366 (`Phase A: 40%` / `Phase B: 85%` / `Phase D: 80%`) · docs/plans/PLAN_00_index.md:125 (`미착수 · 총 5 Phase · 7 개발일`) · `git show --stat 3cdb2a7a` 가 identity_platform_jwt.py(+168)·identity_platform_directory.py(+98)·identity_claims.py(+155)·composition.py(+109) 을 더한다

- [ ] **[auth-13] PLAN_47 의 '온보딩·인증 = src 내 0파일' 주장은 실측과 어긋난다**
  - 코드 구현 · 0.2일
  - 남은 것: PLAN_47 은 온보딩·인증을 그린필드로 적고 `legal_holder`·`canonical_store`·`store_claim`·`entitlement`·`provisional` 이 각각 src 0파일이라고 주장한다. 실제로는 앞 세 이름만 0이고(그것도 PLAN_48 D10 이 테이블 8종을 없앤 결과이므로 '아직 안 만든 것'이 아니라 '만들지 않기로 한 것'이다), `entitlement` 는 src 파이썬 4파일 14건, `provisional` 은 10개 이상 파일 30건이며 온보딩 API 는 라우트 13개로 구현돼 있다. 이 문단을 근거로 온보딩 작업량을 잡으면 이미 있는 것을 다시 만들게 된다.
  - 근거: docs/plans/PLAN_47_app_delivery.md:25·40-41 (`🔴 그린필드 — src 내 0파일`) vs `grep -rn` 실측: legal_holder·canonical_store·store_claim 은 src/infrastructure/persistence/migrations/0074_onboarding_store_billing.sql:3-5 주석 1곳뿐 · entitlement 14건(feature_gate.py·entities/onboarding.py·api/onboarding.py·composition/parts.py) · provisional 30건 · src/infrastructure/api/onboarding.py 1,315줄에 라우트 13개(1165-1309)
  - 검증자 정정: 방향은 맞고 숫자 셋이 조금 어긋난다. provisional 은 '10개 이상 파일 30건'이 아니라 src 파이썬 14파일 27건이고, 온보딩 라우트는 13개가 아니라 14개다(`@router.` 데코레이터 1165·1182·1189·1198·1205·1231·1241·1250·1257·1264·1277·1289·1296·1308). entitlement 4파일 14건은 정확하다.

- [ ] **[auth-8] 멤버십을 회수하거나 역할을 바꾸는 writer 가 src 에 없다 (퇴사 처리 경로 부재)**
  - 코드 구현 · 1.5~2일
  - 남은 것: `tenant_memberships` 를 쓰는 곳은 초대 수락과 가입 프로비저닝 두 곳뿐이고, 상태를 `active` 로 올리는 UPDATE 만 있다. `staff.employment_status` 를 바꾸는 UPDATE 도 없다. 인가 판정은 `membership.status='active' AND staff.employment_status='employed'` 를 요구하므로, 그만둔 직원의 접근을 끊을 수단이 제품에 존재하지 않는다. 구성원 명부 화면도 읽기 전용이다. 회수·역할 변경 엔드포인트와 화면, 그리고 공급자 커스텀 클레임 갱신 호출이 함께 필요하다.
  - 근거: `grep -rn "tenant_memberships" src/ --include=*.py | grep -iE "insert|update|delete"` → invitations.py:585(INSERT), invitations.py:604(UPDATE status='active'), onboarding.py:1050(INSERT) 3건뿐 · `grep -rn "UPDATE staff " src/` → onboarding.py:983(phone_hash)뿐 · src/infrastructure/api/schedules.py:989-996 (두 조건을 AND 로 요구) · web/lib/member-roster.ts (명부 조회만)
  - 검증자 정정: 잔여 범위 자체는 정확하고, 오히려 근거가 하나 더 있다. test/security/test_dispatch_revoked_membership.py:188-193 의 `test_approve_then_membership_revoked_has_zero_effect` 는 회수를 재현하려고 테스트가 직접 `UPDATE tenant_memberships SET status='revoked'` 를 친다. 즉 제품 경로가 없다는 사실이 테스트 코드에 드러나 있다. 다만 blocks_launch 는 false 로 내린다. 회수 부재는 개점 자체를 막지 않고 첫 퇴사 시점에 비로소 문제가 되며, 그때까지는 직접 SQL 로 우회할 수 있다. 따라서 개점 차단이 아니라 개점 직후 반드시 메워야 하는 결함이다.

- [ ] **[auth-9] 실제 로그인 경로를 한 번도 검증하지 않는다 — 모든 E2E 가 테스트 세션 쿠키로 우회한다**
  - 코드 구현 · 1일
  - 남은 것: live·demo E2E 는 전부 `/api/test/session` 이 발급하는 HMAC 쿠키로 시작하므로, 매직링크 발송·OAuth 콜백·세션 갱신 코드는 어느 테스트도 지나지 않는다. 계획서가 예고한 `e2e/auth-providers.spec.ts` 와 `web/lib/identity/*.test.ts` 는 아직 없다. 이대로 열면 첫 실사용자가 로그인 경로의 첫 검증자가 된다.
  - 근거: `find e2e -name "*.spec.ts"` 결과에 auth 관련 spec 없음 · e2e/live/fixtures/auth.setup.ts:34 (`POST ${baseURL}/api/test/session`) · e2e/live/tests/05·08·13·14 spec 이 같은 경로 사용 · docs/plans/PLAN_63:270-273 (Phase C RED 미착수)
  - 검증자 정정: 사실관계는 맞다. 다만 blocks_launch 는 false 로 내린다. auth-5 가 이미 '공급자 5종으로 실제 로그인을 한 번씩 한다'를 사람 개입 항목으로 요구하므로, 개점 게이트는 그 수동 확인이 충족한다. 자동화된 auth 스펙은 회귀를 막는 장치이지 개점을 여는 조건이 아니다. 또한 PLAN_63:167 이 '대역으로는 이 이관을 검증할 수 없다'고 적어, 이 항목이 요구하는 것의 절반은 자동 테스트가 아니라 실토큰 확인이다.

### 과금·결제 · 12건 (차단 7)

- [ ] **[billing-1] 정기 청구(실제 과금) 경로가 코드에 전혀 없다 — 빌링키만 받고 돈은 한 번도 청구하지 않는다**
  - 🔴 차단 · 코드 구현 · 5~8일
  - 남은 것: 토스 전송에는 발급(`ISSUE_PATH`)과 삭제(`REVOKE_PATH`) 두 경로뿐이고, 빌링키로 금액을 승인하는 호출(`POST /v1/billing/{billingKey}`)이 없다. 포트(`PaymentGatewayPort`)에도 charge 계열 연산이 없어 계약부터 넓혀야 한다. 따라서 지금 배포하면 점주는 카드를 등록하고 유료 기능이 열리지만 요금은 영원히 청구되지 않는다. 남은 것은 청구 연산의 포트 추가, 주문번호·금액 생성, 결제 이력 표, `next_billing_at` 갱신, 월 주기 스케줄러(Cloud Scheduler 잡)까지다.
  - 근거: src/infrastructure/drivers/toss_billing.py:61-62 (ISSUE_PATH·REVOKE_PATH 둘뿐) · src/domain/interfaces/ports/onboarding.py:106,114,118,129 (포트 연산 = setup/register/register_method/cancel) · web/lib/toss-billing.ts:30-32 "청구 경로는 아직 코드에 없다" · src/infrastructure/api/onboarding.py:823 `state = BillingState.ACTIVE if registration.opens_the_gate else ...` (발급 성공만으로 활성화) · `grep -n 'scheduler jobs create' .github/workflows/backend-deploy.yml` → grants/tick/dossier/observation/automation 5종, 청구 잡 0건 · `nextBillingAt` 소비자 = web/lib/api/generated.ts:276 타입 선언 1건뿐(렌더 0건), 기록자 0건
  - 검증자 정정: 핵심 주장은 전부 사실이다. 다만 evidence 한 줄이 실제보다 좁게 적혔다 — `next_billing_at` 은 백엔드가 이미 읽어 API 로 내보낸다(onboarding.py:859 SELECT, :878 `nextBillingAt=row[...]`, DTO 필드 :259). 기록자가 0건인 것은 맞고 화면 렌더도 0건이다. 청구 경로 부재는 레포의 운영 문서도 같은 말을 한다(PRODUCTION_READINESS_20260903.md:224 '청구 경로는 아직 코드에 없고, 지금 열린 것은 결제수단 등록·해지까지다').

- [ ] **[billing-10] 유료 서비스 약관·환불규정·자동결제 동의 항목이 없고, 사업자 정보 표기도 없다**
  - 🔴 차단 · 법무 · 문안 확보=외부 대기 · 개발 0.5일
  - 남은 것: 동의 항목은 서비스 이용약관·개인정보 수집·만 14세·마케팅 넷뿐이고 유료 결제·자동결제·환불에 관한 항목이 없다. 게다가 약관 버전이 `draft-` 접두사라 코드가 스스로 미확정임을 표시하고 있다. 웹에는 사업자등록번호·통신판매업 신고번호를 적는 푸터도 없는데, 이 표기는 전자상거래법상 의무이자 PG 심사에서도 확인되는 항목이다. 남은 것은 유료 약관·환불규정 문안 확보(법무·외부), 정기결제 동의 항목 추가, 사업자 정보 표기 화면 추가다.
  - 근거: web/lib/consent-terms.ts:27 `CONSENT_VERSION = 'draft-2026-08-17'` · web/lib/consent-terms.ts:40-67 (동의 항목 4개 — service_terms·privacy_collection·age_14_or_over·marketing_messages) · `grep -rn '이용약관|환불|청약철회|사업자등록번호|통신판매업' web/app web/components web/lib --include=*.tsx --include=*.ts` → 결제·환불 관련 표기 0건(히트는 전부 고객문의 라벨과 동의 라벨) · `find web/app -ipath '*terms*' -o -ipath '*legal*' -o -ipath '*privacy*'` → web/app/consent-terms 하나뿐

- [ ] **[billing-5] 요금·플랜 수치가 코드·DB 어디에도 없다 — `plan_ref` 라벨만 오간다**
  - 🔴 차단 · 사업 판단 · 가격 결정=사업 판단(외부 대기) · 배선 개발 1~2일
  - 남은 것: `billing_subscriptions` 스키마에 금액 컬럼이 없고, 웹이 보내는 값은 `plan_standard`(실 경로)·`plan_dev`(모의 경로) 라벨뿐이다. 비용 산식 함수는 도메인에 있으나 production 호출자가 0건이고 인자를 전부 밖에서 받으므로 가격을 담고 있지 않다. 기획서 §15.1 의 표(본사 30만원 / 60만원+지점 5천원)는 draft 로 명시돼 있다. PLAN_00 은 최종 가격을 '운영 중 결정'으로 남겼지만, 결제창을 여는 순간 금액 고지 없이 카드를 받게 되므로 출시 전에는 숫자가 있어야 한다. 남은 것은 가격 확정(사업 판단)과 그 숫자를 플랜 정의·화면 고지·청구 금액 셋에 배선하는 일이다.
  - 근거: src/infrastructure/persistence/migrations/0074_onboarding_store_billing.sql:60-73 (금액 컬럼 없음, 주석 "요금·플랜 수치는 B1 소관") · web/lib/toss-billing.ts:34 `SUBSCRIPTION_PLAN_REF = 'plan_standard'` · web/components/BillingPanel.tsx:141 `planRef: 'plan_dev'` · web/components/BillingPanel.tsx:174-177 "이용 요금은 확정되는 대로 이 화면에서 안내해 드립니다" · src/domain/services/release_gates.py:159-188 `monthly_cost_model` — `grep -rn 'monthly_cost_model' src test` 결과 호출자는 test/unit/test_cost_model.py 하나뿐 · docs/specs/내가게매니저_제품기획서_v1.0.md:564-575 (요금 표 + "실제 가격 포인트는 C4 에 따라 창업자 sign-off 전까지 변경 가능")
  - 검증자 정정: 전부 사실이다. 덧붙일 것 하나 — `plan_ref` 는 서버 검증이 전혀 없다. 클라이언트가 보낸 문자열이 그대로 `billing_subscriptions.plan_ref` 에 저장되고 도메인에 허용목록이 없다. 가격이 붙는 순간 요금제를 고르는 주체가 브라우저가 된다.

- [ ] **[billing-6] 유료 기능 API 가 결제 상태를 서버에서 확인하지 않는다 — 게이트가 읽기 모델과 화면에만 있다**
  - 🔴 차단 · 코드 구현 · 1~2일
  - 남은 것: 결제 상태를 읽어 판정하는 자리는 두 곳뿐이다. 하나는 `/v1/me/entitlements` 읽기 모델이고, 다른 하나는 `commit_store` 의 매장 확정 검사다. 유료 기능 자체의 엔드포인트(마진·재고·지원사업·고객문의)에는 결제 검사가 없다. 따라서 결제 후 매장을 확정한 테넌트가 구독을 해지하거나 연체에 들어가도 `/v1/finance/margins` 같은 경로는 그대로 응답한다. 해지 잠금을 단언하는 통합테스트는 HTTP 경계를 넘지 않고 도메인 함수를 직접 부르므로 이 공백을 보지 못한다. 남은 것은 유료 경로에 결제 상태 검사를 세우는 일과, 그것을 HTTP 경계에서 재는 센서다.
  - 근거: src/infrastructure/api/finance.py:1874-1889 (`/v1/finance/margins` 에 billing 검사 없음) · `grep -rn 'billing_state|BillingState|entitlement' src/infrastructure/api/` → 히트가 onboarding.py 한 파일뿐이며 판정은 :458(entitlements 읽기 모델)과 :742(commit_store)에만 있다 · test/integration/test_billing_cancellation_pg.py:113-119 `test_cancelling_locks_the_paid_features` 가 `evaluate_feature_access` 를 직접 호출한다(라우터를 지나지 않는다) · web/app/store/margin/page.tsx 에 entitlement 검사 0건 · ⚠️ 미대조: 실제로 해지 테넌트로 `/v1/finance/margins` 를 호출해 200 이 오는지는 실행으로 확인하지 않았고, 코드 경로 대조로만 판단했다
  - 검증자 정정: 사실이며 조사자가 적은 것보다 범위가 넓다. finance.py 에는 결제 상태뿐 아니라 `onboarding_state`·entitlement 검사도 0건이다(`grep -rn 'onboarding_state|COMMITTED|entitlement' src/infrastructure/api/finance.py` → 0건). 또한 유예기간 만료도 서버에서 강제되지 않는다 — status()가 `PAYMENT_REQUIRED` 라벨을 계산할 뿐(onboarding.py:420-427) 어떤 유료 API 도 그 값을 읽지 않는다. 따라서 새는 것은 '해지 테넌트'만이 아니라 '한 번도 결제하지 않고 D-day 를 넘긴 테넌트'까지다. 미대조 표기는 정직하지만, 코드 경로만으로도 게이트가 HTTP 경계에 없다는 것은 확정된다.

- [ ] **[billing-7] 토스페이먼츠 상점 계약·심사가 끝나지 않았다 — 실 키를 받을 출처가 없다**
  - 🔴 차단 · 외부 인프라 · 외부 대기(심사 수 영업일) · 개발 0일
  - 남은 것: 운영 문서가 남은 사람 몫으로 '토스 상점 계약 뒤 시크릿 키를 넣는다'를 적고 있고, 그 계약에는 사업자등록증·통신판매업 신고 등 서류 심사가 붙는다. 계약이 끝나야 `live_sk_…`(API 개별 연동 시크릿 키)와 `live_ck_…`(클라이언트 키)가 나온다. 개발 작업은 없고 순수 대기다. 다만 이것이 끝나기 전에는 billing-8(실 API 관통 검증)을 테스트 키로도 시작할 수 없다 — 테스트 키 발급 역시 토스 개발자센터 가입이 선행한다.
  - 근거: docs/operations/PRODUCTION_READINESS_20260903.md:223-226 "남은 것 (사람): 토스 상점 계약 뒤 API 개별 연동 시크릿 키(`live_sk_…`)를 `payment-gateway-api-key` 에 넣고, 클라이언트 키(`live_ck_…`)를 웹 빌드 변수 `NEXT_PUBLIC_TOSS_CLIENT_KEY` 에 넣는다" · docs/operations/REMAINING_WORK_20260903.md:237 "🙋 사용자 (09-04 추가) | `payment-gateway-api-key` | 토스페이먼츠 API 개별 연동 시크릿 키" · docs/operations/HANDOFF_20260904_계정교체.md:173 "🙋 콘솔에서 가져온다 | `naver-client-id` · `payment-gateway-api-key`"
  - 검증자 정정: 토스 상점 계약·심사가 끝났는지 아닌지는 레포 밖의 사실이라 여기서 확인할 수 없다. 제시된 evidence 셋은 전부 운영 문서의 산문 자기신고이며, 그중 확인 가능한 부분(실 키가 어디에도 없다)은 billing-8 과 같은 사실이다. 즉 이 항목은 billing-8 의 사유 설명이지 독립적으로 검증된 잔여 작업이 아니다. 항목을 유지하려면 토스 개발자센터 계정 상태를 사람이 확인해 근거를 남겨야 한다.

- [ ] **[billing-8] 결제 키 실값이 어디에도 없다 — 값이 없으면 API 도 웹도 뜨지 않는다**
  - 🔴 차단 · 시크릿 값 · 0.2일 (billing-7 완료 후)
  - 남은 것: 로컬 env 세 파일(.env·.env.local·web/.env.local) 어디에도 `PAYMENT_GATEWAY_API_KEY`·`NEXT_PUBLIC_TOSS_CLIENT_KEY` 행이 없다. 배포 쪽은 값이 없으면 조용히 넘어가지 않고 죽는다 — 백엔드는 조립에서 RuntimeError, 웹은 Docker 빌드에서 실패한다. 따라서 이 값이 들어가기 전에는 배포 자체가 성립하지 않는다. 남은 것은 Secret Manager `payment-gateway-api-key` 에 시크릿 키를, GitHub 변수 `NEXT_PUBLIC_TOSS_CLIENT_KEY` 에 클라이언트 키를 넣는 일이다. billing-7 이 선행한다.
  - 근거: `for f in .env .env.local web/.env.local; do grep -n '^PAYMENT_GATEWAY_API_KEY=|^NEXT_PUBLIC_TOSS_CLIENT_KEY=' $f; done` → 세 파일 모두 히트 0건(파일은 전부 존재) · src/infrastructure/composition/parts.py:651-659 `raise RuntimeError(f"APP_ENV=prod requires {…} for billing …")` · deploy/web/Dockerfile:59-60 `RUN test -n "$NEXT_PUBLIC_TOSS_CLIENT_KEY" || (echo … ; exit 1)` · .github/workflows/web-deploy.yml:73,88-96 (빈 값·모양 불일치 시 배포 중단)

- [ ] **[billing-9] 실 토스 API 에 한 번도 요청을 보내 본 적이 없다 — 전 경로가 대역 위에서만 초록이다**
  - 🔴 차단 · 코드 구현 · 0.5~1일 (테스트 키 확보 후)
  - 남은 것: 단위테스트 81건은 `httpx.MockTransport` 를 꽂아 돌고, live e2e 는 '개발용 모의 결제로 진행' 버튼을 눌러 백엔드 모의 어댑터를 탄다. 즉 토스 실 엔드포인트로 나가는 요청은 한 번도 없었다. 다른 벤더 연동에는 스모크 스크립트가 있는데(`scripts/checks/smoke_model_providers.py`) 결제에는 없다. 남은 것은 테스트 키(`test_sk_`/`test_ck_`)로 발급→삭제 왕복을 실제로 한 번 태우고, 그 결과를 스모크 스크립트로 남기는 일이다. 특히 `customer_key_for` 가 만드는 값이 토스 `customerKey` 규칙(2~50자·특수문자 포함)을 실제로 통과하는지, Idempotency-Key 가 헤더로 받아들여지는지가 실물에서만 확인된다.
  - 근거: src/infrastructure/drivers/toss_billing.py:146-147 docstring "테스트는 `httpx.MockTransport` 를 꽂는다" · e2e/live/tests/02-registration-completion.spec.ts:88 `page.getByRole('button', { name: '개발용 모의 결제로 진행' }).click()` · `ls scripts/checks/` → check_readiness_manifest.py·smoke_model_providers.py·smoke_okf_worker_assembly.py·terraform_gate.sh (결제 스모크 없음) · `grep -rln 'toss|payment_gateway' scripts/ --include=*.py` → 0건
  - 검증자 정정: 사실이다. 조사자가 근거로 든 단위 81건은 내가 직접 돌려 확인했다(81 passed) — 즉 '초록이지만 전부 MockTransport 위'라는 주장 자체가 실측으로 성립한다.

- [ ] **[billing-11] 결제 이력·영수증·세금계산서 표면이 전혀 없다**
  - 코드 구현 · 3~5일
  - 남은 것: 결제 이력을 담는 표가 마이그레이션 106개 어디에도 없고, `/settings/billing` 화면은 상태와 과금 대상 매장 수만 그린다. 다음 청구일 컬럼은 만들어졌지만 기록하는 곳도 그리는 곳도 없다. B2B 월 구독이라 세금계산서 요구가 들어오는데 발행 경로가 제품에 없다. 초기에는 토스 대시보드 조회와 수기 발행으로 버틸 수 있으므로 출시를 막지는 않지만, 첫 청구가 나가는 달에는 필요해진다.
  - 근거: `grep -rln 'CREATE TABLE.*payment|CREATE TABLE.*invoice|CREATE TABLE.*billing' src/infrastructure/persistence/migrations/` → 0074(구독 상태 표)와 0013(LAB-01, 무관) 둘뿐 · web/app/settings/billing/page.tsx:44 `<BillingPanel state={status.billingState} billableStores={status.billableStores} />` (이력·금액을 넘기지 않는다) · migrations/0076_billing_next_cycle.sql:12 `next_billing_at` 추가 — 기록자 0건, 렌더 0건
  - 검증자 정정: 결론은 사실이고 blocks_launch=false 판정도 타당하다. evidence 한 줄만 정정한다 — 마이그레이션 106개에서 결제·구독 표를 만드는 파일은 0074 하나다(0013 은 내 검색에서 잡히지 않았다).

- [ ] **[billing-12] 운영 배포가 토스 테스트 클라이언트 키(`test_ck_`)를 허용한다**
  - 코드 구현 · 0.1일
  - 남은 것: 웹 배포 워크플로의 키 모양 검증이 `live_ck_*` 와 `test_ck_*` 를 똑같이 통과시킨다. 따라서 운영 번들에 테스트 키가 박혀도 배포가 성사되고, 그때 화면은 정상으로 보이지만 실제 카드가 등록되지 않는다. 백엔드 시크릿 키가 `live_sk_` 인데 브라우저 키가 `test_ck_` 면 발급이 토스에서 거절되고, 그 거절은 화면에서 카드 문제로 읽힌다. 남은 것은 운영 배포에서 `live_ck_` 만 통과시키는 한 줄이다.
  - 근거: .github/workflows/web-deploy.yml:88-96 `case "${NEXT_PUBLIC_TOSS_CLIENT_KEY}" in live_ck_*|test_ck_*) ;; *) … exit 1 ;; esac` · web/lib/toss-billing.ts:49 `/^(test|live)_ck_[A-Za-z0-9_-]{8,}$/` (브라우저 쪽도 같은 이유로 둘 다 통과시키지만, 그쪽은 dev 겸용이라 의도적일 수 있다)

- [ ] **[billing-2] 결제 실패·연체(PAST_DUE) 방아쇠가 없다 — 그 공백이 테스트로 등재돼 있다**
  - 코드 구현 · 2~3일
  - 남은 것: 도메인 전이표에는 `ACTIVE →(PAYMENT_FAILED)→ PAST_DUE` 와 `DECLINED →(RETRY)→ PENDING` 이 이미 있지만, 이를 적용하는 infrastructure 호출자가 0건이다. 따라서 카드 만료·잔액 부족으로 정기청구가 실패해도 상태는 ACTIVE 로 남고 유료 기능이 계속 열린다. 남은 것은 재시도 정책(횟수·간격), 유예기간 길이, PAST_DUE 전이 기록, 점주 안내다. 이 항목은 billing-1(청구 경로) 뒤에만 성립한다.
  - 근거: test/integration/test_billing_cancellation_pg.py 마지막 테스트 `test_the_overdue_trigger_is_still_missing_and_that_gap_is_registered` — `src/infrastructure/` 안에서 `PAYMENT_FAILED` 를 쓰는 파일 집합이 `set()` 이어야 통과한다(등재된 공백) · src/domain/entities/onboarding.py:128-129 (전이는 존재) · `grep -rn 'transition_billing' src/infrastructure/` → onboarding.py:917 의 CANCEL 하나뿐
  - 검증자 정정: 코드 공백은 사실이다. 그러나 blocks_launch 를 true 로 둔 것은 과장이다 — PAST_DUE 전이를 발화시킬 사건(정기청구 실패)은 billing-1 이 없는 한 발생 자체가 불가능하다. 따라서 독립적인 출시 차단이 아니라 billing-1 과 같은 작업에서 함께 해야 하는 하위 항목이다. 조사자 본인도 '이 항목은 billing-1 뒤에만 성립한다'고 적었으므로 blocks_launch 는 false 가 맞다.

- [ ] **[billing-3] 결제 웹훅 수신 엔드포인트가 없다 — 우리 밖에서 일어난 결제 사건을 알 길이 없다**
  - 코드 구현 · 1~2일
  - 남은 것: `verify_webhook_signature` 는 payment_gateway.py 에 구현돼 있으나 production 호출자가 0건이고, `src/infrastructure/api/` 에 결제 웹훅 라우터 자체가 없다. 토스 웹훅에는 서명 헤더가 없어 API 재조회로 검증해야 하므로 이 함수는 토스에는 쓰이지도 않는다(2026-10-08 PLAN_70 Phase 3 D-22에서 이 함수와 그 설정값을 삭제했다). 그 결과 점주가 토스 쪽에서 빌링키를 삭제하거나(`BILLING_DELETED`) 결제 상태가 바뀌어도(`PAYMENT_STATUS_CHANGED`) 우리 `billing_subscriptions` 는 낡은 값을 들고 있게 된다. 남은 것은 수신 라우트, 재조회 검증, 재전송 방어, 상태 반영이다.
  - 근거: src/infrastructure/drivers/payment_gateway.py:254-280 (`verify_webhook_signature` 정의) · `grep -rn 'verify_webhook_signature' src/` → 정의 1건, 호출 0건 · `ls src/infrastructure/api/` → pos_webhooks.py·review_webhooks.py 는 있고 결제 웹훅 파일 없음 · src/infrastructure/drivers/toss_billing.py:22-23 "웹훅: 서명 헤더가 없다 … API 재조회로 검증해야 한다"
  - 검증자 정정: 코드 공백은 사실이고, 조사자가 놓친 배선 공백이 하나 더 있다 — `PAYMENT_GATEWAY_WEBHOOK_SECRET` 은 parts.py:609 와 .env.example:247 에만 있고 Terraform·배포 워크플로의 시크릿 등록부에는 `payment-gateway-api-key` 하나뿐이다(값 공급자 0건). 다만 blocks_launch 는 false 로 내린다 — 토스 웹훅에는 서명이 없어 어차피 API 재조회로 검증해야 하고, 빌링키 상태는 청구 시점의 응답으로도 알 수 있다. 웹훅은 billing-1 이 선 뒤에 붙일 보강이지 출시를 막는 자리가 아니다.
  - 처리(2026-10-08 PLAN_70 Phase 3 D-22): 결제 웹훅 수신 기능 자체(수신 라우트, 결제 조회 방식 재확인, 재전송 방어, 상태 반영)는 이 항목에 그대로 남는다. `verify_webhook_signature`는 삭제했으므로 위 근거의 `payment_gateway.py:254-280`은 더 이상 없다. 다른 결제사를 연결하면 그 결제사의 서명 방식에 맞춰 새로 쓴다. 토스 전송에는 결제 조회 연산이 없어(`issue`, `revoke`뿐) 웹훅 재조회 방식을 만들 때 연산을 하나 더해야 한다.

- [ ] **[billing-4] 환불·청약철회 실행 경로가 없다 — 해지는 상태만 바꾸고 돈을 되돌리지 않는다**
  - 코드 구현 · 2~3일
  - 남은 것: `cancel_subscription` 은 `billing_subscriptions.state` 를 CANCELLED 로 바꿀 뿐이고, 이미 청구한 금액을 되돌리는 코드가 레포에 없다. 결제 드라이버 어디에도 환불 연산이 없다. 전자상거래법상 청약철회·환불 규정을 고지하고 이행해야 하므로, 유료 구독을 여는 시점에는 최소한 일할 환불 또는 잔여기간 정책 하나가 코드로 서 있어야 한다. 남은 것은 환불 정책 결정, 토스 결제 취소 API 연동, 환불 이력 기록이다.
  - 근거: src/infrastructure/api/onboarding.py:917-922 (해지는 UPDATE state 만) · `grep -rni '환불|refund' src/infrastructure/drivers/payment_gateway.py src/infrastructure/drivers/toss_billing.py` → 0건 · `grep -rni 'refund' src/` 히트는 전부 customer_case(고객 문의 처리 코드 `REFUNDED_MANUALLY`)라 구독 결제와 무관하다
  - 검증자 정정: 환불 코드가 0건인 것은 사실이다. blocks_launch 는 false 로 내린다 — 되돌릴 청구 자체가 billing-1 없이는 발생하지 않고, 첫 달 환불은 토스 관제화면 수기 처리로 버틸 수 있다(조사자가 billing-11 세금계산서에 적용한 것과 같은 논리다). 대신 조사자가 '해지 경로 완료'로 분류한 자리에 지금 존재하는 결함이 하나 있다: 해지가 토스의 빌링키를 폐기하지 않는다. `BillingKeyPaymentGateway.cancel`(payment_gateway.py:177)이 `transport.revoke`(:189 → toss_billing.py:191)를 부르도록 구현돼 있는데 production 호출자가 0건이라, 해지한 뒤에도 토스에는 청구 권한이 살아 있다.

### 웹↔백엔드 결선 · 8건 (차단 3)

- [ ] **[web-wire-1] web-deploy.yml 이 한 번도 실행되지 않았고, 그것이 요구하는 GitHub 변수 11개가 레포에 하나도 없다**
  - 🔴 차단 · 외부 인프라 · GCP 새 프로젝트가 선 뒤 0.5일 (그 전에는 외부 대기 · 개발 0일)
  - 남은 것: 웹 배포 워크플로는 완성돼 있으나 실행 이력이 0건이다. 첫 스텝이 PROJECT_ID·REGION·WIF_PROVIDER·DEPLOY_SERVICE_ACCOUNT·WEB_RUNTIME_SERVICE_ACCOUNT·ARTIFACT_REPOSITORY·WEB_SERVICE·STOREOS_API_URL·NEXT_PUBLIC_SUPABASE_URL·NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY·NEXT_PUBLIC_TOSS_CLIENT_KEY 중 하나라도 비면 exit 1 로 끝나는데, 레포 변수 목록이 비어 있다. 따라서 지금 workflow_dispatch 를 눌러도 첫 스텝에서 죽는다. 새 GCP 프로젝트가 서서 emit_github_variables.py 가 값을 뽑아내고, 파생 불가 3개(NEXT_PUBLIC_SUPABASE_URL·NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY·NEXT_PUBLIC_TOSS_CLIENT_KEY)를 사람이 넣어야 한다.
  - 근거: 실행: `gh run list --workflow=web-deploy.yml --json databaseId,conclusion,createdAt` → `[]` (비교: backend-deploy.yml 은 1건 2026-07-13 failure). 실행: `gh variable list --json name` → `[]`. 코드: .github/workflows/web-deploy.yml:69-78 (11개 변수 루프, 빈 값이면 `missing required production configuration` 후 exit 1). scripts/ops/emit_github_variables.py:51-97 UNDERIVABLE 표에 NEXT_PUBLIC_SUPABASE_URL·NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY·NEXT_PUBLIC_TOSS_CLIENT_KEY·STOREOS_API_URL 이 사유와 함께 등재돼 있다.
  - 검증자 정정: 결론은 맞으나 세 가지를 정정한다. (1) 레포 변수는 0건이 맞지만 `production` **환경 변수는 2건 존재한다** — `GCP_PROJECT_ID=store-os-prod`, `GCP_REGION=asia-northeast3`. 다만 web-deploy.yml:31-36 이 스스로 '이 레포에서 environment 변수는 런타임에 빈 문자열이다(무료 플랜, 2026-08-19 실측)' 라고 적어 두었으므로 실효는 0이다. 게다가 `store-os-prod` 는 **계정 교체 전 프로젝트 id** 라 값이 남아 있는 편이 오히려 더 나쁘다(환경 스코프가 읽히는 순간 죽은 프로젝트로 배포를 시도한다). (2) 보고서가 적은 이름 11개는 워크플로 **내부 env 이름**이고 실제 GitHub 변수 이름은 `GCP_` 접두가 붙는다(`GCP_PROJECT_ID`·`GCP_WORKLOAD_IDENTITY_PROVIDER`·`GCP_DEPLOY_SERVICE_ACCOUNT`·`GCP_WEB_RUNTIME_SERVICE_ACCOUNT`·`GCP_ARTIFACT_REPOSITORY`·`GCP_WEB_SERVICE`). (3) `REGION`(`|| 'asia-northeast3'`)과 `WEB_SERVICE`(`|| 'store-os-web'`)는 기본값이 있어 절대 비지 않으므로, 사람이 실제로 채워야 하는 변수는 11개가 아니라 **9개**다.

- [ ] **[web-wire-2] 웹 인증이 아직 Supabase 이고 Identity Platform 교체(PLAN_63 Phase C)가 0% 다**
  - 🔴 차단 · 코드 구현 · 3~5일 (PLAN_63 은 2일로 잡았으나 Q63-04 카카오 이메일 미제공 사용자 경로가 온보딩 성립 문제라 늘어난다)
  - 남은 것: 백엔드는 IDENTITY_PLATFORM_PROJECT_ID 가 있으면 Identity Platform 으로, 없으면 Supabase 로 내려가는 단일 스위치를 갖췄다. 반면 웹은 비테스트 10파일 37참조가 전부 Supabase SDK 다. 사용자 결정(2026-08-19)으로 Supabase 콘솔 실셋업이 폐기됐으므로, 웹 로그인은 실동작 공급자가 없는 상태다. 남은 것은 lib/supabase/{client,server,proxy}.ts 를 lib/identity/* 로 교체하고, auth 경로 3개(callback·confirm·signout)와 LoginForm·OAuthButtons 를 고치고, 카카오가 이메일 동의를 주지 않은 사용자를 초대에 잇는 대체 경로(Q63-04)를 만드는 일이다. 그리고 백엔드와 웹을 같은 묶음으로 넘겨야 한다 — 한쪽만 넘기면 전 사용자의 로그인이 끊긴다.
  - 근거: docs/plans/PLAN_63_supabase_exit_to_gcp.md:364 `- Phase C: 0%`. web/lib/auth.ts:35,37,52,54 `isServerSupabaseConfigured()` + `supabase.auth.getClaims()`. 실행: `grep -rl supabase web/app web/lib web/components --include=*.ts --include=*.tsx | grep -v .test.` → 10파일, 참조 합 37. src/infrastructure/composition/parts.py:135-147 `_auth_token_verifier()` 가 IDENTITY_PLATFORM_PROJECT_ID 우선, 없으면 SupabaseJWTVerifier. 커밋 3cdb2a7a 메시지: "IDENTITY_PLATFORM_PROJECT_ID 를 배포에 아직 싣지 않는다. 웹이 Supabase 토큰을 보내는 동안 백엔드만 넘기면 전 사용자의 로그인이 끊긴다."
  - 검증자 정정: 실측치가 보고서보다 크다. `web/` 전체(테스트 제외)에서 supabase 를 참조하는 파일은 10개가 아니라 **13개**이고, 참조 합은 37이 아니라 **65**다(추가분: `web/lib/onboarding-bootstrap.ts`·`web/lib/operation-session.ts`·`web/lib/shell-identity.ts` 각 1건, 그리고 `web/lib/oauth-providers.ts` 13건). 즉 남은 범위는 과장이 아니라 오히려 축소 보고다. 백엔드 스위치는 단일 지점이 맞다.

- [ ] **[web-wire-3] PLAN40 기능 플래그 변수 2개가 비어 있어 게이트 기능 12종의 웹 표면이 전부 '준비 중' 으로 뜬다** (PLAN_70 Phase 2에서 커넥터 변수 `PLAN40_ENABLED_CONNECTOR_FLAGS`를 제거해 변수는 `PLAN40_ENABLED_FEATURE_FLAGS` 하나가 되었다)
  - 🔴 차단 · 사업 판단 · 결정 대기 · 결정 후 값 입력 0.5시간 (개발 0일)
  - 남은 것: 백엔드 미들웨어가 플래그 꺼진 경로에 503 feature_disabled 를 주고, BFF 가 그것을 manager_upstream_feature_disabled · retryable:false 로 번역해 화면에 '기능은 아직 열리지 않았습니다' 를 그린다. 어느 플래그를 켤지는 Terraform 출력에서 파생되지 않는 제품 결정이라 emit_github_variables.py 가 UNDERIVABLE 로 등재해 두었다. 두 변수(PLAN40_ENABLED_FEATURE_FLAGS·PLAN40_ENABLED_CONNECTOR_FLAGS)를 정하지 않으면 배포 자체가 거부되고, 'none' 으로 넘기면 체크리스트·근무표·근태정정·급여마감·마진·지원사업·발주·고객문의·사고·캠페인·대화가 전부 잠긴 채 뜬다.
  - 근거: 실행: `gh variable list --json name` → `[]`. .github/workflows/backend-deploy.yml:149,154-157 (PLAN40_ENABLED_FEATURE_FLAGS·PLAN40_ENABLED_CONNECTOR_FLAGS 가 비면 `::error::… is required` 후 exit 1). src/infrastructure/api/plan40_deploy_env.py:38-40,86-91 (`DISABLE_ALL = "none"`, 빈 문자열은 받지 않는다). scripts/ops/emit_github_variables.py:88-95 (두 변수의 UNDERIVABLE 사유: "어떤 기능을 켤지는 제품 결정이다 … 미설정은 false 로 접혀 BFF 라우트가 503 이 된다"). web/lib/feature-flags.ts:60-76 GATED_FEATURE_LABEL 12종.

- [ ] **[web-wire-4] 카카오 로그인 버튼이 프로덕션 이미지에서 사라진다 — NEXT_PUBLIC_OAUTH_PROVIDERS 가 빌드 경로에 없다**
  - 코드 구현 · 0.5일 (Supabase/Identity Platform 콘솔의 provider 활성화는 web-wire-2 에 딸린 별건이다)
  - 남은 것: OAuthButtons 가 process.env.NEXT_PUBLIC_OAUTH_PROVIDERS 를 읽고, 값이 비면 startableProviders 가 빈 배열을 준다. 이 키는 web/.env.example 과 루트 .env.example 에 kakao 로 문서화돼 있지만 deploy/web/Dockerfile 의 ARG 3개에도, web-deploy.yml 의 build-arg 3개에도 없다. NEXT_PUBLIC_* 은 빌드 시점에 번들에 박히므로 런타임 env 로 되살릴 수도 없다. 결과적으로 프로덕션 로그인 화면에는 매직링크만 남는다. Dockerfile 에 ARG·ENV·필수값 검사 한 줄씩, 워크플로에 env·build-arg 한 줄씩을 더하면 된다. 웹 env 문서화 센서는 '문서에 있는가' 만 보므로 이 공백을 잡지 못한다.
  - 근거: web/components/OAuthButtons.tsx:26 `startableProviders(process.env.NEXT_PUBLIC_OAUTH_PROVIDERS)`. web/lib/oauth-providers.ts:59 `if (!raw) return [];`. web/.env.example:36 `NEXT_PUBLIC_OAUTH_PROVIDERS=kakao`. deploy/web/Dockerfile:41-44 ARG 는 NEXT_PUBLIC_SUPABASE_URL·NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY·NEXT_PUBLIC_TOSS_CLIENT_KEY 셋뿐. .github/workflows/web-deploy.yml:119-121 build-arg 도 같은 셋뿐. test/harness/test_web_env_key_parity.py:70-77 은 '코드가 읽는 키 ⊆ web/.env.example' 만 단언한다.
  - 검증자 정정: 사실관계는 전부 맞다. 두 가지를 덧붙인다. (1) 웹이 읽는 NEXT_PUBLIC 키는 5개이고(`NEXT_PUBLIC_MOCK_BILLING`·`NEXT_PUBLIC_OAUTH_PROVIDERS`·SUPABASE 2종·TOSS), 빌드 경로에 없는 것은 2개다 — 다만 `NEXT_PUBLIC_MOCK_BILLING` 은 부재가 곧 올바른 프로덕션 동작(모의결제 숨김)이라 결함이 아니다. 실제 공백은 `NEXT_PUBLIC_OAUTH_PROVIDERS` 하나다. (2) 이 작업은 web-wire-2 와 겹친다 — `OAuthButtons.tsx` 는 Supabase SDK 로 `signInWithOAuth` 를 부르므로 Phase C 가 이 컴포넌트를 다시 쓴다. 지금 Dockerfile ARG 만 먼저 넣으면 절반은 재작업이 되므로 web-wire-2 와 같은 묶음으로 처리하는 편이 낫다.
  - 처리(2026-10-08 PLAN_70 Phase 3 D-38): 레포 안의 빌드 경로 공백은 고쳤다(커밋 `3cc14ae6`). `deploy/web/Dockerfile` 과 `.github/workflows/web-deploy.yml` 이 이 키를 빌드 인자로 받고, `scripts/ops/emit_github_variables.py` 가 사람이 값을 정할 변수 목록에 이 키를 적으며, 웹이 읽는 `NEXT_PUBLIC_*` 키가 빌드 경로에서 빠지면 `test/unit/deploy/test_web_public_env_reaches_the_build.py` 가 실패한다. 남은 일은 사람이 순서대로 한다. 먼저 Supabase 인증 콘솔에서 카카오 provider 를 켜고 카카오 개발자 콘솔에 콜백 주소를 등록한다. 다음으로 GitHub `production` 환경 변수 `NEXT_PUBLIC_OAUTH_PROVIDERS` 를 등록한다(예: `kakao`). 이 변수가 없으면 web 배포가 첫 검증에서 멈춘다. 마지막으로 web 배포 뒤 `/login` 에 버튼이 보이는지 확인한다. 따라서 체크박스는 그대로 둔다.

- [ ] **[web-wire-5] 실 백엔드를 관통하는 e2e 두 스위트가 CI 밖이라 결선 회귀를 아무도 잡지 못한다**
  - 코드 구현 · 출시 전 수동 1회 0.5일 · CI 잡 승격은 1~2일
  - 남은 것: CI 의 e2e 잡은 E2E_MOCK=1 로 fixture 스위트만 돌린다. 실 FastAPI·실 Postgres 를 세우는 스위트는 두 벌 존재하지만(e2e:live 15 spec, e2e:qa 49 화면 전수 스모크) 둘 다 사용자 결정으로 CI 에서 돌지 않는다. 따라서 BFF 프록시가 깨져도 CI 는 초록이다. 출시 전에 두 스위트를 최소 1회 수동 실행해 증거를 남기거나, CI 잡으로 승격해야 한다. 승격하려면 러너에 Postgres 서비스와 마이그레이션·시드 단계가 필요하다.
  - 근거: .github/workflows/e2e.yml:89-95 (`Run full app E2E`, env `E2E_MOCK: '1'`, `run: pnpm run e2e:test`). playwright.live.config.ts:28 "🔴 이 스위트는 CI 에서 돌지 않는다 (사용자 결정, 2026-08-20)". playwright.qa.config.ts:146,164,174 (uvicorn `run_local_dev_api.py` + `pnpm --dir web run dev` 에 `STOREOS_API_URL: QA_API_URL`). 실행: `ls e2e/live/tests/*.spec.ts | wc -l` → 15, `grep -c "route: '" e2e/qa/screens.manifest.ts` → 49. 이 기계에 playwright-report-live·playwright-report-qa 디렉터리 없음(마지막 실행 증거는 docs/operations/E2E_관통검증_리포트_20260820.md·docs/qa/report-20260824.md 두 문서뿐).
  - 검증자 정정: 수치와 결론은 전부 맞다(live 15 spec, qa 49 route, CI 는 E2E_MOCK=1 하나, 이 기계에 live·qa 리포트 디렉터리 없음 — `playwright-report`·`playwright-report-demo` 둘뿐). 다만 '아무도 잡지 못한다' 를 한 칸 좁힌다. 하네스가 **썩는 것**은 상시 pytest 센서가 잡는다 — `playwright.live.config.ts:30-32` 가 `test/unit/test_live_e2e_harness_contract.py` 를 완화책으로 지목하고, 그 센서는 문구가 아니라 배선(토큰 일치·포트·스크립트 존재)을 본다. 잡지 못하는 것은 **런타임 seam 회귀**(proxyManagerGet/proxyUpstream 이 실제로 백엔드에 닿는가)다.

- [ ] **[web-wire-6] 배포 스모크가 /login 200 만 확인해 BFF→백엔드 seam 을 한 번도 재지 않는다**
  - 코드 구현 · 0.5일
  - 남은 것: 무트래픽 후보 검증과 승격 후 검증이 둘 다 `/login` 이 200 인지만 본다. 그 화면은 로그인 전 정적 렌더라 STOREOS_API_URL 이 틀려도, 백엔드가 죽어 있어도 200 이 나온다. 즉 proxyManagerGet·proxyUpstream 은 여전히 '프로덕션 첫 사용자 요청이 곧 첫 실행' 이다. 후보 URL 에 대해 인증 없는 BFF 호출 하나를 더 찔러 502(도달 실패)와 401·503(도달 성공)을 구별하는 단계를 넣어야 한다.
  - 근거: .github/workflows/web-deploy.yml:172-180 (후보 검증 루프: `curl … "${url}/login"` 이 200 이면 exit 0), :195-197 (승격 후 같은 검사). docs/agents/e2e-control.md:256-262 "A(E2E)도 B(pytest)도 BFF 의 업스트림 호출을 실행하지 않는다 … proxyManagerGet/proxyUpstream 은 프로덕션 첫 요청이 곧 첫 실행이 된다". 같은 파일 :286-290 이 기대해야 할 3단(503 게이트 · 401 위조토큰 · 502 연결실패)을 이미 적어 두었다.
  - 검증자 정정: 보고서가 추론으로 남긴 '`/login` 은 로그인 전 정적 렌더라 백엔드가 죽어도 200' 을 직접 확인했다 — `web/app/login/page.tsx` 는 `searchParams` 하나만 읽고 `BrandMark`·`LoginForm`·`OAuthButtons` 를 그리며 업스트림 fetch 가 없다. 따라서 STOREOS_API_URL 이 틀려도, 백엔드가 죽어 있어도 200 이 나온다는 진술이 성립한다.

- [ ] **[web-wire-7] 정적 프로토타입 표면 3장과 링크 없는 프로토타입 라우트 18개가 프로덕션 번들에 그대로 실린다**
  - 사업 판단 · 라우트를 지우면 0.5일 · 남기기로 정하면 개발 0일
  - 남은 것: surfaces.ts 의 24키 중 21키는 실 백엔드 read 경로를 갖지만 tax·reports·agent-ops 는 대응 백엔드 경로가 0건인 정적 껍데기다. 더 중요한 것은 도달성이다 — 제품 항해에서 링크되는 것은 DEEP_SURFACES 6키(labor·monitoring·forecast·franchise·social·location)뿐이고, surfaces.ts 의 navigation 배열은 소비자가 0이어서 PLAN_70 Phase 2 W1 에서 지웠다. 나머지 18개 라우트는 URL 을 직접 쳐야 열리는 옛 프로토타입이며 owner·hq·policies·approvals 처럼 실제 제품 화면(/today·/settings/policy·/notifications/approvals)과 중복된다. 남길지 지울지를 정하고, 남긴다면 최소한 tax·reports·agent-ops 의 '데이터 없음' 표시가 실측처럼 읽히지 않는지 확인해야 한다.
  - 근거: web/lib/surfaces.ts:12-192 (24키), :194 `export const navigation`(PLAN_70 Phase 2 W1 에서 삭제) — 실행: `grep -rn "\bnavigation\b" web/app web/components web/lib` 결과가 전부 `next/navigation` import 라 이 배열의 소비자는 0. web/lib/live-feature-types.ts:42-45 LIVE_FEATURE_FETCHABLE 12키. web/app/[surface]/page.tsx:70-81 (policies·incidents·live 12·owner/hq 외에는 SurfaceClient 폴백). web/components/SurfaceClient.tsx:275,336,357,372,461 (approvals·staff·store-onboarding·consent·inquiries 는 fetch 로 실데이터를 받는다 → 정적 잔여는 tax·reports·agent-ops 3장). web/lib/deep-surfaces.ts:56-57 "tax·reports 는 여기 없다 — openapi 에 대응 경로가 0건인 정적 껍데기라 링크를 걸면 빈 화면으로 데려간다", :59-94 DEEP_SURFACES 6키. web/components/DeepSurfaceLinks.tsx:36 이 유일한 링크 생산자.
  - 검증자 정정: 세 수치를 직접 재서 전부 맞음을 확인했다. surfaces 키 24개(파이썬으로 객체 본문 파싱), `navigation` 배열의 소비자 0(레포 전체에서 `\bnavigation\b` 히트가 선언 한 줄뿐, 나머지는 `next/navigation`), `/${key}` 링크 생산자는 DeepSurfaceLinks.tsx:36 하나. 한 가지 덧붙인다 — `web/lib/surface-hub.ts` 가 24키 전부를 좌측 레일 탭에 매핑하지만 그것은 '들어왔을 때 어느 탭이 밝는가' 이지 **링크를 만들지 않는다.** 따라서 도달성 결론은 바뀌지 않는다.
  - 처리(2026-10-07 PLAN_70 Phase 2 GS): 사용자가 구 `[surface]` 표면의 제거를 결정해 `web/lib/surfaces.ts` 의 키 16개(`tax`·`reports`·`agent-ops`·`approvals`·`staff`·`consent`·`store-onboarding`·`inquiries`·`incidents`·`policies`·`reviews`·`campaigns`·`orders`·`grants`·`margin`·`schedule`)와 `SurfaceClient.tsx` 를 삭제했다. 지금 남은 키는 8개(라이브 화면 6장과 `owner`·`hq`)이다. 위 '24키', '18개 라우트', `LIVE_FEATURE_FETCHABLE 12키`, `SurfaceClient 폴백` 서술은 조사 시점(2026-09-06)의 값이다. 이 항목의 체크박스는 PLAN_70 소유자가 확인한 뒤 바꾼다.

- [x] **[web-wire-8] 직원 표면의 공석 지원·철회가 미배선이다 — 백엔드는 있고 BFF 라우트에 길이 없다** (PLAN_70 Phase 3 D-36에서 해소)
  - 코드 구현 · 1일
  - 남은 것: 직원 근무표 화면은 관련 공석을 보여 주지만 지원·철회 버튼이 없고, 더보기 화면이 그 사실을 PendingWiring 으로 정직하게 표시한다. 백엔드에 /v1/vacancies/{id}/responses/me 계약이 있으나 BFF 의 vacancies 라우트는 POST 를 detect 하나만 받고 나머지는 404 로 돌려보낸다. 응답 가능 여부와 질문 갈래가 별도 계약이라 반쪽으로 열면 누를 때마다 실패하는 버튼이 되므로, 계약 확인과 화면·BFF 배선을 함께 해야 한다.
  - 근거: web/lib/staff-nav.ts:86-93 `staffPending` 의 '공석 지원 · 철회' 항목과 사유("그 엔드포인트는 있으나(`/v1/vacancies/{id}/responses/me`) 응답 가능 여부·질문 갈래가 별도 계약이라 반쪽으로 열면 누를 때마다 실패하는 버튼이 된다"). web/app/api/vacancies/[[...operation]]/route.ts:21-27 POST 는 `detect` 만 처리하고 그 외는 `vacancy_route_not_found` 404. web/app/work/more/page.tsx:51-66 이 그 목록을 PendingWiring 으로 그린다.
  - 검증자 정정: 오히려 축소 보고다. 백엔드의 직원 자기응답 계약은 하나가 아니라 **넷**이다 — `GET /v1/vacancies/{id}/me`(자기 응답 상태), `POST /v1/vacancies/{id}/responses/me`, `POST /v1/vacancies/{id}/withdrawals/me`, `POST /v1/vacancies/{id}/objections/me`. BFF 는 이 넷 중 **하나도** 도달하지 못한다: GET 핸들러는 경로 조각 0개(목록)와 1개(상세)만 처리하므로 2조각인 `/{id}/me` 도 404 로 떨어지고, POST 는 `detect` 만 받는다. 따라서 남은 일은 '지원·철회 배선' 이 아니라 '자기응답 계약 4종의 BFF 라우팅 설계' 다.
  - 처리(2026-10-08 PLAN_70 Phase 3 D-36): 위 '남은 것'과 '근거'는 조사 시점(2026-09-06)의 값이다. 이후 자기응답 계약 4종이 BFF `web/app/api/vacancies/[[...operation]]/route.ts` 에 연결되었고(GET `/{id}/me`, POST `responses`·`withdrawals`·`objections`), 직원 화면 `/work/vacancies/[vacancyId]` 가 있으며, 근무표가 그 화면으로 들어가는 링크를 제공한다. 더보기 화면의 '준비 중' 절과 `staffPending`, `PendingWiring` 컴포넌트는 삭제했다. 이 항목의 체크박스는 PLAN_70 소유자가 확인한 뒤 바꾼다. PLAN_70 소유자가 2026-10-08에 BFF 의 네 분기(`web/app/api/vacancies/[[...operation]]/route.ts:29, 59-69`)와 직원 화면 `web/app/work/vacancies/[vacancyId]/page.tsx` 를 확인하고 체크박스를 바꿨다.

### 미배선 구현 · 13건 (차단 1)

- [ ] **[impl-red-1] readiness 매니페스트가 이미 통과하는 테스트를 아직 RED 라고 주장해 출시 주장을 막는다**
  - 🔴 차단 · 사람 서명 · 사람 0.1일 · 개발 0일
  - 남은 것: 매니페스트 항목 `prod_assembly_from_reviewed_artifacts` 가 `implementation_state: "awaiting_impl"` · `last_result: "blocked"` · `release_claim_allowed: false` · `blocking: true` 로 남아 있다. 그런데 그 테스트는 실제로 통과하고 레포의 `awaiting_impl` 마커는 0건이므로 그 주장에는 근거가 없다. 남은 일은 코드가 아니라 사람이 매니페스트 값 세 칸(implementation_state·last_result·blocking)을 뒤집는 일이다. PLAN_00_index §1.1 이 코딩 에이전트의 readiness 값 변경을 금지하므로 소유자(taehwan)가 직접 고쳐야 하며, 뒤집으면 blocking 공백이 LAB-01 둘만 남아 기술 게이트가 초록이 된다.
  - 근거: test/readiness/readiness_manifest.json 의 해당 항목 실측: implementation_state=awaiting_impl, last_result=blocked, release_claim_allowed=false, blocking=true. 대조 실행 `uv run pytest test/readiness/test_prod_assembly.py::test_prod_assembly_succeeds_with_reviewed_artifacts` → `1 passed in 34.01s`. 마커 대조 `uv run pytest -m awaiting_impl --collect-only` → `no tests collected (6803 deselected) in 15.94s`. 등재 사유는 test/harness/test_readiness_claims_match_the_tests.py:56-67.
  - 검증자 정정: 주장은 사실이며, 조사자가 제시한 근거보다 강한 강제력이 실재한다. 조사자는 이 항목이 '기술 게이트를 빨갛게 유지한다'고만 적었으나, 실제로는 **프로덕션 배포 자체가 막힌다**. `.github/workflows/backend-deploy.yml:14-21` 이 `backend-tests.yml` 을 `gate` 잡으로 호출하고 `deploy` 잡이 `if: needs.gate.result == 'success'` 이므로, `release-readiness` 잡이 실패하면 배포 잡이 건너뛰어진다. 그리고 판정 코드가 정적 필드를 직접 읽는다 — `src/domain/services/release_gates.py:232-244` 의 `static_ready` 는 `implementation_state == 'passing'` · `last_result == 'passing'` · `release_claim_allowed is True` 셋을 모두 요구하고, `fresh_ready`(테스트가 실제로 통과했는가)와 **AND** 로 묶는다. 즉 테스트가 통과해도 매니페스트 값이 그대로면 게이트는 빨갛다. 또한 조사자가 적은 '세 칸' 은 배포 게이트를 여는 데는 맞지만, 출시 주장(`release_claim_allowed`)까지 열려면 네 번째 칸도 필요하다.

- [ ] **[impl-cap-1] 에이전트 실행이 가능한 capability 5개 중 2개만 지시가 매핑돼 있고 나머지 셋은 이유가 서로 다르다**
  - 코드 구현 · peo02 관측 투영 3~5일 · lab01 은 외부 대기
  - 남은 것: 지시 매핑은 `mon03` 하나가 아니라 `mon03`·`exe01` 둘이다(2026-08-26 PLAN_58 Phase 6 에서 exe01 이 합류했다). 카탈로그가 에이전트 run 을 허용하는 capability 는 `exe01`·`lab01`·`mon03`·`peo01`·`peo02` 다섯인데, 매핑이 없는 셋의 사정이 다르다. `peo01` 은 F03 확정을 결정론 경로가 소유하므로 영구 제외이며 이것은 설계 결정이다. `lab01` 은 노무사 Ed25519 서명 게이트에 걸려 있다. `peo02` 는 지시문을 이미 썼으나 `_INSTRUCTIONS` 에 합류하지 못한 상태이고, 이유는 문구가 아니라 관측이다. 남은 선행 작업은 근무 예정과 출퇴근 기록을 `/store/operations/` 로 투영하는 것이다.
  - 근거: src/infrastructure/agents/instructions.py:154-163 의 `_INSTRUCTIONS` 는 mon03·exe01 둘, :165-169 의 `STAGED_EXECUTING_INSTRUCTIONS` 는 peo02 하나, :193 의 `EXECUTING_CAPABILITIES` 는 exe01 하나다. 실행 대조: `uv run python -c "..."` → agent_run_enabled ['exe01','lab01','mon03','peo01','peo02'], instruction-mapped ['exe01','mon03']. 관측 공백 대조: src/infrastructure/agents/persistence/observation_projection.py:186-188 이 `_OPERATIONS_KEY` 에 `manual_checks` 만 싣는다. `grep -rln schedule_assignments src/ deploy/ infra/` 는 instructions.py 한 곳만 돌려주므로 그 표는 실재하지 않는다.

- [ ] **[impl-cap-2] 기본 자동화가 두 capability 만 걸려 있어 나머지 셋은 실제로 돌지 않는다**
  - 코드 구현 · 선행 완료 후 0.5일
  - 남은 것: `default_automations.py` 는 `exe01` 과 `mon03` 둘만 기본 자동화로 선언한다. 따라서 매장이 생겨도 `lab01`·`peo01`·`peo02` 는 저절로 돌지 않는다. `peo01` 은 결정론 준비 경로가 별도로 소유하므로 문제가 아니지만, `peo02` 근태 확인과 `lab01` 노무 적격은 출시 시점에 자동으로 도는 기능이 아니다. 남은 일은 위 impl-cap-1 의 선행이 끝난 뒤 이 목록에 이름을 더하는 것이다.
  - 근거: src/domain/services/default_automations.py:73(capability="exe01")·:81(capability="mon03") 두 항목만 존재하고, :30-35 가 lab01·peo01·peo02 의 부재를 의도된 것으로 적는다. 실행 대조: `uv run python -c "..."` → agent_run_enabled 5개 대비 기본 자동화 2개.

- [ ] **[impl-donor-1] 도너 학습 절반 7모듈의 처분이 정해지지 않은 채 남아 있다**
  - 사업 판단 · 판정 1일 · 흡수 구현 시 3~5일
  - 남은 것: 소스 헬스 축의 감시 절반은 배선이 끝났으나 학습 절반 7모듈이 도달 불가로 남는다. `review_metrics` 는 처분 분포와 오적격률을, `refresh_criteria` 는 기각 패턴에서 기준 갱신 제안을 만드는데, 두 개념은 Store OS 가 이미 `eval_automation` 포트 뒤로 배정한 것과 겹친다. 지금 배선하면 평가 경로가 둘이 되므로, 이 일곱이 Langfuse 어댑터에 흡수되는지 아니면 남는지를 먼저 판정해야 한다. 다만 PLAN_00 §1.1 의 PLAN_46 행은 그 계획을 Phase 1~9 완료이자 코드 잔여 0 으로 적으므로, 문서와 등재가 서로 다른 말을 한다. (이 7모듈은 PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
  - 근거: test/harness/test_donor_reachability.py:117-139 의 `_SOURCE_HEALTH_AXIS` 7개 항목이 모두 "PLAN_46 Phase 8 (eval 포트 통합 판정)" 을 사유로 적는다. 센서 실행 `uv run pytest test/harness/test_donor_reachability.py` → 6 passed. 대조 대상 문서는 docs/plans/PLAN_00_index.md:108 ("Phase 1~9 Complete", "코드 잔여 0").
  - 검증자 정정: 문서 충돌의 내용을 한 칸 더 좁혀야 한다. 조사자는 'PLAN_00 §1.1 이 코드 잔여 0 이라 적어 등재와 어긋난다' 고만 했는데, 실제로는 **등재가 기다린다고 적은 그 Phase 자체가 완료로 선언돼 있다.** `PLAN_00_index.md:115` 의 PLAN_46 행은 'Phase 1~9 Complete (2026-08-15)' 이고 본문에 'Phase 8: 평가=self-host Langfuse, 기존 eval_automation 포트 뒤 어댑터. 실 인스턴스 기동·8.3 관통 검증 완료' 라고 적는다. 즉 일곱 모듈이 대기 중이라는 '판정' 은 그 Phase 가 닫힐 때 이미 내려졌어야 했다. 따라서 남은 일은 '판정을 기다린다' 가 아니라 **Phase 8 이 그 판정을 하지 않고 닫혔음을 인정하고 지금 흡수 여부를 결정하는 것**이다. 덧붙여 등재 자체도 내부적으로 낡았다 — 주석은 '남은 넷' 이라 적는데 dict 항목은 일곱이다.

- [ ] **[impl-donor-2] 외부 검색 캐시가 배선되지 않아 같은 질의가 매번 유료 호출로 나간다**
  - 코드 구현 · 0.5~1일
  - 남은 것: `search_cache` 모듈의 `CachedSearcher` 와 `StoreSearchCache` 는 구현이 있으나 `src/` 어디에서도 조립되지 않는다. subagent 결선은 이미 끝났고 searcher 가 Tavily 를 실제로 부르므로, 캐시 부재는 같은 질의의 반복 호출을 그대로 비용으로 만든다. 남은 일은 `build_search_axis` 가 만드는 실행 경로에 캐시 데코레이터를 끼우는 것이다. (이 모듈은 PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
  - 근거: test/harness/test_donor_reachability.py:113 이 `src.infrastructure.agents.external.search_cache` 를 미도달로 등재한다. 배선된 검색 경로는 src/infrastructure/composition/runtime.py:1905-1938 의 `build_agent_subagents` 이고 그 안에 캐시 참조가 없다. `grep -rn "search_cache|SearchCache" src/` 는 도메인 Protocol 선언과 구현 파일 자신만 돌려준다.

- [ ] **[impl-fn-orphan-1] 배선된 use case 모듈 안에서 함수 26개가 도달 불가이고 현재 센서는 그것을 보지 못한다**
  - 코드 구현 · 분류 1일 · 배선 또는 삭제 포함 5~10일
  - 남은 것: ARCH-1 센서는 모듈 단위로 소비를 세므로 모듈이 import 되면 그 안의 함수가 전부 도달 가능한 것처럼 보인다. 배선된 24개 모듈을 함수 단위로 훑으면 공개 함수 26개가 `src/` 안에서 자기 정의 파일 밖 참조를 얻지 못한다. 그중 `execute_approved_order`·`cancel_approved_order`(발주 승인 집행), `issue_break_glass`·`use_break_glass`(긴급 접근 부여와 사용), `enforce_quota`, `build_staff_workspace`·`build_manager_view`, `prepare_tax_review_package`, `intake_manual_inquiry`·`intake_review_issue` 는 운영에 직접 닿는다. 반면 `dispatch_kakao`·`run_kakao_campaign` 은 카카오 알림톡 보류 결정에, `publish_google_reply`·`publish_instagram` 은 PLAN_40 커넥터 쓰기 기본 차단에 각각 걸려 있으므로 의도된 부재로 보인다. 따라서 남은 일은 26건을 의도된 부재와 진짜 공백으로 가른 뒤, 진짜 공백만 라우트에 배선하거나 삭제하는 것이다. (2026-10-07 PLAN_70 Phase 2: 이 항목 중 `execute_approved_order`·`cancel_approved_order`·`issue_break_glass`·`use_break_glass`·`build_staff_workspace`·`build_manager_view`·`prepare_tax_review_package`·`dispatch_kakao`·`run_kakao_campaign`·`publish_google_reply`·`publish_instagram`·`intake_manual_inquiry`·`intake_review_issue` 를 삭제했다. `enforce_quota` 는 보류로 남았다가 2026-10-08 PLAN_70 Phase 3 D-02 에서 5개 자원 한도 모델(`TenantQuota`·`TenantUsage`·`QuotaDecision`·`QuotaResource`·`TenantPolicy`)과 함께 삭제했다.)
  - 근거: AST 스캔 실행 결과: customer_cases 3건, derive_observed_grounding 1건, phase2_foundations 9건, phase2_growth 6건, phase2_operations 6건, run_payroll 1건, 합계 26건. 직접 대조 두 건: `src/infrastructure/api/internal_operations.py:25-29` 는 phase2_operations 에서 `build_franchise_roadmap`·`recommend_order`·`recommend_order_with_policy` 셋만 가져온다. `grep -rn "prepare_tax_review_package|execute_approved_order|cancel_approved_order|build_staff_workspace|build_manager_view|order_approval_payload_hash" src/` 는 정의 파일 밖 히트가 0건이다. `grep -rn "enforce_quota|break_glass" src/infrastructure/api/*.py` 도 0줄이다. 센서의 한계는 test/harness/test_declared_surface_has_a_runtime_path.py:85-92 가 스스로 적어 두었다.
  - 검증자 정정: 수가 26이 아니라 **28**이다. 같은 방법(배선된 24개 모듈의 공개 최상위 함수 중 `src/` 안에서 자기 정의 파일 밖 참조가 0인 것)으로 재면 `evaluate_manual_check.evaluate_manual_check` 와 `next_confirmation_card.next_confirmation_card` 둘이 더 나온다. 둘 다 모듈은 소비되지만(각각 `work_engine_judges.py:18` 이 `finalize_projection` 을, `api/standards.py:46` 이 `standards_overview` 를 가져간다) **모듈과 동명인 대표 함수 자신은 아무도 부르지 않는다.** 이것은 조사자가 지적한 '모듈 단위 센서가 함수 공백을 못 본다' 는 결함의 가장 선명한 사례이므로 목록에서 빠지면 안 된다.
  - 처리(2026-10-08 PLAN_70 Phase 3 D-23): 위 목록의 `evaluate_manual_check.evaluate_manual_check` 는 점검 사진 AI 판독 사슬(`build_vision_gateway`, `VisionDriver`, `rendered_result_store`, `rendered_results` 표)과 함께 삭제했다. 필요하면 git 이력에서 복원한다. `finalize_projection` 은 `work_engine_judges.py` 의 옛 `manual_check_judge` 와 함께 사라졌다.

- [ ] **[impl-mcp-1] MCP 인바운드 서버 표면이 api 프로세스에 마운트되지 않았다** (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
  - 코드 구현 · 2~4일
  - 남은 것: PLAN_45 Phase 5 의 5.2c(api 프로세스 mount 와 실 인증 결속), 5.3(MCP 도구의 ToolPolicyGateway 경유 배선), 5.4·5.5(문서)가 미완이다. `create_server` 는 `src/` 와 `test/` 어디에서도 호출되지 않고, `main()` 은 SystemExit 로 거부하며, `mount_mcp` 도 `src/` 안 호출자가 0이다. 즉 외부 MCP 클라이언트가 Store OS 도구를 부를 경로가 아직 없다. 인가 모델 판정(D 안, 신원 3축 분할)은 2026-08-15 에 끝났고 티어 게이트 코드(`tier_gated`)도 있으므로, 남은 것은 조립과 인증 결속이다.
  - 근거: `grep -rn "mount(|/mcp" src/infrastructure/api/*.py src/infrastructure/composition/*.py` 출력 0줄. `grep -rn create_server test/ src/ --include=*.py | grep -v mcp/server.py` 출력 0줄. `grep -rn mcp_seam src/ --include=*.py` 는 src/infrastructure/agents/mcp/server.py:63 한 줄만 돌려준다. 진입점 거부는 src/infrastructure/agents/mcp/server.py:112-133. 계획 체크박스는 docs/plans/PLAN_45_donor_transplant.md:928(5.2c)·931(5.3)·1003(5.4)·1004(5.5) 이 모두 미체크다. 도너 도달성 등재는 test/harness/test_donor_reachability.py:71-75 의 MCP 5모듈.

- [ ] **[impl-ports-1] 어댑터가 없는 포트 3개는 각각 다른 이유로 막혀 있다**
  - 사업 판단 · 판정 1일 · 배선 포함 3~5일
  - 남은 것: `InquiryPort` 는 구현과 소비자가 모두 0이며, 이 포트가 그리는 문의 라인(PLAN_37 §2)의 웹 화면이 아직 없어 부를 표면 자체가 없다. `ApprovalGate` 는 `src/application/tools/commit.py` 와 `propose.py` 가 쓰지만 그 두 도구 자신을 부르는 곳이 `src/` 안에 0개이고, 제품 승인 표면은 `src/infrastructure/api/product_approvals.py` 가 다른 시그니처로 이미 돌고 있으므로 둘을 합칠지 한쪽을 접을지가 먼저 정해져야 한다. `LaborerOutsourcingPort` 는 R4 외부 위임 경로라 어댑터가 외부 노무 계약에 달려 있고, 계약 없이 어댑터를 쓰면 그 코드가 곧 계약의 추정이 된다. (이 중 `InquiryPort` 는 PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
  - 근거: test/harness/test_declared_surface_has_a_runtime_path.py:283-310 의 `_PORTS_WITHOUT_AN_ADAPTER`. 독립 대조: `grep -rn "propose_write|commit_write|from src.application.tools" src/` 는 `src/application/tools/propose.py:17` 의 정의 한 줄만 돌려준다. 즉 `src/application/tools/` 두 파일 전체가 production 경로에서 호출자 0이다. 인가 경계 대조는 src/infrastructure/api/product_approvals.py:254-266.

- [ ] **[impl-sensor-2] 승인 사슬 공백을 등재한다고 적힌 센서가 실재하지 않는다**
  - 코드 구현 · 확인 0.5일 · 센서 신설 시 1일
  - 남은 것: `test_approval_queue_producer.py` 는 집행형 활성화의 네 번째 선행(A+C 승인 사슬)이 `exe01` 에 대해 아직 안 끝났다고 적으면서 `test_the_approval_chain_is_the_remaining_gap` 이 그 공백을 등재한다고 가리킨다. 그런데 그 이름의 테스트는 레포 어디에도 없다. 한편 코드를 대조하면 `executor_seam` 이 승인 봉투에 `requester_actor_id` 와 `caller_actor_id` 를 이미 싣고 있으므로, 공백이 이미 메워졌을 가능성이 있다. 남은 일은 그 공백이 실제로 남았는지 확인한 뒤, 남았으면 센서를 만들고 메워졌으면 주석을 고치는 것이다.
  - 근거: `grep -rn the_approval_chain_is_the_remaining_gap test/ src/ docs/` → test/harness/test_approval_queue_producer.py:75 의 주석 한 줄만 나온다. 그 파일이 정의하는 테스트는 9개이고 그 이름은 없다. 대조 코드는 src/infrastructure/agents/executor_seam.py:152-156 (requester_actor_id·auth_type·caller_actor_id 를 intent 에 싣는다)과 src/infrastructure/api/product_approvals.py:266 (`AND approval.requester_actor_id <> %s`). 실제 승인 행이 점주 검토함에 보이는지는 이번 조사에서 미대조다.
  - 검증자 정정: 두 갈래로 갈라야 한다. **(A) 실재하지 않는 센서를 가리키는 주석은 사실이다** — 그 이름의 테스트는 레포에 없다. **(B) 그러나 그 주석이 남았다고 주장하는 승인 사슬 공백은 이미 메워져 있다.** 조사자는 이를 '미대조' 로 남겼으나 확인 가능하다. 자율 run 은 점주가 아니라 **서비스 주체**가 소유한다 — `src/infrastructure/runtime/run_factory.py:294-301` 이 자동화 이벤트 run 을 `actor_id=principal.principal_id` · `actor_role='platform_service_account'` · `auth_type='platform_service_account'` 로 만든다. 따라서 `executor_seam` 이 봉투에 싣는 `requester_actor_id` 는 점주가 아니고, 검토함의 `AND approval.requester_actor_id <> %s` 필터가 그 행을 제외하지 않는다. 그리고 그 관통이 실제로 시험되고 있다 — 승인 행이 점주 검토함에 뜨고, 승인하면 run 이 `resuming` 이 되고 outbox job 이 하나 걸리는 것을 실 PG 테스트가 단언한다. 즉 남은 일은 '공백이 남았는지 확인(0.5일) + 센서 신설(1일)' 이 아니라 **낡은 주석 한 줄을 고치는 일**이고, 원하면 그 자리에 관통을 고정하는 센서를 얹는 것이 선택지다.

- [ ] **[impl-unwired-1] 제품 API 가 같은 판정을 다른 경로로 하는 use case 8건이 도달 불가로 남는다**
  - 사업 판단 · 판정 8건 · 배선 포함 4~8일
  - 남은 것: `compute_margin`·`alert_loss`·`emit_margin_signal`·`register_recipe`·`register_staff`·`confirm_schedule`·`grade_manual_check`·`ingest_sales` 여덟은 `src/` 안의 어떤 파일도 import 하지 않는다. 이들은 구현과 테스트가 있으나 라우터가 같은 관심사를 다른 코드로 이미 처리한다. 따라서 남은 일은 배선이 아니라 어느 경로를 정본으로 삼을지 정하는 제품 판정이며, 지금 그대로 배선하면 기능이 줄어든다. 예를 들어 `api/finance.py` 는 원시 SQL 과 RLS GUC 로 동료 기준선까지 포함해 마진을 계산하는데 `compute_margin` 은 `StateRepository` 로만 읽어 같은 답을 주지 않는다. (이 중 `compute_margin`·`alert_loss`·`emit_margin_signal`·`register_recipe`·`ingest_sales`·`grade_manual_check`·`register_staff` 는 PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원. `ingest_sales` 가 쓰던 표 `sales_snapshots` 는 2026-10-07 PLAN_70 Phase 2에서 DROP(migration 0177))
  - 근거: test/harness/test_declared_surface_has_a_runtime_path.py:49-77 의 `_UNWIRED_USE_CASES` ① 묶음. 실측 재현: `uv run python -c "...m._unwired_use_cases()"` → live count 21, registry count 21, live-only [], registry-only []. 센서 실행 `uv run pytest test/harness/test_declared_surface_has_a_runtime_path.py` → 12 passed.

- [ ] **[impl-unwired-2] 제품 표면 자체가 없어 도달 불가인 use case 5건은 배선이 아니라 기능 신설이 필요하다**
  - 코드 구현 · 항목당 3~5일 · 5건 합계 15~25일
  - 남은 것: `suggest_parking_reserve`·`resolve_work_plan`·`distribute_declaration`·`draft_declaration_from_document`·`notify_payment_obligation` 다섯은 라우트가 0개다. 배선하려면 라우트, 인가, 화면을 새로 만들어야 하므로 기능 신설에 해당한다. 독립 대조로 `api/` 전체에서 work_plan·declaration·parking_reserve·payment_obligation 어휘를 찾았으나 히트가 0건이었다. (2026-10-07 PLAN_70 Phase 2: `suggest_parking_reserve` 는 C2 에서, 값 객체 `ParkingReserve` 는 C8a 에서, `notify_payment_obligation` 은 C9 에서, `distribute_declaration`·`draft_declaration_from_document` 는 C11 에서 삭제했다. `notify_payment_obligation` 이 쓰던 표 `payment_obligations` 는 2026-10-07 PLAN_70 Phase 2에서 DROP(migration 0177)했다.)
  - 근거: test/harness/test_declared_surface_has_a_runtime_path.py:78-95 의 ② 묶음. 독립 대조 명령 `grep -rn "work_plan|WorkPlan|declaration|parking_reserve|ParkingReserve|PaymentObligation|payment_obligation" src/infrastructure/api/*.py` → 출력 0줄.

- [ ] **[impl-unwired-3] 노무 적격 판정 use case 는 외부 노무사 서명 게이트 뒤에 잠겨 있다**
  - 사람 서명 · 외부 대기 · 개발 0일
  - 남은 것: `run_labor_eligibility` 는 `LAB01_REVIEW_PATHS` 에 등재돼 있어 노무사 Ed25519 독립 검수 서명을 통과해야 열린다. 형제인 `run_payroll` 은 같은 목록에 있으면서 이미 배선돼 있으므로, 표면이 없는 것이 아니라 이 판정만 잠겨 있다. 사용자 결정(2026-08-19)으로 LAB-01 사인오프는 나중으로 미뤄졌으므로 출시 자체를 막지는 않으나, 적격 판정 기능은 출시 시점에 열리지 않는다.
  - 근거: src/infrastructure/persistence/lab01_rules.py:24-39 의 `LAB01_REVIEW_PATHS` 에 `src/application/use_cases/run_labor_eligibility.py`(31행)가 들어 있다. 미배선 등재는 test/harness/test_declared_surface_has_a_runtime_path.py:96-102. 매니페스트 blocking 2건(lab01_calc_accuracy·lab01_eligibility_exposure)이 `blocked_on_signoff` 상태다.
  - 검증자 정정: 잔여 작업 자체는 실재하나 **차단 메커니즘의 설명이 틀렸다.** `LAB01_REVIEW_PATHS` 는 배선을 막는 잠금장치가 아니라 노무사 서명이 고정하는 **파일 다이제스트 목록**이다(`test/unit/lab01/test_review_package.py:54`·`test/integration/test_lab01_reviewed_rules_loader.py:32` 가 그 목록의 해시를 계산한다). 그 목록에 있다고 라우터가 import 하지 못하는 것이 아니며, 조사자 스스로 인용한 형제 `run_payroll` 이 같은 목록에 있으면서 `api/operations.py:41` 로 배선돼 있는 것이 그 반증이다. 실제 차단은 **규칙 로더의 fail-closed** 다 — 서명된 검수 패키지가 없으면 `lab01_rules.py` 로더가 실 요율·휴일 값을 적재하지 않으므로, 지금 배선해도 기능이 값 없이 닫힌 채 뜬다. 따라서 남은 일은 '서명을 기다린다' 가 아니라 '서명이 오면 배선 한 줄 + 값 적재' 이고, 개발 잔여가 0 이라는 조사자 결론은 그대로 유지된다.

- [ ] **[impl-unwired-4] 학습·통지 루프 use case 7건은 부르는 주체가 정해지지 않아 도달 불가다**
  - 사업 판단 · 판정 1~2일 · 실행체 신설 포함 5~8일
  - 남은 것: `detect_repeat_miss`·`distribute_manual`·`improve_matching`·`improve_scheduling`·`notify_deadline`·`notify_missing`·`flag_revised_standards` 일곱은 도메인 로직이 있으나 주기 Job, 라우트, 에이전트 도구 중 무엇이 부를지가 정해지지 않았다. 그 선택이 인가 경계를 바꾸므로 코드보다 판정이 앞선다. 또한 `src/infrastructure/runtime/` 에 `automation_scheduler` 와 `tick` 은 있으나 Learn 루프를 도는 실행체가 없으므로, 주기 Job 으로 정하면 실행체를 새로 만들어야 한다. 예를 들어 `notify_deadline` 은 D-7·D-3 발송과 EXPIRED 전이를 하는데 `api/grants.py` 는 `days_to_deadline` 을 표시만 하므로, 지금 출시하면 마감 통지가 나가지 않는다. (이 중 `detect_repeat_miss`·`improve_matching`·`improve_scheduling`·`notify_missing`·`distribute_manual` 은 PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) (2026-10-08 PLAN_70 Phase 3 개정: flag_revised_standards는 document_revisions.py:624가 호출하고 drain_document_revisions로 도달하므로 소비자 미정이 아닙니다. 이 항목에서 호출처가 없는 use case는 notify_deadline 하나이며 D-03 처리에 따릅니다. impl-unwired-1부터 4까지 근거 줄의 센서 줄 번호와 21건은 2026-09-05 실측입니다. 현재 센서 등재는 3건이고 ④ 묶음은 1건입니다.)
  - 근거: test/harness/test_declared_surface_has_a_runtime_path.py:103-137 의 ④ 묶음과 그 안의 2026-09-05 재확인 기록. 실측 목록은 `_unwired_use_cases()` 출력 21건에 일곱이 모두 포함된다.
  - 처리(2026-10-08 PLAN_70 Phase 3 D-03): 일곱 중 `notify_deadline` 은 `/tick` 의 하루 1회 마감 점검으로 배선했다. 점검기는 `src/infrastructure/runtime/grant_deadline_sweep.py` 이고, 마감 7일·3일 전에 앱 안 알림만 만든다. `_UNWIRED_USE_CASES` 의 ④ 묶음(소비자 미정)은 이 배선으로 비었다. 알림을 `run_id` 없이 읽는 점주 화면은 아직 없다(PLAN_70 Phase 6.9).

### 출시 게이트·사인오프 · 9건 (차단 7)

- [ ] **[gate-1] LAB-01 독립 노무 전문가 Ed25519 승인 파일이 없다 (readiness 2행)**
  - 🔴 차단 · 사람 서명 · 외부 대기(검토자 섭외·검토) · 개발 0일, 서명 수령 후 커밋·검증 0.5일
  - 남은 것: `docs/release/lab01/2026-approval.json` 이 실물로 존재해야 한다. 현재 디렉터리에는 `2026-approval.json.example` 과 검토 패키지만 있다. 로더는 키 11개를 정확히 요구한다(`schema_version`=정수 2, `status`="approved", `reviewed_by`, `reviewer_credential_ref`, `reviewed_at`=시간대 포함 ISO-8601, `reviewed_commit_sha`=소문자 40자리 hex, `review_target_sha256`, `approved_requirements`=`lab01_calc_accuracy`·`lab01_eligibility_exposure` 두 값 정확히, `signature_algorithm`="Ed25519", `reviewer_key_id`, `signature_base64`=64바이트 서명). 서명 대상 digest 는 `LAB01_REVIEW_PATHS` 14개 파일의 내용에서 계산하며 현재 값은 `ac3ecf73c87f065919a688349c64ef62e3cd11edd21f36ffaf710e764c338d73` 이다. 따라서 그 14개 파일 중 하나라도 바뀌면 기존 서명이 무효가 되므로, 서명은 그 경로들을 동결한 뒤에 받아야 한다. 생성 명령은 `uv run python scripts/tools/sign_lab01_approval.py --private-key-pem <검토자 PEM> --reviewer-key-id <id> --reviewed-by <실명> --credential-ref <감사가능 참조> --commit <40자리 SHA>` 이며, 개인키는 저장소·GitHub·GCP 에 올리지 않는다. 이 서명이 열면 급여 마감과 금액 노출이 함께 열린다.
  - 근거: `ls -la docs/release/lab01/` → `2026-approval.json.example`·`2026-review-package.json`·`README.md` 만 존재(실물 승인 파일 없음). 요구 경로와 스키마는 `src/infrastructure/persistence/lab01_rules.py:187`(경로), `:41-55`(키 집합), `:206-224`(값 검증), `:119-127`(digest 계산), `:24-39`(서명 대상 14개 경로). 실행: `uv run python -c "...lab01_approval_results(Path('.'))"` → `{'lab01_calc_accuracy': False, 'lab01_eligibility_exposure': False}`. digest: `uv run python scripts/checks/check_readiness_manifest.py --print-lab01-review-target` → `ac3ecf73c87f065919a688349c64ef62e3cd11edd21f36ffaf710e764c338d73`. 매니페스트 행: `test/readiness/readiness_manifest.json:446`·`:461`(`blocked_on_signoff`). 제품 영향: `src/infrastructure/api/operations.py:2061-2071`(번들 적재 실패 시 payroll close 차단).

- [ ] **[gate-2] 신뢰 공개키 keyring(`lab01-trusted-reviewer-keys`)에 값이 없다**
  - 🔴 차단 · 시크릿 값 · 공개키 수령 후 0.5일
  - 남은 것: 서명 검증은 `LAB01_TRUSTED_REVIEWER_KEYS_JSON` 환경변수에서 신뢰 keyring 을 읽는다. 형식은 `{"<reviewer_key_id>":"<base64 raw 32바이트 Ed25519 공개키>"}` 이고, 기본값을 허용하지 않으므로 비어 있으면 즉시 예외가 난다. Secret Manager 컨테이너는 Terraform 이 이미 선언했고 배포 워크플로가 마이그레이션 Job 에 마운트하지만, 값은 비어 있다. 따라서 검토자의 공개키를 받아 숫자 version 으로 등록하고 `GCP_LAB_REVIEW_KEYS_SECRET_REF` 변수를 `<이름>:<버전>` 형식으로 고정해야 한다. gate-1 의 서명 파일과 짝이므로 둘 중 하나만 있으면 아무것도 열리지 않는다.
  - 근거: `src/infrastructure/persistence/lab01_rules.py:130-147`(env 파싱, 기본값 거부), `:163-181`(keyring 대조와 서명 검증). 시크릿 선언 `infra/terraform/envs/prod/main.tf:184`, 참조 매핑 `:315`. 마운트 `.github/workflows/backend-deploy.yml:445`, 형식 검사 `:325`(`^[A-Za-z0-9_./-]+:[1-9][0-9]*$`). 값 부재 실측 기록 `docs/operations/REMAINING_WORK_20260903.md:238`(`⛔ 건드리지 않음 | lab01-trusted-reviewer-keys | 외부 Ed25519 서명`). 변수 이미터 `scripts/ops/emit_github_variables.py:211`.
  - 검증자 정정: 잔여라는 결론은 맞지만 근거를 바꿔야 한다. 조사자가 든 근거는 문서의 자기신고(`REMAINING_WORK_20260903.md:238`)이고, Secret Manager 값 자체는 이 기계에서 확인할 수 없다. 대신 더 강한 사실을 실측했다. 첫째로 `GCP_LAB_REVIEW_KEYS_SECRET_REF` 는 GitHub 에 아예 없다. 둘째로 그 시크릿 컨테이너는 `store-os-prod` 프로젝트 안에 있는데, 2026-09-04 인계 문서가 그 프로젝트에 접근할 수 없어 새 계정에 새로 세운다고 적었으므로 컨테이너 자체를 다시 만들어야 한다. 따라서 잔여 범위는 '공개키 수령 후 0.5일'보다 크며, 새 프로젝트 부트스트랩 이후로 순서가 밀린다.

- [ ] **[gate-3] `prod_assembly_from_reviewed_artifacts` 는 코드가 아니라 매니페스트 값 한 칸이 남았다**
  - 🔴 차단 · 사업 판단 · 0.5일 (값 변경 + 센서 두 곳 갱신 + 재검증)
  - 남은 것: 매니페스트는 이 행을 `implementation_state: "awaiting_impl"` 로 적지만 해당 테스트에는 `@pytest.mark.awaiting_impl` 마커가 없고 실제로 통과한다. 차단 사유로 적혀 있던 결제 벤더 결정은 2026-09-04 에 토스페이먼츠로 끝났고 전송 구현까지 배선됐다. 따라서 남은 것은 사람이 매니페스트 행 네 칸을 뒤집는 일이다(`implementation_state`→`passing`, `last_result`→`passing`, `blocking`→`false`, `awaiting_impl_source`→`null`). 그 값을 뒤집으면 센서 두 곳이 함께 뒤집히므로 같이 고쳐야 한다. 첫째로 `test_readiness_manifest.py` 의 `_BLOCKING_GAPS_TODAY` 를 LAB-01 둘로 줄이고 `test_todays_blocking_gaps_make_the_technical_ci_gate_red` 의 두 번째 단언(지연 허용이 거짓이라는 전제)을 갱신하거나 삭제해야 한다. 둘째로 `test_readiness_claims_match_the_tests.py` 의 `_STALE_GAP_CLAIMS_AWAITING_HUMAN_DECISION` 항목을 지워야 한다. 코딩 에이전트는 readiness 값을 바꿀 수 없다고 레지스트리가 못박고 있으므로 이 한 칸은 사람의 결정이다.
  - 근거: 매니페스트 행 `test/readiness/readiness_manifest.json:671`(`"implementation_state": "awaiting_impl"`)·`:675`. 근거 부재 등재 `test/harness/test_readiness_claims_match_the_tests.py:60-75`. 마커 0건: `uv run pytest -m readiness --collect-only -q` 로 50건 수집되며 `TESTING.md:9` 가 활성 `awaiting_impl` RED 를 0개로 적는다. 실행 대조(레포 미변경, scratch 사본): 현행 매니페스트 + 전 항목 passing junit 으로 `uv run python scripts/checks/check_readiness_manifest.py --junit ... --defer-external-approvals-to-production` → `READINESS_FRESH_FAIL`, failures=3, EXIT=1. 같은 명령을 이 행만 뒤집은 scratch 매니페스트로 실행 → `READINESS_TECHNICAL_PASS_EXTERNAL_APPROVAL_DEFERRED`, EXIT=0. 센서 위치 `test/readiness/test_readiness_manifest.py:168-173`·`:215-225`. 금지 조항 `docs/plans/PLAN_00_index.md:43`.

- [ ] **[gate-5] 약관·개인정보 동의 문구가 초안이며 화면이 미확정 배지를 띄운다**
  - 🔴 차단 · 법무 · 법무 대기 · 개발 0.5일
  - 남은 것: `CONSENT_VERSION` 이 `draft-2026-08-17` 이고 `draft-` 접두사가 버전 문자열 스스로 초안임을 말하고(`isDraftTerms` 는 PLAN_70 Phase 2 W4 에서 제거), 동의 화면은 승인 문안이 없을 때 '승인된 문안 확인 대기' 안내를 이 버전과 함께 띄운다. 이 상태에서 실 매장이 가입하면 감사 기록에는 존재하지 않는 확정 약관에 동의한 것으로 남지 않도록 버전이 자기 상태를 말하고 있을 뿐이며, 확정 문안 자체는 아직 없다. 따라서 법무가 서비스 이용약관, 개인정보 수집·이용 동의, 마케팅 수신 동의 문안을 확정해 주어야 한다. 확정 문안이 오면 `web/lib/consent-terms.ts` 한 파일을 갈아 끼우고 버전을 `2026-09-01` 같은 접두사 없는 값으로 올리면 되며, 버전이 바뀌면 기존 사용자에게 자동으로 다시 노출된다. 파일럿 워크시트도 동의 문구를 양측이 함께 정할 항목으로 남겨 두었다.
  - 근거: `web/lib/consent-terms.ts:27`(`export const CONSENT_VERSION = 'draft-2026-08-17';`), `:1-20`(문구는 개발 결정사항이 아니라는 선언). 화면 `web/components/ConsentTermsForm.tsx:103`(`승인된 문안 확인 대기 — … (${CONSENT_VERSION})`). 소유 선언 `docs/plans/PLAN_25_phase1_wbs.md:285`. 파일럿 요건 `docs/biz/청솔로9_미팅_20260822/04_파일럿_협의_워크시트.md:138-141`.
  - ⚫ 파일럿 요건으로 인용한 청솔로9 협의 워크시트는 2026-09-15 에 삭제했으며, 원문은 커밋 `4a171237` 에 있다. 반면 확정 문안이 없다는 사실은 고객사와 무관하게 그대로다.

- [ ] **[gate-6] 파일럿(W8/W13) 협의 워크시트가 전 항목 미기입이다**
  - 🔴 차단 · 사업 판단 · 협의 1~2주 · 개발 0일
  - ⚫ 청솔로9 프로젝트가 2026-09-14 에 종료됐다. 파일럿 협의 워크시트의 협의 상대가 사라졌고, 새 파일럿 고객사는 아직 정해지지 않았다. 근거 문서는 2026-09-15 에 삭제했으며, 원문은 커밋 `4a171237` 에 있다.
  - 남은 것: PLAN_25 는 파일럿 현장 확인을 사람 개입 항목으로 등재하고 M6(파일럿 라이브)을 W13말로 잡았지만, 협의 워크시트의 모든 표가 비어 있다. 구체적으로 매장 3곳의 이름·위치·오픈 시기·점주 성향이 공란이고, 준비·운영 1차·중간 점검·운영 2차·종료 판단의 기간과 날짜가 공란이며, 성공 지표 7종의 현재값과 목표값이 공란이고, 역할표의 파일럿 총괄·매장 담당·기술 지원의 이름과 연락처가 공란이다. 시작 전 선행 항목 16개도 전부 미체크다. 여기에는 청솔로9 가 준비할 오픈·마감 체크 항목 확정, 본사가 볼 데이터 범위 확정, 개인정보 동의 절차, 근무 규칙 정보, 매출 데이터 제공 방식이 포함된다. 이 값들이 정해지지 않으면 파일럿을 시작할 수도, 출시 판단을 내릴 수도 없다.
  - 근거: `docs/biz/청솔로9_미팅_20260822/04_파일럿_협의_워크시트.md:56-58`(매장 3행 전부 공란), `:70-74`(기간·날짜 공란), `:90-97`(지표 현재값·목표 공란), `:107-110`(역할 이름·연락처 공란), `:118-141`(선행 체크박스 16개 전부 미체크). 사람 개입 등재 `docs/plans/PLAN_25_phase1_wbs.md:290`. 마일스톤 `:622`(`M6 파일럿 라이브 | W13말 | 서리단·청솔로 실사용`), 주차 항목 `:606-609`.
  - 검증자 정정: 본문은 맞지만 숫자 둘이 어긋난다. 첫째로 선행 체크박스는 16개가 아니라 15개다(청솔로9 6개, 저희 6개, 양측 3개). 둘째로 역할표가 전부 공란은 아니다 — 제품 담당 칸에 '김태환' 이 적혀 있고, 공란인 것은 파일럿 총괄·매장 담당·기술 지원 셋이다(보고서 본문은 이 셋만 적었으므로 본문은 정확하고 제목의 '전 항목 미기입' 이 과장이다).

- [ ] **[gate-7] 점검 기준의 정본이 시연 시드다 (파일럿 설정 항목 확정과 제품 writer 부재)**
  - 🔴 차단 · 사업 판단 · 항목 확정 외부 대기 · 표와 설정 화면 개발 2~3일
  - ⚫ 청솔로9 프로젝트가 2026-09-14 에 종료됐다. 기준 항목을 함께 확정할 파일럿 고객사가 아직 정해지지 않았다. 반면 제품 writer 가 없다는 공백은 고객사와 무관하게 그대로다. 근거 문서는 2026-09-15 에 삭제했으며, 원문은 커밋 `4a171237` 에 있다.
  - 남은 것: 관찰 투영기가 받는 사실 네 가지 중 `CriterionFact` 만 제품 표에서 읽지 못한다. 점검 기준을 담는 표도, 그것을 만드는 설정 화면도 없어서 현재 정본은 시연 시드의 `DEMO_CRITERIA` 다. 기준이 없으면 에이전트는 지시문대로 아무 요청도 만들지 않고 넘어가며, 그것은 예외도 빈 목록 배지도 아니라 정상 갈래로 처리되므로 화면에 아무 신호가 남지 않는다. 비즈 문서가 이 항목을 개발 없이 값만 넣는 파일럿 준비 설정 항목으로 분류했으므로, 먼저 청솔로9 와 점검 항목을 확정한 뒤에 표와 설정 화면을 만들고 `observation_source` 에 `read_criteria_facts` 를 더한 다음 시드의 `DEMO_CRITERIA` 를 지워야 한다.
  - 근거: `test/unit/agents/test_criteria_have_no_product_writer.py:1-30`(공백 등재와 해소 절차). 진단 기록 `docs/plans/PLAN_60_production_transition.md:617-623`. 파일럿 선행 항목으로서의 위치 `docs/biz/청솔로9_미팅_20260822/04_파일럿_협의_워크시트.md:120-124`(오픈·마감 체크 항목 확정).
  - 검증자 정정: 차단 유형이 `business_decision` 하나로 적혔지만 실제로는 결정과 개발이 함께 남았다. 지금 기준을 만드는 코드는 시연 시드 하나뿐이고 그 시드는 매장 12곳을 하드코딩한 `DEMO_CRITERIA` 를 넣으므로, 항목을 확정해도 실 매장에 넣을 제품 경로가 없다. 즉 표와 설정 화면 개발 2~3일은 선택이 아니라 필수 경로다.

- [ ] **[gate-9] GCP 배포 사인오프가 미완이며 PLAN_39 체크박스가 열려 있다**
  - 🔴 차단 · 사람 서명 · 사인오프 대기 · 개발 0일
  - 남은 것: PLAN_25 가 배포 사인오프를 사람 개입 항목으로 등재했고, 로컬 계약은 GREEN 이지만 실제 rollout 은 사인오프 후에 진행한다고 못박았다. PLAN_39 도 외부 production project·secret·endpoint 설정 후 GitHub deployment 가 GREEN 이 되는 항목을 미완 체크박스로 남겨 두었다. 사용자 결정(2026-08-19)이 이 사인오프를 나중으로 미뤘으므로 개발 잔여는 없고 사람의 승인만 남았다. 다만 사인오프가 나더라도 gate-1·gate-2·gate-3 이 먼저 풀려야 `backend-deploy` 의 gate 잡이 통과한다.
  - 근거: `docs/plans/PLAN_25_phase1_wbs.md:289`(배포 사인오프 행), `:607`(`Production rollout — ... 사람 사인오프 후 실제 배선한다`). `docs/plans/PLAN_39_agent_system_evolution.md:138`(`- [ ] 외부 production project/secret/endpoint 설정 후 GitHub deployment GREEN`), `:5`(상태: 외부 release 입력 대기). 배포 게이트 결속 `.github/workflows/backend-deploy.yml:15-21`(`gate: uses: ./.github/workflows/backend-tests.yml`, `deploy: if needs.gate.result == 'success'`).
  - 검증자 정정: 인용한 문장 셋은 실물과 맞지만 결론이 틀렸다. '개발 잔여는 없고 사람의 승인만 남았다' 는 거짓이다. 실측으로 남은 것은 다음과 같다. 첫째로 `backend-deploy.yml` 이 참조하는 GitHub 변수는 47개인데 레포에 설정된 Actions 변수는 0개이고, production environment 에는 `GCP_PROJECT_ID`·`GCP_REGION` 둘뿐이며 그마저 이 플랜에서는 워크플로에 전달되지 않는다고 같은 파일이 적어 두었다. 워크플로 첫 스텝이 45개 이름을 전수 검사하고 하나라도 비면 exit 1 이므로, 사인오프가 나와도 배포는 첫 스텝에서 멈춘다. 둘째로 `store-os-prod` 프로젝트에 접근할 수 없어 새 계정·새 프로젝트·결제 연결·Terraform 상태 버킷을 사람이 먼저 만들고 부트스트랩을 다시 돌려야 한다. 셋째로 env 7개가 Terraform 에 아예 없고 시크릿 22개 중 15개가 비어 있으며 MCP 진입점이 `SystemExit` 를 던진다. 따라서 이 항목은 '사인오프 대기 · 개발 0일' 이 아니라 며칠 단위의 인프라 재구축과 사용자 결정 여러 건을 포함한다.

- [ ] **[gate-4] PLAN_63 두 행은 release_claim 을 열지 않지만 게이트도 막지 않는다 (라이브 확인 대기)**
  - 외부 인프라 · Phase A·C·D·E 합계 3~5일 + 공급자 콘솔 등록(사람)
  - 남은 것: `prod_assembly_runs_without_supabase` 와 `prod_assembly_payment_vendor_fails_closed` 는 `implementation_state=passing` 인데 `release_claim_allowed=false` 다. `readiness_gate` 는 `blocking=true` 인 행만 순회하므로 이 둘은 출시 게이트를 막지 않는다. 두 행이 재는 것은 조립이 성립하는가일 뿐이고 실제 동작은 아니다. 따라서 남은 것은 PLAN_63 의 라이브 확인이다. Phase A(Identity Platform 공급자 실등록과 실로그인, 40%), Phase C(웹 인증 교체, 0%), Phase D(GCS 버킷 왕복 1회, 80%), Phase E(Supabase 잔재 제거와 프로젝트 폐기, 0%)가 남아 있다. Supabase 를 유지한 채로도 앱은 뜨므로 이 축은 출시를 막지 않는다.
  - 근거: 매니페스트 행 `test/readiness/readiness_manifest.json:645`·`:660`(`release_claim_allowed: false`, `blocking: false`, `implementation_state: passing`). 게이트가 blocking 만 본다: `src/domain/services/release_gates.py:230`(`blocking = [entry for entry in entries if entry.get("blocking")]`). 조립과 동작의 구별 `test/readiness/test_prod_assembly.py:400-404`. 진행률 `docs/plans/PLAN_63_supabase_exit_to_gcp.md:360-366`, Phase E 항목 `:317-340`.
  - 검증자 정정: 게이트를 막지 않는다는 판정은 맞다. 다만 잔여 범위가 실제보다 작게 적혔다. 첫째로 인용한 진행률(Phase A 40%·B 85%·D 80%)은 2026-09-03 기준 자기신고이고, 그 다음 날 GCP 계정 교체가 결정되면서 `store-os-prod` 에 적용한 Terraform 38개와 GCS 버킷, 상태 버킷 `gs://store-os-tfstate` 가 모두 접근 불가가 됐다. 따라서 Phase A·D 의 라이브 결과는 새 프로젝트에서 다시 만들어야 하며 3~5일 산정은 근거를 잃었다. 둘째로 Phase B 에 남은 두 차단을 보고가 빠뜨렸다 — Identity Toolkit 쓰기에 필요한 `firebaseauth.users.update` IAM 권한이 어느 서비스 계정에도 없고, `IDENTITY_PLATFORM_PROJECT_ID` 를 배포 워크플로에 싣지 않았다(싣는 순간 웹이 아직 Supabase 토큰을 보내므로 전 사용자 로그인이 거부된다).

- [ ] **[gate-8] 요금·플랜 수치가 어디에도 없다 (founder 사인오프)**
  - 사업 판단 · 결정 대기 · 개발 0.5일
  - 남은 것: 구독 엔티티가 요금과 플랜 수치를 의도적으로 갖지 않는다고 선언하고 그 소유를 사람에게 넘겨 두었다. 비용 모델 함수도 `base_fee` 와 `per_store_fee` 를 인자로 받을 뿐 값을 고정하지 않는다. 기능 게이트는 F01~F04 를 결제 없이 열고 F09 를 항상 열지만, F05·F06·F07·F08·F10 은 `billing_state` 가 ACTIVE 여야 열린다. 따라서 무료 파일럿은 Lite 기능으로 시작할 수 있으나 유료 청구를 시작하려면 기본요금과 매장당 요금을 확정해야 한다. 확정 후에는 플랜 참조(`plan_ref`)와 청구 금액을 넣는 작업이 뒤따른다.
  - 근거: `src/domain/entities/onboarding.py:206-218`(`요금·플랜 수치는 갖지 않는다 ... B1(사람) 소관`). 비용 모델 `src/domain/services/release_gates.py:159-186`(`base_fee`·`per_store_fee` 가 인자). 기능 구분 `src/domain/services/feature_gate.py:57`(LITE=F01~F04), `:60`(ALWAYS_OPEN=F09), `:66`(PAID=F05·F06·F07·F08·F10), `:137-138`(`billing_state != ACTIVE` → `payment_required`). 사람 개입 등재 `docs/plans/PLAN_25_phase1_wbs.md:284`.

### 관측·운영 · 15건 (차단 4)

- [ ] **[obs-1] self-host Langfuse 운영 인스턴스가 어디에도 선언·배포돼 있지 않다**
  - 🔴 차단 · 외부 인프라 · 3~5일
  - 남은 것: 트레이스 싱크의 물리 배포가 통째로 남았다. `infra/terraform/` 전체를 grep 하면 Langfuse 자원이 0건이고, 로컬 compose 하나만 있다. 따라서 in-region(서울) GCE VM 1대에 langfuse-web·worker·Postgres·ClickHouse·Redis·객체스토리지를 올리고, 그 주소를 GitHub 변수 `LANGFUSE_OTLP_ENDPOINT`·`LANGFUSE_OTLP_HOSTS`·`LANGFUSE_PUBLIC_KEY` 에 넣어야 한다. 이 값이 비면 조립이 no-op exporter 를 만들고 readiness 의 `trace_sink` 가 `unconfigured` 로 떨어져 배포 후보 검증(`/readyz`)이 통과하지 못한다.
  - 근거: scripts/ops/emit_github_variables.py:61-65 — UNDERIVABLE 에 `"LANGFUSE_OTLP_ENDPOINT": "self-host Langfuse 가 아직 배포되지 않았다. 배포 뒤 그 URL 을 넣는다."` / 명령 `grep -rn -i langfuse infra/ deploy/gcp/ .github/workflows/` → infra/ 히트 0건, workflows 는 변수 참조만(.github/workflows/backend-deploy.yml:99-104,664) / test/readiness/test_trace_sink_gate.py:75-82 `test_an_unset_destination_is_not_release_ready` / docs/plans/PLAN_34_production_runtime_deployment.md:567-600 (A.13 배포 토폴로지, "잔여는 in-region 호스팅뿐")

- [ ] **[obs-14] 선언된 관측 리소스 18개가 실물로 존재하지 않는다 (GCP 계정 교체로 apply 0회)**
  - 🔴 차단 · 외부 인프라 · 외부 대기 · 개발 0.5일
  - 남은 것: 로그 기반 지표 6·알림 정책 6·업타임 1·알림 채널 1·Pub/Sub 4 = 관측 리소스 18개가 Terraform 에 선언돼 있으나 새 계정·새 프로젝트에서는 한 번도 적용되지 않았다. 사람이 새 구글 계정·결제 계정·프로젝트·tfstate 버킷을 만들고 프로젝트 id 를 레포 여덟 자리에 반영한 뒤 `terraform apply` 를 돌려야 관측 스택이 실재하게 된다. 개발 작업이 아니라 사람 손과 외부 콘솔 작업이 선행한다.
  - 근거: 명령 `gcloud projects list --filter="projectId:store-os-prod" --format="value(projectId)"` (계정 aquaphobian123@gmail.com, 2026-09-06 실행) → 빈 결과 / docs/plans/PLAN_62_production_platform_v2.md:891-903 진척표 — 관측 Phase 4 코드 100% · 적용(GCP) ⏸ 보류, 합계 적용 0% / .infra/ledger.yaml:56-58 managed_resources.observability: 18 / docs/operations/HANDOFF_20260904_계정교체.md:35 "프로덕션은 한 번도 부팅에 성공한 적이 없다"
  - 검증자 정정: 관측 리소스 18개라는 숫자를 원장 자기신고로 두지 않고 Terraform 에서 직접 세어 대조했다 — 로그 지표 6(counting 5 + heartbeat 1) · 알림 정책 6(alerting_metrics 4[unhandled_exception 은 threshold=-1 로 제외] + heartbeat_absent 1 + uptime 1) · 업타임 1 · 알림 채널 1 · Pub/Sub 4(알림 토픽·죽은편지 토픽·죽은편지 보류 구독·ops 구독) = 18 로 맞다. gcloud 조회는 내가 재현하지 못했으므로(계정 자격증명 없음) 그 한 줄은 대조하지 못했고, 대신 세 문서가 같은 결론을 준다.

- [ ] **[obs-2] LANGFUSE_SECRET_KEY 가 네 곳에서 빠져 있어 Langfuse 를 세우는 배포에서 함께 되살려야 한다**
  - 🔴 차단 · 코드 구현 · 0.5일
  - 남은 것: OTLP 인증 헤더는 `LANGFUSE_PUBLIC_KEY`+`LANGFUSE_SECRET_KEY` 둘 다 있어야 파생된다. 그런데 2026-09-03~04 에 Terraform 시크릿 지도·bootstrap 배열·배포 워크플로·런북 네 곳에서 그 키를 뺐다. 따라서 obs-1 을 세우는 날 네 곳과 `OTEL_EXPORTER_OTLP_ENDPOINT` 를 한 배포에서 함께 되살려야 하며, 한 곳만 되살리면 Cloud Run 이 버전 없는 시크릿 마운트로 컨테이너를 띄우지 못하거나 트레이스가 조용히 401 로 버려진다.
  - 근거: test/unit/deploy/test_runtime_secret_parity.py:151-163 `test_the_langfuse_secret_stays_out_until_langfuse_exists` — 네 목록 합집합에 LANGFUSE_SECRET_KEY 부재를 강제 / infra/terraform/envs/prod/main.tf:126-137 ("Terraform 은 OTEL_EXPORTER_OTLP_ENDPOINT 를 설정하지 않는다 … 둘 중 하나만 하면 조용히 안 된다") / .github/workflows/backend-deploy.yml:299-302 / src/infrastructure/composition/parts.py:2682-2690 (키 없으면 경고 후 None 반환)
  - 검증자 정정: 사실 자체는 맞다. 다만 독립 항목이 아니다 — obs-1 의 Langfuse 배포와 같은 배포에서만 의미가 있고, 지금의 부재는 결함이 아니라 **의도된 올바른 상태**다(버전 없는 시크릿 마운트가 컨테이너 기동을 막았던 2026-09-04 실측 때문에 뺐다). 따라서 0.5일을 obs-1 과 별도로 더하면 공수를 두 번 세는 것이다. 또한 '네 곳'은 정확히 Terraform 지도(envs/prod/main.tf runtime_secret_by_env)·bootstrap 배열·backend-deploy.yml required·런북이며, 센서가 그 합집합을 재므로 한 곳만 되살리면 테스트가 먼저 빨개진다(조용한 실패가 아니다).

- [ ] **[obs-6] ops-relay 이미지를 갱신하는 배포 경로가 레포에 없다**
  - 🔴 차단 · 코드 구현 · 0.5~1일
  - 남은 것: ops-relay Cloud Run 서비스는 `store-os-api:bootstrap` 태그를 가리키고 `lifecycle { ignore_changes = [image] }` 로 Terraform 이 이미지를 관리하지 않는다. 그런데 그 이미지를 밀어 넣는 워크플로도 스크립트도 없다. `.infra/spec.md` W5 가 산출물로 요구한 `.github/workflows/ops-relay-deploy.yml` 이 부재하고, `backend-deploy.yml` 은 api 서비스와 Job 9종만 배포한다. 결과적으로 릴레이 코드를 고쳐도 프로덕션에 도달하지 않으며, 첫 apply 시점에는 `:bootstrap` 태그가 레지스트리에 없어 서비스가 서지 못한다.
  - 근거: infra/terraform/envs/prod/main.tf:361 `image = "${module.registry.repository_url}/store-os-api:bootstrap"` / infra/terraform/modules/ops/main.tf:106-108 `lifecycle { ignore_changes = [template[0].containers[0].image] }` / 명령 `grep -rn "ops-relay|ops_relay"` (archive 제외) → 17 파일, 그중 .github/workflows·deploy·scripts 는 0건 / .infra/spec.md:547 (W5 산출물에 ops-relay-deploy.yml 요구) / docs/plans/PLAN_62_production_platform_v2.md:337-340 ("Cloud Run 넷이 :bootstrap 태그 이미지를 가리키는데 Artifact Registry 는 비어 있다")
  - 검증자 정정: 사실이지만 범위가 좁게 적혔다. 같은 공백이 **worker 서비스에도** 있고, 이 축에서는 그쪽이 더 중요하다 — worker 가 tick_completed·tick_failed 를 내는 유일한 프로세스이므로(src/infrastructure/observability/failure_signals.py 의 emit_tick_completed 호출자는 worker_main.py:168 하나) 로그 기반 런타임 지표 전부가 CI 가 갱신하지 않는 서비스에 달려 있다. 그 공백은 test/unit/deploy/test_runtime_definition_parity.py:127-131 이 'worker 는 아직 워크플로에 없다(D62-12)' 로 이미 등재해 두었다. 또한 :bootstrap 태그 부재는 릴레이만의 문제가 아니라 Cloud Run 넷(api·worker·web·relay) 공통이다.

- [ ] **[obs-10] 운영 런북이 최소 요건 2종(각 19줄)뿐이고 실제 사고 대응 절차가 없다**
  - 코드 구현 · 2~3일
  - 남은 것: `docs/runbooks/` 에는 security-incident.md(19줄)·dependency-failure.md(19줄)·key-rotation-20260815-leak.md 셋뿐이고 앞의 둘은 readiness 테스트가 요구하는 낱말이 들어 있는지만 검사한다. 실제 운영에 필요한 런북이 없다. 구체적으로 (1) 알림이 발화해 GitHub Issue 가 열렸을 때 무엇을 보고 무엇을 하는가, (2) `/tick` 이 멈췄을 때의 복구 순서, (3) DB 백업에서 복원하는 절차, (4) 배포 실패 시 `restore-production-snapshot.sh` 사용 절차와 판단 기준, (5) Langfuse 인스턴스 장애 시 트레이스 유실 대응이 전부 없다.
  - 근거: `ls docs/runbooks/` → dependency-failure.md·key-rotation-20260815-leak.md·security-incident.md / `wc -l docs/runbooks/security-incident.md` → 19 / test/readiness/test_runbooks_minimal.py:11-14 는 파일 존재와 낱말 포함만 단언한다 / infra/terraform/modules/observability/main.tf 의 alert documentation 은 "원장은 GitHub Issue 에 있다" 한 줄뿐

- [ ] **[obs-11] 온콜·장애 알림 수신자가 정해져 있지 않다**
  - 사업 판단 · 0.5일(결정) + 0.5일(배선)
  - 남은 것: 결함 이슈를 만드는 어댑터에 assignee 지정이 없어 이슈가 누구에게도 배정되지 않는다. Discord 채널 분리(배포 알림 채널과 장애 알림 채널을 나눌 것인가)는 `.infra/spec.md` OPEN-03 으로 미결이고, 온콜 로테이션·연락처·에스컬레이션 시한을 적은 문서가 레포에 0건이다. 누가 언제 받는가를 사람이 먼저 정해야 하고, 그 결정이 있어야 이슈 assignee·Discord 채널·알림 시간대 배선이 성립한다.
  - 근거: src/infrastructure/ops/github_ledger.py:112-133 `open_entry` — title·body·labels 만 보내고 assignees 없음 / .infra/spec.md:412 OPEN-03 ("Discord 채널 분리 … 미정") / 명령 `grep -rn -i "on-call|oncall|당직" docs/ .infra/` → 온콜 로스터 0건, docs/audits/DIAGNOSIS_20260827_실서비스_전환.md:673 이 "장애 대응 — 알림·runbook·on-call" 을 **한 줄도 조사하지 않은 영역**으로 등재
  - 검증자 정정: '온콜 로테이션을 사람이 먼저 정해야 한다' 는 틀렸다. 그 결정은 이미 내려져 문서화돼 있다 — .infra/spec.md:117 의 결정 표에 '온콜 | 없음. 야간 무응답 허용 | F-14' 가 있고, §2 본문(:49)과 §4 제약(:84 F-14, :131)이 '4인 팀·상시 온콜 없음' 을 전제로 못박는다. 즉 '온콜 로스터 0건' 은 공백이 아니라 결정의 결과다. 실제 잔여는 훨씬 좁다: (1) github_ledger.open_entry 에 assignees 가 없어 이슈가 미배정으로 열린다, (2) OPEN-03(Discord 채널 분리)이 미결이다 — 그런데 그 항목의 심각도는 '低' 이고 blocks 는 W6 하나다. 따라서 business_decision 으로 분류할 만한 미결은 OPEN-03 하나이고, 공수도 '0.5일(결정)' 이 아니라 assignee 배선 수준이다. blocks_launch 도 false 다 — 운영 모델이 이미 무응답을 허용하므로 이것이 매장 오픈을 막지 않는다.

- [ ] **[obs-12] DB 백업은 선언돼 있으나 복원 절차 문서도 RPO/RTO 정의도 복구 훈련도 없다**
  - 코드 구현 · 1~2일
  - 남은 것: Cloud SQL 자동 백업·시점 복구·14개 보존과 지식 플레인 디스크 일 1회 스냅숏은 Terraform 에 선언돼 있다. 그러나 그 백업에서 되돌리는 절차가 문서로 없고, 목표 복구 시점(RPO)과 목표 복구 시간(RTO)이 정의돼 있지 않으며 복구를 한 번도 해 본 적이 없다. `deploy/gcp/restore-production-snapshot.sh` 는 Cloud Run 리비전·IAM·Scheduler 를 되돌리는 배포 롤백이지 데이터베이스 복구가 아니다. 데이터가 아직 없는 지금이 훈련 비용이 가장 낮다.
  - 근거: infra/terraform/modules/data/main.tf:66-74 (backup_configuration·point_in_time_recovery_enabled·retained_backups=14)·186-221 (knowledge_plane_snapshots) / deploy/gcp/restore-production-snapshot.sh (전 구간이 gcloud run/scheduler 대상) / 명령 `grep -rn -i "복원 절차|백업 복원|sql instances restore|복구 훈련" docs/ deploy/ scripts/` → docs/audits/production_readiness_20260903/infra.md:141-146 의 지적 인용뿐, 실제 절차 문서 0건

- [ ] **[obs-13] 시크릿 백업·에스크로 절차가 없다**
  - 시크릿 값 · 0.5일
  - 남은 것: 무작위 시크릿 4종(`at-rest-key`·`storeos-phone-hash-pepper`·`outbox-dispatch-hmac-key`·`tool-receipt-hmac-key`)은 레포의 어떤 스크립트도 만들어 주지 않고 사람이 손으로 넣는다. 그 값의 보관·복구 절차가 문서로 없다. 지금은 프로덕션에 데이터가 없어 무해하지만, 실매장 데이터가 들어간 뒤 `at-rest-key` 를 잃으면 암호화된 데이터를 되돌릴 수 없다. 값 보관 위치와 재해 시 복구 경로를 정해 문서화해야 한다.
  - 근거: docs/operations/HANDOFF_20260904_계정교체.md:170 — "🙋 손으로 만든다 | at-rest-key · storeos-phone-hash-pepper · outbox-dispatch-hmac-key · tool-receipt-hmac-key | 무작위 값. **레포의 어떤 스크립트도 만들어 주지 않는다**(실측)" / 명령 `grep -rn -i "secret.*백업|백업.*시크릿" docs/` → 0건

- [ ] **[obs-15] 트레이스 속성 값에 대한 PII 스캔 센서가 없다 (PLAN_51 SC-8 미완)**
  - 코드 구현 · 0.5일
  - 남은 것: 페이로드 redaction 은 `prepare_trace_export` 가 fail-closed 로 소유하고 실 런타임 경로에 배선돼 있다. 그러나 페이로드와 달리 OTLP **속성**은 봉투 필드를 그대로 투영하며 값 검사를 거치지 않는다. PLAN_51 이 정한 3중 검사 중 (a) 키 집합만 센서가 있고, (b) `payload_ref` 의 불투명 ref 형식 단언과 (c) 전 속성 값의 PII 패턴 스캔은 테스트에 없다. 유출은 새 키가 아니라 기존 키의 값으로 나가므로 이 두 단언을 추가해야 한다.
  - 근거: docs/plans/PLAN_51_langfuse_observability_completion.md:1918 `- [ ] SC-8 🔒 3중 검사 (Phase 7 T7.3 — 키 집합·값 형식·값 PII 스캔)` / test/unit/observability/test_trace_schema.py:105-115 — actor 신원 부재와 langsmith 접두사 부재만 단언 / test/security/test_trace_redaction.py:53-80 — payload 만 검사 / src/domain/services/observability.py:236-300 `to_langfuse_otlp_attributes` 에 값 스캔 없음

- [ ] **[obs-3] SLO 임계값은 테스트 파일 안에만 있고 런타임 소비자도 알림 경로도 0건이다**
  - 코드 구현 · 3~5일
  - 남은 것: `SLO_REQUIRED_METRICS` 6종(ttft_ms·error_rate·degraded_mode_rate·total_cost_krw·success_rate·hallucination_rate)과 판정 함수 `evaluate_slo_readiness` 는 정의돼 있으나 프로덕션 호출자가 없다. 임계값 숫자도 테스트 함수 안에만 존재하고 설정 파일이나 배포 env 어디에도 없다. 또한 GCP 알림 정책 6종은 전부 로그 이벤트 카운트 기반이라 이 6개 지표 중 어느 것도 위반 시 발화하지 않는다. 지표 방출·임계 설정·알림 정책 세 층이 모두 남았다.
  - 근거: 명령 `grep -rn "evaluate_slo_readiness|SLO_REQUIRED_METRICS" --include=*.py .` → src/domain/services/observability.py:78,480,487,496 과 test/unit/observability/test_slo_readiness.py 뿐(프로덕션 호출자 0) / 임계값 상수는 test/unit/observability/test_slo_readiness.py:14-21 안에만 있다 / infra/terraform/modules/observability/main.tf:25-95 의 지표는 api_5xx·tick_failed·outbox_dead_letter·unhandled_exception·job_failed·tick_completed 여섯뿐

- [ ] **[obs-4] 알림 발화 → GitHub Issue 관통이 한 번도 실물로 검증되지 않았다**
  - 코드 구현 · 1일
  - 남은 것: PLAN_62 Phase 5 는 코드 100% 로 표시돼 있으나, 그 Phase 가 스스로 정한 품질 게이트 두 건(의도적 500 주입 후 15분 내 Issue 생성 · 같은 오류 10회 시 Issue 1개)을 실행하지 못했다고 같은 문서가 적는다. 단위 테스트는 전부 대역이므로 Pub/Sub push → ops-relay → GitHub API 의 실제 관통은 미증명이다. 살아 있는 GCP 프로젝트와 이슈 트래커 토큰이 생긴 뒤 이 두 게이트를 실행해야 한다.
  - 근거: docs/plans/PLAN_62_production_platform_v2.md 「Phase 5 실행 기록 · 품질 게이트 실측」 — "계획서의 나머지 두 게이트(의도적 500 주입 후 15분 내 Issue 생성 · 같은 오류 10회 시 Issue 1개)는 살아 있는 GCP와 GitHub 토큰을 요구하므로 실행하지 못했다. 단위 검증이 그것을 대신하지 않는다." / docs/audits/production_readiness_20260903/infra.md:22-30 — 라이브에서 알림이 이미 발화했으나 구독자 0이라 전부 폐기됐다는 실측
  - 검증자 정정: 잔여 사실은 맞다. 그러나 blocks_launch 는 false 로 정정한다. 이것은 배포 후 검증 절차이지 매장에 서비스를 여는 기능 경로가 아니다 — 알림→Issue 관통이 미검증이어도 점주 요청은 처리된다. 게다가 이 검증은 obs-14(프로젝트 생성·apply)와 obs-6(릴레이 이미지 경로) 뒤에만 실행 가능하므로, 그 둘을 차단으로 두고 이것을 또 차단으로 두면 같은 차단을 세 번 세는 것이다.

- [ ] **[obs-5] ops-relay 에 Discord 웹훅이 배선되지 않아 장애 알림이 채팅으로 나가지 않는다**
  - 코드 구현 · 0.5일
  - 남은 것: `ops_relay_main.build_record_defect_from_env` 는 `OPS_DISCORD_WEBHOOK_URL` 을 읽고, 값이 https 로 시작하지 않으면 미러를 조용히 떨어뜨린다. 그런데 prod Terraform 의 `relay_env`·`relay_secret_refs` 에 그 키가 없고, Secret Manager 항목도 선언돼 있지 않다. 따라서 프로덕션에서 결함은 GitHub Issue 에만 남고 채팅 알림은 0건이 된다. `.infra/spec.md` 가 적은 성공 기준("15분 안에 Issue가 열리고 Discord에 알림이 온다")의 절반이 배선 공백으로 성립하지 않는다. 시크릿 항목 선언·접근자 바인딩·relay_secret_refs 추가가 남았다.
  - 근거: infra/terraform/envs/prod/main.tf:372-382 — relay_env 는 APP_ENV·LOG_LEVEL·OPS_ISSUE_TRACKER_REPO 셋, relay_secret_refs 는 OPS_ISSUE_TRACKER_TOKEN 하나뿐 / src/infrastructure/api/ops_relay_main.py:88-92 / src/infrastructure/ops/discord_mirror.py:37-40 / 명령 `grep -rn OPS_DISCORD_WEBHOOK_URL` → .env.example:372·소스·테스트만, infra/·deploy/·.github/ 0건 / .infra/spec.md:52

- [ ] **[obs-7] Cloud SQL·GCE·web·비용을 감시하는 알림이 하나도 없다**
  - 코드 구현 · 1~2일
  - 남은 것: 선언된 알림 정책 6종은 전부 Cloud Run 로그 기반이다. 데이터 평면(Cloud SQL CPU·메모리·디스크·커넥션 수·인스턴스 다운), 지식 플레인 GCE 가동, web 표면 5xx, 예산 초과를 감시하는 지표가 Terraform 에 0건이다. 따라서 데이터 평면 장애가 항상 애플리케이션 5xx 로 번역돼 도달하고 원인 층과 증상 층이 어긋난다. 특히 `STOREOS_DB_POOL_MAX=3` 이 맞는 값인지 재는 유일한 수단인 `num_backends` 지표가 없다. Cloud SQL 4종·GCE 2종·web 5xx·예산 알림 추가가 남았다.
  - 근거: 명령 `grep -rn "cloudsql|database/cpu|num_backends|instance/uptime|budget" infra/terraform/ --include=*.tf` → 0건 / infra/terraform/modules/observability/main.tf:25-95(counting_metrics 5종)·97-107(heartbeat 1종)·업타임은 api 하나(`/healthz`)뿐 / docs/audits/production_readiness_20260903/infra.md:45-60 (감시하지 않는 실패 유형 8종 표)

- [ ] **[obs-8] web(Next.js) 표면에 구조화 로깅이 전혀 없어 사용자 표면 오류가 지표에 잡히지 않는다**
  - 코드 구현 · 1일
  - 남은 것: `.infra/spec.md` W7 이 "web 측 구조화 로깅"을 산출물로 요구했으나 `web/` 에 로거 모듈이 없고 `web/app` 전체에 console 호출조차 0건이다. 백엔드는 `configure_json_logging` 으로 severity·event 필드를 내지만 web 은 아무것도 내지 않으므로, 로그 기반 지표가 web 오류를 셀 수 없다. web 전용 JSON 로거와 그것을 거르는 로그 기반 지표·알림을 함께 만들어야 한다.
  - 근거: 명령 `grep -rn "console\.(error|warn|log)" web/app --include=*.ts --include=*.tsx | wc -l` → 0 / `find web -name "*log*"` → login-reason.ts·alert-dialog.test.ts 등 무관 파일뿐 / .infra/spec.md:576-580 (W7 수용 기준: "서버 측 오류가 §12.1 규약으로 로깅되어 W3의 지표에 잡힌다") / docs/audits/production_readiness_20260903/infra.md:57 ("web 표면 장애 | 없음 | 사용자만 안다")

- [ ] **[obs-9] tick 부재 알림이 최초 기동에서는 구조적으로 발화하지 못한다**
  - 코드 구현 · 0.5일
  - 남은 것: `condition_absent` 는 해당 지표에 데이터가 한 번이라도 들어온 적이 있어야 성립한다. `tick_completed` 시계열이 한 번도 만들어진 적이 없으면 감시할 대상 자체가 없으므로, "루프가 처음부터 돌지 않는다"는 잡지 못하고 "돌다가 멈췄다"만 잡는다. 첫 배포 직후가 정확히 그 상태다. 배포 후 게이트에서 tick 을 1회 강제 실행해 시계열을 만들거나, Cloud Scheduler attempt_count 를 함께 감시하는 보완이 남았다.
  - 근거: docs/audits/production_readiness_20260903/infra.md:34-43 — 공식 문서 인용 "The condition won't be met when the subsystem that writes metric data has never written a data point." + 라이브 timeSeries 0개 실측 / infra/terraform/modules/observability/main.tf 의 `google_monitoring_alert_policy "heartbeat_absent"` 블록(absence_duration=900s)
  - 검증자 정정: 결론은 맞지만 잔여 작업의 서술이 틀렸다. 제안한 보완 중 '배포 후 게이트에서 tick 을 1회 강제 실행' 은 **이미 워크플로에 있다** — backend-deploy.yml:747-750 이 promote 단계에서 POST <service_url>/tick 을 치고 .status=="ok" 를 요구한다. 문제는 그것이 없다는 것이 아니라 **대상이 틀렸다는 것**이다: service_url 은 api 서비스인데 /tick 은 2026-09-03(D62-04)에 worker 로 옮겨져 api 표면에 없다. 따라서 잔여는 '강제 실행을 추가한다' 가 아니라 '이미 있는 강제 실행의 대상을 worker 로 고친다' 이고, 그것을 고치면 시계열 문제도 함께 닫힌다(별도로 missed 에 등재했다).

### 지식 플레인 · 9건 (차단 5)

- [ ] **[okf-1] 법령 코퍼스 적재 진입점이 운영 이미지에 없고 그것을 돌릴 Job 도 없다**
  - 🔴 차단 · 코드 구현 · 1일
  - 남은 것: 전 14법령을 적재하는 진입점은 `scripts/workers/run_law_ingest.py` 하나인데, 운영 워커 이미지(`deploy/local/ingest-worker/Dockerfile`)의 COPY 목록에 그 파일이 없다. 따라서 Cloud Run Job 을 만들어도 컨테이너 안에 실행 파일이 없다. 또한 Terraform 이 선언한 Job 9종과 backend-deploy.yml 이 만드는 Job 어디에도 법령 적재 잡이 없어서, 운영에서 코퍼스를 채울 경로 자체가 존재하지 않는다. 법령 개정 반영 cron(PLAN_32B §5.3 '배포 묶음 G')도 같은 이유로 미착수다.
  - 근거: deploy/local/ingest-worker/Dockerfile:79-102 (COPY 대상은 run_okf_purge_worker.py·run_okf_ingest_worker.py·smoke·digest 번들뿐) · scripts/README.md:36 "| `run_law_ingest.py` | 법령 코퍼스 인입 | ⚠️ **이미지에 없다** |" · scripts/README.md:40-42 "마지막 둘은 deploy/ 의 어떤 Dockerfile 에도 COPY 되지 않는다(2026-09-03 실측)" · infra/terraform/modules/runtime/main.tf:112-195 (Job 목록: grants-ingest·dossier-worker·observation-projection·automation-scheduler·okf-ingest·okf-purge — 법령 적재 없음)

- [ ] **[okf-2] 법제처 OC 키(LAW_OC)가 운영 시크릿 목록 어디에도 없다**
  - 🔴 차단 · 시크릿 값 · 0.5일
  - 남은 것: 법령 적재는 `LAW_OC`(법제처 Open API 식별자)를 요구하는데, 이 키는 Terraform 시크릿 22개 지도에도, 부트스트랩 스크립트의 RUNTIME_SECRET_KEYS 18개에도, backend-deploy.yml 의 시크릿 맵에도 들어 있지 않다. 로컬 `.env.local` 에는 값이 있으므로 발급 자체는 끝났고, 남은 것은 Secret Manager 항목 신설과 배포 배선이다. 이 키가 없으면 fetch 자체가 불가능하므로 코퍼스가 영구히 빈 상태로 남는다.
  - 근거: grep -rn "LAW_OC" infra/terraform .github/workflows deploy/gcp → 0건 · infra/terraform/envs/prod/main.tf:145-163(runtime_secret_by_env 18개에 LAW_OC 없음) · deploy/gcp/bootstrap-production.sh:31-50(RUNTIME_SECRET_KEYS 18개에 없음) · scripts/workers/run_law_ingest.py:21 "| `LAW_OC` | 법제처 Open API 식별자. 없으면 fetch 자체가 불가 |" · 로컬 확인: `.env.local` 에 LAW_OC 값 존재(길이 10)
  - 검증자 정정: evidence 한 줄을 넓혀 둔다. LAW_OC 는 '운영 시크릿 목록 어디에도 없다' 가 정확하지만, 레포 전체에서 0건은 아니다 — .env.example:117 에 문서화돼 있고 .github/workflows/live-adapter-checks.yml:100 이 이미 secrets.LAW_OC 를 참조한다(과거 실측상 빈 값으로 저장돼 그 잡이 16전 16패였다). 즉 신설해야 하는 것은 Secret Manager 항목과 Terraform·bootstrap·backend-deploy 배선이고, GitHub Actions 시크릿 참조는 이미 있다.

- [ ] **[okf-3] OKF_INGEST_TENANT_ID 가 배포 설정에 없어 인입 워커가 운영에서 조립 전에 죽는다**
  - 🔴 차단 · 코드 구현 · 0.5일
  - 남은 것: `build_okf_ingest_run_context` 는 `APP_ENV=prod` 에서 `OKF_INGEST_TENANT_ID` 가 비면 RuntimeError 를 던진다. 그런데 이 키는 `.env.example`·`deploy/gcp/production.env.example`·backend-deploy.yml 의 runtime_env·Terraform runtime_env 어디에도 없고, 테스트와 문서에도 0건이다. okf-ingest Cloud Run Job 은 그 runtime_env 를 그대로 받으므로 매 10분마다 예외로 종료된다. 결과는 업로드 잡이 pending 으로 계속 쌓이는 것이다.
  - 근거: src/infrastructure/composition/runtime.py:2863-2868 (`raise RuntimeError(f"APP_ENV=prod requires {OKF_INGEST_TENANT_ENV} for OKF corpus ingestion")`) · runtime.py:2761 `OKF_INGEST_TENANT_ENV = "OKF_INGEST_TENANT_ID"` · grep -rn "OKF_INGEST_TENANT" test/ docs/ .github/ infra/ deploy/ .env.example → 0건 · .github/workflows/backend-deploy.yml:664(runtime_env 정의) 및 :929(`--set-env-vars "$RUNTIME_ENV"` 로 okf-ingest Job 에 그대로 전달)
  - 검증자 정정: 핵심 주장은 전부 사실이나 evidence 한 줄이 틀렸다. 'grep -rn OKF_INGEST_TENANT test/ docs/ ... → 0건' 은 test/ 와 docs/ 에서 거짓이다 — test/unit/okf/test_ingest_run_context.py 가 이 키를 3곳에서 쓰고(:20·:33·:47, prod RuntimeError 를 단언한다), docs/audits/DIAGNOSIS_20260827_실서비스_전환.md:599 와 docs/audits/diagnosis_20260827_원본/05_prod_readiness.md:93 이 이 키를 사람 설정 항목으로 등재해 뒀다. 0건인 곳은 .env.example·.github/·infra/·deploy/ 넷이며, 그 넷이 실제 차단이다.

- [ ] **[okf-4] 국외이전 게이트가 미해소인 채로 테넌트 문서 업로드가 켜져 있다**
  - 🔴 차단 · 법무 · 플래그 OFF 0.5일 / 동의 항목 추가 1~2일 + 법무 문안 대기 / in-VPC 엔드포인트 1~2주
  - 남은 것: PLAN_32 §0.4 는 '실매장 PII 인입 전 ⓐ in-VPC 임베딩 엔드포인트 전환 또는 ⓑ W0.4 국외이전 동의 확보' 중 하나를 게이트로 못박았다. 두 가지 모두 미완이다. 운영 배포는 `KP_EMBEDDING_PROVIDER=openai` 를 싣고, 임베더는 `data_class="internal"`·`allowed_provider_transfer=True` 로 하드코딩돼 있으며, 웹 동의 항목에는 국외이전 항목이 없다. 따라서 업로드 기능을 켠 채 출시하려면 동의 항목을 추가하거나 플래그를 끄는 판단이 선행돼야 한다.
  - 근거: .env.example:143 "KP_EMBEDDING_PROVIDER=openai # openai(1차 잠정) | invpc(목표). invpc 전환 전엔 실매장 PII 인입 금지(국외이전)" · .github/workflows/backend-deploy.yml:664 (runtime_env 에 `KP_EMBEDDING_PROVIDER=openai`) · src/infrastructure/composition/runtime.py:2725-2726 (`data_class="internal"`, `allowed_provider_transfer=True`) · web/lib/consent-terms.ts:41-60 (CONSENT_TERMS 에 국외이전 항목 없음, CONSENT_VERSION='draft-2026-08-17') · deploy/gcp/production.env.example:25 (PLAN40_ENABLED_FEATURE_FLAGS 에 KNOWLEDGE_CORPUS_UPLOAD 포함)
  - 검증자 정정: 두 가지를 덧붙여 판단 범위를 좁힌다. 첫째, 이 게이트는 테넌트 문서 업로드에만 걸린다 — 법령 코퍼스는 src/infrastructure/okf/law_concept.py:38 이 sensitivity='public' 로 적재하므로 국외이전 대상이 아니다(같은 줄 주석이 'PII 0(국외이전 게이트 무관)' 이라 적는다). 둘째, 플래그를 끄는 선택지는 코드 변경 0이다 — PLAN40_ENABLED_FEATURE_FLAGS 는 backend-deploy.yml:109 에서 GitHub variable 로 주입되고 production.env.example:25 는 예시일 뿐이다.

- [ ] **[okf-5] 지식 플레인 VM 과 OKF Job·Scheduler 가 새 GCP 프로젝트에 아직 없다**
  - 🔴 차단 · 외부 인프라 · 외부 대기(신규 계정 할당량) + 개발 1~2일
  - 남은 것: kp-db(PG16+AGE+pgvector) GCE VM 은 2026-09-04 에 한 번 세워 마이그레이션만 돌렸으나, 같은 날 계정 교체 결정으로 프로젝트와 Terraform 상태를 버렸다. Terraform 은 VM·스냅숏·방화벽과 okf-ingest·okf-purge Job 을 선언하고 있지만 apply 는 0회이며, backend-deploy.yml 이 요구하는 GitHub production 변수 `GCP_KP_INGEST_SECRET_REF`(기본값 없음)와 `GCP_OKF_*` 4개도 채워져야 한다. 새 계정에서 프로젝트 생성부터 다시 시작하는 외부 작업이다.
  - 근거: docs/operations/HANDOFF_20260904_계정교체.md:33-34 "프로덕션은 한 번도 부팅에 성공한 적이 없다. 지식 플레인 VM 은 09-04 에 세워 마이그레이션만 돌린 상태다" · 같은 파일 :46-49(Terraform 상태·프로젝트 id 상실) · .infra/ledger.yaml:59 "프로젝트는 2026-09-03 에 만들었고 결제를 연결했다. apply 는 아직 0회다" · infra/terraform/modules/data/main.tf:100-268(kp VM·디스크·스냅숏·방화벽 선언) · infra/terraform/modules/runtime/main.tf:169-195(okf-ingest·okf-purge Job 선언) · .github/workflows/backend-deploy.yml:86 `KP_INGEST_SECRET_REF: ${{ vars.GCP_KP_INGEST_SECRET_REF }}`(기본값 없음)
  - 검증자 정정: 'GCP_OKF_* 4개도 채워져야 한다' 는 틀렸다. 넷 다 backend-deploy.yml 에서 리터럴 기본값을 갖는다 — :74 GCP_OKF_INGEST_JOB || 'store-os-okf-ingest', :75 GCP_OKF_PURGE_JOB || 'store-os-okf-purge', :78 GCP_OKF_INGEST_SCHEDULE || '*/10 * * * *', :82 GCP_OKF_PURGE_SCHEDULE || '*/5 * * * *'. 따라서 비워 두어도 배포가 돈다. 기본값이 없어 반드시 채워야 하는 것은 :86 GCP_KP_INGEST_SECRET_REF 하나다. 나머지(VM·Job·Scheduler 가 새 프로젝트에 없다, Terraform apply 0회, 프로젝트·상태 상실)는 사실이다.

- [ ] **[okf-6] cid 충돌로 조문 26건이 덮어써지고 적재 배치가 항상 실패로 끝난다**
  - 코드 구현 · 0.5~1일
  - 남은 것: 전 14법령 적재를 실제로 돌린 결과 2,014조문을 가져왔으나 kp-db 에는 1,988행만 남았다. 손실은 편장절이 많은 소득세법(-11)·산업안전보건법(-5)·부가가치세법(-5)에 몰려 있고, 원인은 `article_key` 가 없을 때 조문번호로 fallback 하면서 concept_id 가 겹치는 것이다. 현재 진입점은 충돌이 하나라도 있으면 exit 1 을 반환하므로, 이 상태로 운영 cron 을 걸면 잡이 매번 실패로 보고된다. 따라서 fallback 디스크리미네이터를 고쳐야 적재를 성공으로 마칠 수 있다.
  - 근거: scripts/workers/run_law_ingest.py:93-96 "전14법령 첫 적재가 2,014조문을 보고했는데 kp-db 에는 1,988행만 남았다(-26)" · src/infrastructure/composition/runtime.py:637-668(충돌 수집·error 로그) · scripts/workers/run_law_ingest.py:122-136(충돌 존재 시 return 1) · src/infrastructure/okf/law_concept.py:28-29 (`discriminator = law_text.article_key or law_text.article_no`)
  - 검증자 정정: 조사자가 밝히지 않은 사실 하나를 보탠다. article_key 디스크리미네이터는 이미 2026-06-27 커밋(c4cdb4ff)에 들어가 있고, -26 손실 실측은 2026-08-19 다. 즉 이 손실은 '아직 안 고친 것' 이 아니라 '고친 뒤에도 남은 것' 이며, 원인은 조사자 말대로 article_key 가 빈 편장절 row 다(src/infrastructure/drivers/law.py:84 가 '조문키' 를 그대로 옮기고 없으면 빈 문자열이다). 또한 이 충돌을 재현하는 테스트가 레포에 없다 — 고치더라도 회귀 센서가 붙지 않는다.

- [ ] **[okf-7] A7 임베딩 차원 동결의 근거인 검색 적중 측정기(hit@5)가 없다**
  - 코드 구현 · 2~4일 (출시 후로 미뤄도 된다 · 공개 법령은 PII 0 이라 현행 1536 으로 출시 가능)
  - 남은 것: 1536차원은 사실상 이미 동결돼 있다. 마이그레이션이 `vector(1536)` 으로 컬럼을 만들었고 운영 배포 env 가 모델·차원을 핀하고 있기 때문이다. 동결을 '못 닫는' 것은 값이 아니라 근거다. PLAN_32A L5 가 정한 주 게이트 지표 `hit@5` 러너가 레포에 없고, golden 러너는 noise_ratio·modal_searchable_rate·content_block_count 세 가지 결정론 지표만 낸다. 또한 비교 대상인 in-VPC KURE/Vertex 엔드포인트가 없어 A/B 자체가 성립하지 않는다.
  - 근거: src/infrastructure/persistence/kp_migrations/0001_okf.sql:17 `embedding vector(1536) NOT NULL` · .github/workflows/backend-deploy.yml:664 (`KP_EMBEDDING_MODEL=text-embedding-3-small|KP_EMBEDDING_DIM=1536`) · src/domain/services/golden_runner.py:41-58 (_metrics 가 세 지표만 산출) · grep -rn "hit@5|hit_at_5" src/ test/ scripts/ → 0건 · test/data/golden/ 에 6형태 JSON 존재(질의·정답 청크 없음)

- [ ] **[okf-8] 인입 비용 정책은 확정됐으나 실효 상한이 사실상 없다**
  - 사업 판단 · 0.5일 (OKF_INGEST_CEILING_KRW 운영값 결정 + 문서당 페이지 상한 구현)
  - 남은 것: 정책 판단은 끝났다. 2026-06-26 에 richness-first(소규모 1회성 코퍼스라 인입 지출 허용), 2026-08-18 에 결정 (c)(가공비는 회사 부담, 남용은 매장별 보유량 상한이 차단), 2026-08-19 에 비용 상한 해제가 정해졌다. 다만 남은 방어선이 얇다. 플랫폼 원장 기본 상한이 10억원이라 폭주를 청구서보다 먼저 잡지 못하고, PLAN_32A L2 가 약속한 '문서당 모달리티·페이지 절대 상한' 은 구현되지 않았다. 보유량 상한(200건·500MB·시간당 60건)만 실재한다.
  - 근거: src/infrastructure/composition/parts.py:2557 `_OKF_INGEST_DEFAULT_CEILING_KRW = 1_000_000_000` · parts.py:2560-2574(docstring 은 '기본값을 넉넉하지 않게 잡아'라고 적는데 값은 10억원) · parts.py:2528 "사용자 결정 2026-08-19: 비용 상한 해제(운영 기본값까지). runaway backstop 만 남긴다" · src/domain/services/knowledge_quota.py:41-46(200건·500MB·시간당 60건) · grep -rn "max_pages" src/infrastructure/okf/ → 0건
  - 검증자 정정: 줄 번호만 정정한다(2026-09-05 composition 패키지 분할로 밀렸다). 실제 위치는 parts.py:2526 OKF_INGEST_CEILING_ENV, :2528 '비용 상한 해제' 주석, :2557 _OKF_INGEST_DEFAULT_CEILING_KRW = 1_000_000_000, :2564 '넉넉하지 않게' 문구, :2573 env_int 호출이다. 조사자가 적은 2557/2560-2574/2528 중 2557 은 우연히 맞았고 나머지는 어긋난다.

- [ ] **[okf-9] PLAN_32 §8 이 요구한 5경로 egress 센서가 없다**
  - 코드 구현 · 1일
  - 남은 것: 계획서는 임베딩·LLM·VLM·rerank·parser backend 다섯 경로 전부에 대해 통제 밖 egress 0 을 단언하는 `test/security/test_okf_egress.py` 를 요구한다. 그 파일이 없다. vision 경로는 `test_okf_vision_gateway.py` 가, 드라이버 egress 는 `test_egress_allowlist.py` 가 부분적으로 덮지만, 다섯 경로를 한 자리에서 단언하는 센서는 부재한다. parser backend 의 로컬성은 이미지 프리페치와 `--network none` 파싱으로 입증돼 있으므로 남은 것은 센서 등재다.
  - 근거: docs/plans/PLAN_32_okf_knowledge_plane_raganything.md:299 "- [ ] `test/security/test_okf_egress.py`: 5경로(임베딩·LLM·VLM·rerank·parser backend) 외부 host egress 0" · ls test/security/ → test_okf_egress.py 없음(okf 관련 7개는 adapter_kp_rls·cypher_injection·cypher_static_guard·injection·kp_rls·retrieval_wiring·search_injection) · test/security/test_egress_allowlist.py:18-70(드라이버 allowlist 5개 테스트, OKF 5경로 아님)

### CI·공급망 · 15건 (차단 3)

- [ ] **[ci-10] GitHub 변수가 비어 있어 배포와 표류 점검이 인증 단계에서 죽는다**
  - 🔴 차단 · 외부 인프라 · GCP 부트스트랩 이후 0.5일
  - 남은 것: 배포 워크플로 둘은 vars.GCP_WORKLOAD_IDENTITY_PROVIDER 등 레포 변수를 읽는데 레포 수준 변수는 0개다. production 환경에는 GCP_PROJECT_ID 와 GCP_REGION 두 개만 있고 환경 시크릿은 0개이며, 워크플로 자신이 이 플랜에서 환경 스코프 값은 런타임에 빈 문자열이라고 기록해 두었다. 그래서 infra-drift 의 drift 잡이 매일 google-github-actions/auth 에서 실패한다. 따라서 GCP 부트스트랩을 마친 뒤 scripts/ops/emit_github_variables.py 로 변수를 채우는 작업이 배포의 선행 조건이다.
  - 근거: gh variable list → 빈 출력. gh api repos/verydeeeeplearning/storemanager/environments/production/variables → total_count 2 ['GCP_PROJECT_ID','GCP_REGION']; .../secrets → total_count 0. gh run view 33991651050 --log-failed → '##[error]google-github-actions/auth failed with: the GitHub Action workflow must specify exactly one of "workload_identity_provider" or "credentials_json"'. .github/workflows/web-deploy.yml:29-36

- [ ] **[ci-14] CI 개선분 48커밋이 푸시도 머지도 되지 않아 검증된 적이 없다**
  - 🔴 차단 · 코드 구현 · 0.5~1일
  - 남은 것: 작업 브랜치의 HEAD 는 원격 브랜치보다도 48커밋 앞서 있고, 300개 파일에 17,622행이 추가된 상태다. backend-tests 와 e2e 는 pull_request 와 main 으로의 push 에서만 돌기 때문에, PR 을 열기 전까지 이 변경은 CI 를 한 번도 통과하지 않는다. 이 브랜치의 마지막 CI 실행은 2026-09-03 이며 그 이후의 모든 작업이 미검증이다. 여기에는 harness 잡 분리, eslint 게이트, dependabot 설정처럼 CI 자체를 고치는 변경이 포함돼 있다.
  - 근거: git rev-list --count origin/demo/cheongsolro9..HEAD → 48; git rev-list --count origin/main..HEAD → 48; git diff --stat origin/main..HEAD → '300 files changed, 17622 insertions(+), 3921 deletions(-)'. gh pr list --state open → 빈 목록. gh run list --branch demo/cheongsolro9 --limit 5 → 최근 실행이 전부 2026-09-03

- [ ] **[ci-5] 컨테이너 이미지 취약점 게이트가 한 번도 실행된 적이 없다**
  - 🔴 차단 · 코드 구현 · 0.5~1일
  - 남은 것: trivy 스텝은 backend-deploy 와 web-deploy 두 곳에 배선돼 있지만, web-deploy 는 실행 이력이 0건이고 backend-deploy 는 유일한 실행(2026-07-13)이 게이트 잡에서 실패해 deploy 잡이 건너뛰어졌다. 따라서 HIGH 또는 CRITICAL 취약점이 실제로 몇 건 잡히는지 아무도 모른다. 이 게이트는 exit-code 1 로 배포를 막도록 설정돼 있으므로, 첫 실제 배포에서 처음 발화하면 그 자리에서 출시가 멈춘다. 출시 전에 후보 이미지를 한 번 빌드해 trivy 를 돌려 보는 리허설이 필요하다.
  - 근거: gh run list --workflow web-deploy.yml → 빈 목록. gh run view 29256300183 → gate/pytest 의 'Fresh readiness manifest gate' 가 X, deploy 잡은 '- deploy in 0s'(skipped). .github/workflows/web-deploy.yml:126-133 및 backend-deploy.yml:387-395 (exit-code: '1', severity: HIGH,CRITICAL)

- [ ] **[ci-1] GitHub 무료 플랜이라 필수 체크를 걸 수 없고, 그 결과 지금 머지는 아무것도 검증하지 않는다**
  - 사업 판단 · 결제 0.5시간 · 개발 0일
  - 남은 것: 레포는 private 이고 소유자 플랜이 무료라서 branch protection API 와 ruleset API 가 둘 다 403 을 반환한다. 따라서 backend-tests 의 네 잡(quality·harness·pytest·release-readiness)과 e2e 는 빨개도 머지를 막지 못하고, 실제로 main 의 최신 머지 커밋은 backend-tests 가 빨간 채로 들어갔다. 출시 자체는 유료 전환 없이도 가능하므로 이것은 사업 판단이며, GitHub Pro 로 올리면 필수 체크와 Actions 분 상향을 함께 얻는다. 유료 전환을 하지 않기로 정하면 CONTRIBUTING.md §5 의 사람 확인 절차를 출시 후에도 유지해야 한다.
  - 근거: gh api repos/verydeeeeplearning/storemanager/branches/main/protection → {"message":"Upgrade to GitHub Pro or make this repository public to enable this feature.","status":"403"}; 같은 명령의 rulesets 도 403. .github/workflows/backend-tests.yml:267-274 (required_checks 목록과 '아직 지정할 수 없다'). gh run view 33783574603 → main push 의 backend-tests 가 failure

- [ ] **[ci-11] web-deploy 에는 롤백 경로가 없다**
  - 코드 구현 · 0.5일
  - 남은 것: web-deploy 는 무트래픽 후보를 띄워 확인한 뒤 트래픽을 100퍼센트로 옮기고 다시 스모크를 친다. 그런데 그 스모크가 실패하면 워크플로는 exit 1 로 끝날 뿐이고, 트래픽은 이미 깨진 리비전에 100퍼센트로 남는다. 이 파일은 197행이 전부이며 always 조건의 복원 스텝이 없다. 반면 backend-deploy 에는 스냅샷 캡처와 자동 복원 스텝이 있으므로, 같은 형태를 web 쪽에 옮기는 작업이 남아 있다.
  - 근거: .github/workflows/web-deploy.yml:186-197 이 파일의 마지막 스텝이고(wc -l → 197) 'update-traffic … =100' 뒤 스모크 실패 시 exit 1 로 종료한다. 대조: .github/workflows/backend-deploy.yml:1008-1015 'Restore production after failure or cancellation' → bash deploy/gcp/restore-production-snapshot.sh

- [ ] **[ci-12] 배포 롤백을 사람이 손으로 하는 절차서가 없다**
  - 코드 구현 · 0.5일
  - 남은 것: docs/runbooks 에는 의존성 장애, 키 유출, 보안 사고 세 건만 있고 배포 롤백 런북이 없다. 자동 복원은 backend-deploy 안의 스크립트가 담당하지만, digest 없는 리비전을 회수한 뒤에는 스키마가 forward-only 라서 자동 롤백이 의도적으로 꺼진다. 그 상태에서 워크플로는 오류 메시지 한 줄만 남기고 사람에게 넘긴다. 따라서 그 지점부터의 수동 복구 절차를 문서로 남기는 작업이 필요하다.
  - 근거: ls docs/runbooks/ → dependency-failure.md · key-rotation-20260815-leak.md · security-incident.md 셋뿐. .github/workflows/backend-deploy.yml:1017-1022 ('automatic schema-v1 rollback is disabled. Keep the v2 candidate active, fix the contract job, and rerun this workflow.')

- [ ] **[ci-13] 워크플로 둘이 액션을 가변 태그로 부른다**
  - 코드 구현 · 0.5시간
  - 남은 것: 다른 워크플로는 모든 액션을 40자리 커밋 SHA 로 고정하는데, infra-drift 와 ops-remediation 은 v4, v3, v2, v5 같은 태그를 그대로 쓴다. 태그는 다시 붙일 수 있으므로 상류 저장소가 침해되면 그 태그를 통해 임의 코드가 러너에서 실행된다. 특히 infra-drift 의 drift 잡은 id-token: write 권한을 가지므로 GCP 자격 증명에 닿는다. 따라서 아홉 곳을 SHA 로 고정하는 작업이 남아 있다.
  - 근거: grep -rn 'uses: [a-zA-Z]' .github/workflows/ | grep -v '@[0-9a-f]\{40\}' → infra-drift.yml:51,53,106,108,113 · ops-remediation.yml:64,66,125,129 (총 9건). 대조: e2e.yml:25-27 은 모두 SHA 고정

- [ ] **[ci-15] ops-remediation 자동 수정 워크플로가 한 번도 실행된 적이 없다**
  - 코드 구현 · 0.5일
  - 남은 것: 이 워크플로는 결함 이슈에 라벨이 붙으면 수정 PR 을 제안하도록 origin/main 에 들어가 있는데, 실행 이력이 0건이다. 따라서 라벨 게이트, 시도 상한, propose-only 권한 경계가 실제로 의도대로 동작하는지 확인된 적이 없다. 출시 후 자동 대응 루프를 켤 생각이라면 workflow_dispatch 로 한 번 돌려 보는 검증이 선행돼야 한다. 켜지 않기로 정하면 파일을 지우거나 비활성 사유를 적어 두는 편이 낫다.
  - 근거: gh run list --workflow ops-remediation.yml → 빈 목록. git ls-tree --name-only origin/main .github/workflows/ 에는 ops-remediation.yml 이 존재. .github/workflows/ops-remediation.yml:26-34 (issues labeled · workflow_dispatch)

- [ ] **[ci-2] Actions 분 한도 소진으로 CI 가 통째로 멈춘 적이 있고, 배포 게이트가 같은 분을 쓴다**
  - 사업 판단 · 결제 0.5시간 · 개발 0일
  - 남은 것: 2026-08-30 의 실행 3건은 3~6초 만에 죽었고 원인은 코드가 아니라 결제 한도였다. backend-deploy 와 web-deploy 는 gate 잡에서 backend-tests·e2e 워크플로 전체를 uses 로 호출하므로, 분이 없으면 배포를 시작조차 할 수 없다. pytest 잡 하나가 26분이고 e2e 가 8분이라 PR 한 건이 약 35분을 쓰므로, 무료 2,000분으로는 월 50여 건이 상한이다. 따라서 출시 전에 지출 한도를 올리거나 유료 플랜으로 전환하는 결정이 필요하다.
  - 근거: gh run view 33316934188 (2026-08-30 main push, backend-tests) → 주석 'The job was not started because recent account payments have failed or your spending limit needs to be increased'; pytest 3초·quality 4초·release-readiness skipped. .github/workflows/backend-deploy.yml:14-16 (gate: uses: ./.github/workflows/backend-tests.yml)
  - 검증자 정정: 사실 관계는 전부 맞으나 blocks_launch=true 가 근거를 넘어선다. 분 소진은 2026-08-30 의 과거 사건이고 현재는 분이 있다. gh run list --branch demo/cheongsolro9 → 2026-09-03 의 backend-tests 가 27m52s 를 완주했고, gh run list --branch main → 2026-09-04·09-05 의 schedule 실행도 정상 기동했다. 따라서 이것은 되풀이되는 비용 위험이자 사업 판단이며, 지금 배포를 막고 있는 상태가 아니다. 다만 배포 게이트가 같은 분을 쓴다는 구조적 지적은 맞다(backend-deploy.yml:15-16 'gate: uses: ./.github/workflows/backend-tests.yml', web-deploy.yml:23-24 'uses: ./.github/workflows/e2e.yml').

- [ ] **[ci-3] 의존성 취약점 점검이 CI 에도 GitHub 설정에도 없다**
  - 외부 인프라 · 설정 0.5시간 · CI 스캔 추가 0.5일
  - 남은 것: 워크플로 10개 어디에도 pip-audit·npm audit·osv-scanner·semgrep·bandit 호출이 없다. GitHub 쪽 안전망도 전부 꺼져 있어서 Dependabot 보안 알림, 코드 스캐닝, 시크릿 스캐닝이 모두 비활성이다. 따라서 uv.lock 과 pnpm-lock.yaml 이 고정하는 의존성에 알려진 취약점이 생겨도 알려 주는 장치가 하나도 없다. 최소한 레포 설정 화면에서 Dependabot 보안 알림과 시크릿 스캐닝을 켜는 것이 사람 결정으로 남아 있다.
  - 근거: gh api repos/verydeeeeplearning/storemanager/vulnerability-alerts → 404 'Vulnerability alerts are disabled.'; dependabot/alerts → 403 'Dependabot alerts are disabled for this repository.'; code-scanning/alerts → 403 'Code scanning is not enabled'; secret-scanning/alerts → 404 'Secret scanning is disabled'. grep -rn -i 'pip-audit|npm audit|osv|semgrep|bandit|snyk' .github/ → dependabot.yml 주석 1행 외 0건

- [ ] **[ci-4] dependabot.yml 이 기본 브랜치에 없어서 아직 아무 일도 하지 않는다**
  - 코드 구현 · 머지에 포함 · 0.5시간
  - 남은 것: Dependabot 은 기본 브랜치의 설정 파일만 읽는데, 이 파일은 작업 브랜치에만 있고 origin/main 의 .github 아래에는 workflows 디렉터리뿐이다. 그리고 이 파일이 켜는 것은 github-actions 생태계 하나뿐이라, pip 와 npm 의존성 갱신은 여전히 사람이 손으로 해야 한다. 파일 자신도 머리말에 그 사실을 적어 두었다. 따라서 남은 작업은 이 브랜치를 main 에 머지하는 것과, pip·npm 생태계를 켤지 정하는 것이다.
  - 근거: git ls-tree --name-only origin/main .github/ → '.github/workflows' 만 출력. .github/dependabot.yml:15-19 ('pip·npm 생태계는 아직 켜지 않았다'), :21-23 ('main 에 머지되기 전까지 아무 일도 하지 않는다')

- [ ] **[ci-6] OKF 인입 워커 이미지는 취약점 스캔 대상에서 빠져 있다**
  - 사업 판단 · 판단 0.5일 · 구현 0.5일
  - 남은 것: backend-deploy 는 API 이미지와 별도로 인입 워커 이미지를 빌드해 푸시하는데, trivy 스텝은 API 이미지 태그만 본다. 그리고 센서 테스트가 trivy-action 등장 횟수를 1로 고정하고 있어서 워커 이미지에 스캔을 붙이면 그 테스트가 먼저 실패한다. 이 구조는 의도적으로 등재된 공백이며, 워커 이미지가 ML 스택을 담고 있어서 상시 차단 위험이 있다는 것이 사유다. 따라서 남은 작업은 예외 정책을 정하고 그 정책대로 단언을 바꾸는 사업 판단이다.
  - 근거: .github/workflows/backend-deploy.yml:366 (워커 이미지 빌드·푸시), :387-395 (image-ref 는 steps.image.outputs.tag 뿐). test/unit/deploy/test_backend_deploy_workflow.py:540-544 (source.count("trivy-action") == 1 단언과 그 사유)

- [ ] **[ci-7] 컨테이너 이미지 서명과 SBOM 생성이 전혀 없다**
  - 코드 구현 · 1~2일
  - 남은 것: 레포 전체에서 cosign, SBOM, syft, grype, Binary Authorization 을 찾을 수 없다. 배포는 digest 고정(image@sha256:...)까지는 하고 있으므로 이미지 불변성은 확보돼 있지만, 그 이미지가 이 파이프라인에서 나왔다는 것을 검증하는 장치는 없다. Cloud Run 에 Binary Authorization 정책을 붙이면 서명 없는 이미지의 실행을 막을 수 있다. 초기 단일 운영자 환경에서는 없어도 서비스를 열 수 있으므로 출시 차단 항목은 아니다.
  - 근거: grep -rn -i 'cosign|sbom|binary authorization|binauthz|이미지 서명' --include=*.md --include=*.tf --include=*.sh --include=*.yml (archive/reference·node_modules·.venv 제외) → 0건. .github/workflows/web-deploy.yml:135-146 (digest 해석은 있으나 서명 없음)

- [ ] **[ci-8] 의존성 라이선스 점검이 없다**
  - 법무 · 0.5~1일
  - 남은 것: package.json, web/package.json, pyproject.toml 어디에도 라이선스 점검 도구가 선언돼 있지 않고, CI 에도 해당 잡이 없다. 이 제품은 상용 서비스이므로 GPL 계열이 런타임 의존성으로 섞이면 배포 형태에 제약이 생긴다. 최소한 pip-licenses 와 pnpm licenses 를 한 번 돌려 현재 목록을 확보하고 금지 라이선스 목록을 정하는 작업이 남아 있다. 출시 자체를 막지는 않지만 법무 위험은 시간이 갈수록 커진다.
  - 근거: grep -rn -i 'license-check|licensee|pip-licenses|fossa|reuse' package.json web/package.json pyproject.toml → 0건. package.json:11-15 의 verify 계열 스크립트에도 라이선스 검사 없음

- [ ] **[ci-9] Live Adapter Checks 의 데이터플레인 잡이 매일 실패한다**
  - 시크릿 값 · GCP 롤아웃 이후 0.5일
  - 남은 것: 이 잡은 SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, KP_DATABASE_URL, KP_APP_DATABASE_URL, LAW_OC 다섯 개를 요구하는데 레포 시크릿에는 그중 하나도 없다. 따라서 첫 게이트에서 죽고 뒤의 라이브 어댑터 검증은 실행된 적이 없다. 그 결과 Supabase 스토리지 왕복과 법령 적재 경로가 CI 에서 한 번도 확인되지 않았다. 시크릿을 채우는 것은 호스팅 인프라가 서고 난 뒤에 가능하므로, GCP 롤아웃과 묶여 있다.
  - 근거: gh run view 33994765914 (2026-09-05 schedule) → live-data-plane 잡의 'Require live data-plane secrets' 가 X, 주석 'LAW_OC is required for the live data-plane checks'. gh secret list → DEEPSEEK_API_KEY·DISCORD_TODO_WEBHOOK_URL·DISCORD_WEBHOOK_URL·OPENAI_API_KEY 네 개뿐. .github/workflows/live-adapter-checks.yml:93-119

### 법·개인정보 · 12건 (차단 9)

- [ ] **[legal-1] 개인정보처리방침·이용약관 본문이 레포에 없고 웹에도 노출되지 않는다**
  - 🔴 차단 · 법무 · 외부 법무 대기 · 개발 0일
  - 남은 것: 동의 화면은 항목 이름과 한 줄 설명만 보여 주고, 약관 전문과 개인정보처리방침 본문은 레포 어디에도 없다. 개인정보보호법 제30조는 처리방침 수립·공개를, 제31조는 개인정보 보호책임자 지정·공개를 요구하는데 레포 전체에서 '개인정보보호책임자' 문자열이 0건이다. 위탁(수탁자) 목록도 'approved model provider' 같은 일반명사로만 적혀 있어 공개용 문안이 되지 못한다. 따라서 확정 문안(약관 전문·처리방침·보호책임자·수탁자 목록)이 외부에서 도착해야 한다.
  - 근거: web/lib/consent-terms.ts:27 (CONSENT_VERSION = 'draft-2026-08-17'); web/lib/consent-terms.ts:40-67 (동의 항목이 한 줄 detail 문자열뿐); `git grep -n "개인정보보호책임자" -- ':!archive/reference'` → 0건; `git grep -cn "처리방침" -- ':!archive/reference'` → docs 5개 파일뿐, web/·src/ 0건; docs/specs/data-classification.md:104-112 (processor 열이 'Store OS backend, approved model provider')

- [ ] **[legal-2] 약관·처리방침을 여는 웹 라우트와 진입 링크가 없고 동의 버전이 draft 상태다**
  - 🔴 차단 · 코드 구현 · 0.5~1일 (legal-1 선행)
  - 남은 것: web/app 아래에 terms·privacy 라우트가 없고, 동의 화면에도 전문 보기 링크가 없다. 따라서 사용자가 무엇에 동의하는지 전문을 확인할 방법이 없다. legal-1 의 문안이 도착하면 라우트 두 개를 만들고, 동의 화면과 하단 영역에서 연결하며, CONSENT_VERSION 의 'draft-' 접두사를 떼어 확정 버전으로 승격해야 한다. 버전을 올리면 기존 사용자에게 자동으로 다시 노출되는 배선은 이미 있다.
  - 근거: `find web/app -maxdepth 2 -type d` 출력에 terms·privacy 없음(consent-terms 만 존재); `git grep -n "약관 전문|전문 보기|/terms|/privacy" -- web/` → 0건; web/lib/consent-terms.ts 의 CONSENT_VERSION (isDraftTerms·missingRequiredConsents 는 PLAN_70 Phase 2 W4 에서 제거. 버전 불일치 시 재노출의 현행 판정은 consent-contract.ts 의 승인 문안·version·digest 대조다)

- [ ] **[legal-3] 국외이전 고지·동의가 동의문에도 코드에도 없다**
  - 🔴 차단 · 법무 · 외부 법무 대기 · 개발 0.5일(문구 반영)
  - 남은 것: 운영 텍스트 모델은 DeepSeek(중국), OKF 임베딩·비전은 OpenAI(미국), 상태 평면 Supabase 는 도쿄다. 그런데 동의 항목 문구에는 이전받는 국가·수탁자·이전 항목·이전 시점과 방법·보유기간이 하나도 없다. 또한 게이트웨이 판정 어디에도 국외 여부라는 차원이 없어 국외 공급자와 국내 공급자가 코드에서 구분되지 않는다. PLAN_25 W0.6-a 의 a-1(동의문 반영)·a-2(처리방침 기재)가 그대로 열려 있고, 같은 절이 이 항목이 닫히기 전에는 실 매장·실 직원 데이터를 넣지 않는다고 못박고 있다.
  - 근거: .github/workflows/backend-deploy.yml:664 (prod runtime env 에 DEEPSEEK_MODEL=deepseek-v4-flash · KP_EMBEDDING_PROVIDER=openai); src/infrastructure/model/deepseek_provider.py:217-221 (ChatDeepSeek 에 base_url 미지정 → 기본 DeepSeek API); .env.example:57 (Supabase Tokyo/ap-northeast-1); docs/plans/PLAN_25_phase1_wbs.md:387-397 (a-1~a-4 미완 + 실데이터 금지 조항); web/lib/consent-terms.ts:48-52 (국외이전 문구 없음); `git grep -n "국외|cross-border" -- 'src/**'` → 주석 포함 0건
  - 검증자 정정: 핵심 잔여(동의문에 이전국·수탁자·이전 항목·시점과 방법·보유기간이 없다)는 사실이고 차단도 유지된다. 다만 evidence 두 줄이 틀렸다. 첫째, src 에서 '국외' 검색은 0건이 아니라 14건 이상이다. 둘째, '게이트웨이 판정에 국외 여부 차원이 없다'도 정확하지 않다 — PrivacyDecision.allowed_provider_transfer 가 provider 원문 전송 차원이고 gateway 가 그것으로 BLOCK·REDACT 를 가른다. 실제로 없는 것은 '공급자별 소재 국가' 구분이다 — allowed_provider_transfer 는 국내 공급자와 국외 공급자를 같은 값으로 다룬다.

- [ ] **[legal-4] 개인정보 파기를 실제로 수행하는 코드 경로가 없다**
  - 🔴 차단 · 코드 구현 · 3~5일
  - 남은 것: 삭제를 수행하는 스윕은 세 가지뿐이고 전부 개인정보 테이블이 아니다. 예를 들어 LangGraph 체크포인트 30일 정리, soft-memory 만료 정리, OKF 문서 purge 가 전부다. 반면 직원·고객·출퇴근·동의 기록에는 보유기간 만료 삭제가 없다. 더 심각한 자리는 트레이스 테이블이다. agent_trajectory_events 는 retention_class 컬럼을 채우지만 append-only 트리거가 DELETE 자체를 42501 로 거부하므로, 선언한 telemetry_short 30일·trace_standard 90일 보존을 구조적으로 집행할 수 없다. MON-03 dossier 의 retention_until 은 만료 시 읽기를 막을 뿐 행을 지우지 않는다.
  - 근거: src/infrastructure/runtime/tick_maintenance.py:44-90 (스윕 3종이 전부); src/infrastructure/runtime/checkpoint_retention.py:28-33 (체크포인트 전용); src/infrastructure/persistence/migrations/0030_runtime_trajectory_eval_canary.sql:5-10 및 101-103 (reject_append_only_mutation + BEFORE UPDATE OR DELETE ON agent_trajectory_events); src/infrastructure/api/grants.py:964 및 1407 (retention_until 은 읽기 차단 판정); `git grep -n "DELETE FROM" -- 'src/**'` → 6건 전부 운영 테이블(agent_store·notification_preferences·store_map_candidates·okf_source_audit·okf_ingest_jobs·tenant_run_quota_charges)
  - 검증자 정정: 잔여는 사실이나 '트레이스 테이블이 더 심각한 자리'라는 서열은 과장이다. 0030 마이그레이션 머리말이 'All event/eval payloads are opaque refs. Raw prompts, model text, PII, credentials ... have no column in this schema' 를 못박고 0079 가 ref 컬럼 6개에 불투명성 CHECK 을 건다. 따라서 append-only 트리거의 문제는 개인정보 파기 실패가 아니라 '선언한 telemetry_short 30일·trace_standard 90일 보존을 집행할 수단이 없다'는 정합성 결함이다. 진짜 차단은 직원·고객·출퇴근·동의 기록의 보유기간 만료 삭제 경로가 0건이라는 쪽이다.

- [ ] **[legal-5] 항목별 보유기간 정책값이 미확정이다 (미결 P10)**
  - 🔴 차단 · 법무 · 외부 법무 대기 · 개발 0일
  - 남은 것: 처리방침에 적어야 할 항목별 보유기간이 아직 정해지지 않았다. 정책 결정 대기목록은 P10 을 '파기 없이 보존(확정 전)' 으로 두고, 권고값(감사로그 5년, 전화번호는 해시만 저장, 결제 증적은 PG 보관 기준)에 '법무 검토 필수' 를 달아 M2 차단으로 등재해 두었다. 이 값이 정해져야 legal-4 의 파기 스윕이 무엇을 언제 지울지 정할 수 있고, legal-1 의 처리방침 본문도 완성된다.
  - 근거: docs/application/70_미결사항/71_정책_결정_대기목록.md:49 (P10 행: '파기 없이 보존(확정 전)' · 'M2 차단 · rev3 10번의 경우 법적검토 필요'); docs/application/60_로드맵/61_단계별_구현_로드맵.md:33 (P10 을 법적검토 선행 전제로 확정)

- [ ] **[legal-6] 정보주체 권리 처리 수단과 회원 탈퇴 경로가 없다**
  - 🔴 차단 · 코드 구현 · 2~3일
  - 남은 것: 열람·정정·삭제·처리정지 요구를 받는 화면도 API 도 없고, 회원 탈퇴(계정 해지) 경로도 없다. 동의 화면은 철회만 지원하는데, 철회는 consent_records.status 를 revoked 로 바꿀 뿐 이미 수집한 데이터에는 아무 영향을 주지 않는다. 최소한으로는 처리방침에 접수 창구를 적고 사람이 수동으로 처리할 수 있으나, 그러려면 legal-4 의 삭제 코드가 먼저 있어야 한다.
  - 근거: `git grep -n "탈퇴|처리정지|정보주체" -- 'web/**' 'src/**'` → 0건; src/infrastructure/api/control_plane.py:312-330 (revoke_consent 는 상태 컬럼만 UPDATE); `find web/app -maxdepth 2 -type d` 의 settings 하위에 account·billing·consents·members·notifications·policy·stores 만 존재
  - 검증자 정정: 보강 한 가지: 제품이 이 공백을 숨기지는 않는다. web/app/settings/account/page.tsx:17 이 'DELETE /v1/me 가 없다' 고 적고 56-59행이 화면에서 '회원 탈퇴는 아직 앱에서 처리할 수 없습니다' 라고 명시한다. 즉 잔여는 '없는데 있는 척한다'가 아니라 '없다고 말하고 있다'이며, 그래도 법정 의무는 충족되지 않는다.

- [ ] **[legal-7] 직원의 목적별 동의(근무시간·위치·사진)를 수집하는 운영 경로가 없다**
  - 🔴 차단 · 코드 구현 · 2~3일
  - 남은 것: 화면 라벨과 시드에는 attendance_tracking·location_verification·photo_evidence·work_notifications 네 목적이 있으나, 실제 초대 수락 경로는 체크박스 하나만 받고 클라이언트가 만든 상수 문자열 'consent:staff-join-v1' 을 staff.self_consent_ref 컬럼에 적는다. consent_records 행을 만들지 않으므로 그 동의는 동의 관리 화면에 나타나지 않고 직원이 철회할 수도 없다. 반면 그 네 목적을 사용하는 기능(출퇴근 기록·위치 확인·사진 증빙)은 이미 구현돼 있으므로, 목적별 동의 없이 목적별 처리가 일어난다.
  - 근거: web/components/InviteAccept.tsx:24 (CONSENT_VERSION='staff-join-v1') 및 64 (selfConsentRef: `consent:${CONSENT_VERSION}`); src/infrastructure/api/invitations.py:554-573 (_insert_staff 가 staff 행에만 기록); `git grep -n "INSERT INTO consent_records" -- 'src/**' 'scripts/**'` → 운영 코드는 src/infrastructure/api/control_plane.py:293 하나뿐; 네 목적은 scripts/seed/seed_local_dev.py:105-107 · web/app/api/consents/route.ts:22-25 같은 시드·데모에만 존재
  - 검증자 정정: 동의 수집 경로에 관한 주장은 전부 사실이다(클라이언트 상수, consent_records 미생성, 철회 불가). 그러나 마지막 근거 '네 목적을 쓰는 기능이 이미 구현돼 있다'가 과장이다. location_verification 을 쓰는 기능은 실재하지 않는다 — web 전체에 geolocation·latitude·longitude 가 0건이고 attendance 경로에도 위치 필드가 없다. 구현된 것은 attendance_tracking 과 photo_evidence 둘이다. 또한 초대 화면 체크박스는 '하나'지만 수집 항목(이름·생년월일·입사일·근무 기록)과 목적(근무표 작성·근태 관리·급여 기초자료)을 문구로 열거한다 — 목적별 분리 동의가 아닐 뿐 항목 고지가 전무한 것은 아니다.

- [ ] **[legal-8] 직원 동의문서 확정 문구가 아직 도착하지 않았다**
  - 🔴 차단 · 법무 · 외부 대기 · 개발 0.5일(반영)
  - 남은 것: 직원 동의 문구와 범위는 사용자가 전달하기로 정해진 외부 입력이다(2026-06-26 결정). 현재 초대 화면에는 동의 본문이 없고 체크박스 라벨만 있으며, 점주 동의 문구도 draft 상태다. 문구가 도착하면 legal-7 의 목적별 항목과 함께 버전을 올려야 한다. 실행 상태 문서는 이 항목을 '사용자 전달 → 반영' 으로 적고 개발측 잔여를 목적 제한·retention·redaction 메커니즘으로 한정했으나, 그 메커니즘 중 retention 이 legal-4 로 비어 있다.
  - 근거: docs/agents/execution-status.md:37 (PLAN_25 W0.4 개인정보보호법 입력 = 직원 동의문서 사용자 전달 → 반영); docs/plans/PLAN_25_phase1_wbs.md:547 (동의 문구·범위는 개발측 결정사항 아님); web/lib/consent-terms.ts:5-14 (문구는 개발 결정사항이 아니며 draft 접두사로 표시)

- [ ] **[legal-9] LAB-01 독립 노무 전문가 Ed25519 서명 2건이 비어 있다**
  - 🔴 차단 · 사람 서명 · 외부 대기(노무 전문가) · 개발 0일
  - 남은 것: docs/release/lab01/ 에는 검수 패키지와 .example 파일만 있고 서명된 승인 파일이 없다. 2026 요율·공휴일 시드는 DRAFT 로 대기하며 로더가 fail-closed 한다. 그 결과 readiness manifest 의 lab01_calc_accuracy·lab01_eligibility_exposure 두 행이 release_claim_allowed=false 로 남아 유일한 배포 시도를 정확히 이 사유로 실패시켰다. 개발측 잔여는 없고, 검토자의 Ed25519 공개키를 lab01-trusted-reviewer-keys secret 버전에 등록하는 일과 서명 파일 배치만 남는다.
  - 근거: `ls docs/release/lab01/` → 2026-approval.json.example · 2026-review-package.json · README.md 만 존재(서명본 없음); docs/plans/PLAN_36_cap_LAB-01.md:100 (잔여 = 독립 노무 전문가 exact-target 서명 + keyring 등록); src/infrastructure/persistence/seeds/labor_rate_set_2026.sql:30 (DRAFT 퇴직급여 계속근로일 임계 — 노무사 승인 전 운영 적재 금지); docs/audits/diagnosis_20260827_원본/05_prod_readiness.md:211

- [ ] **[legal-10] 테넌트별 트레이스 국외이전 옵트아웃에 공급자가 0건이다**
  - 코드 구현 · 0.5일
  - 남은 것: tenant_trace_enabled() 는 trace_retention_policy 의 external_export 키를 읽어 옵트아웃을 판정한다. 그런데 운영 정책 공급자인 PostgresPolicyProvider 는 그 키를 한 번도 넣지 않고 runtime 키만 채운다. 따라서 기본값 'enabled' 가 모든 테넌트에 적용되고, 테넌트가 옵트아웃을 켤 수단이 존재하지 않는다. 이 키를 실제로 쓰는 코드는 테스트뿐이다. PLAN_51 privacy 감사 F-4 가 지적한 상태 그대로다. 다만 트레이스 싱크를 self-host Langfuse 로 국내에 두면 국외이전 자체가 성립하지 않으므로 차단 항목은 아니다.
  - 근거: src/domain/services/observability.py:196-208 (TRACE_EXTERNAL_EXPORT_KEY = 'external_export', 기본값 enabled); src/infrastructure/policy/postgres_policy_provider.py:315 (trace_retention_policy={TRACE_RETENTION_CLASS_KEY: 'trace_standard'} — external_export 미설정); `git grep -n "TRACE_EXTERNAL_EXPORT_KEY|external_export" -- 'src/**' 'test/**'` → 쓰는 쪽은 test/security/test_trace_tenant_optout.py:98 뿐
  - 검증자 정정: 보강: 코드 주석(observability.py:203-206)이 이미 '위험한 것은 기본값이 아니라 공급자가 없는 것이었다(F-4) — 그건 _record_snapshot 배선으로 닫는다' 고 적지만, _record_snapshot 은 읽는 쪽이라 그 배선으로는 닫히지 않는다. 주석이 해소를 선언하는데 실제 writer 는 여전히 0건이다.

- [ ] **[legal-11] OKF 임베딩의 국외이전 회피 경로(in-VPC 전환)가 구현돼 있지 않다**
  - 코드 구현 · 5일 이상(대안: legal-3 동의로 대체)
  - 남은 것: 매장이 올린 문서는 테넌트 범위 지식 업로드를 거쳐 OpenAI 임베딩으로 나간다. 계획서는 '실 매장 PII 인입 전 in-VPC 전환 또는 W0.4 국외이전 동의' 를 조건으로 달았으나, invpc 는 소스와 테스트 전체에서 0건이고 조립 코드는 provider 가 openai 가 아니면 예외를 던진다. 즉 전환 경로가 실재하지 않으므로 남은 선택지는 국외이전 동의(legal-3)뿐이다. legal-3 가 닫히면 이 항목은 선택 사항이 된다.
  - 근거: `git grep -n "invpc" -- 'src/**' 'test/**'` → 0건(.env.example:143,169 의 주석에만 존재); src/infrastructure/composition/parts.py:728 및 735 ('KP_EMBEDDING_PROVIDER must be openai for the active gateway'); src/infrastructure/api/knowledge.py:217 및 263-274 (테넌트 범위 업로드 → okf_ingest_jobs); .github/workflows/backend-deploy.yml:664 (prod 가 KP_EMBEDDING_PROVIDER=openai)

- [ ] **[legal-12] 세무(MON-01) 세무사법 검토는 지금 비차단이다**
  - 법무 · 외부 대기 2~3주 · Phase 2 시점
  - 남은 것: 세무사법 검토(W0.5 후반부)는 Phase 2 의 MON-01 착수 게이트이며 현재 출시를 막지 않는다. 대조 결과도 같다. 예를 들어 capability 카탈로그에 mon01 항목 자체가 없고, 배포 워크플로의 RUNTIME_REQUIRED_CAPABILITIES 도 mon03·exe01·peo01·peo02·lab01 다섯 개뿐이다. 따라서 남은 작업은 Phase 2 착수 시점에 세무사법 경계(AI 보조 대 대리 행위)를 법무로 확정하고 세무 인력을 섭외하는 일이다.
  - 근거: docs/agents/execution-status.md:38 (세무(MON-01)는 Phase 2 착수 전 법무 확인 필요, 현재 비차단); src/domain/services/capability_catalog.py 의 capability 키 목록에 mon01 없음(mon03·exe01·peo01·peo02·lab01·mon02·exe02·int01·int02·gro01·gro03); .github/workflows/backend-deploy.yml:664 (RUNTIME_REQUIRED_CAPABILITIES=mon03,exe01,peo01,peo02,lab01); docs/plans/PLAN_20_cap_MON-01.md:40 (세무사법 준수 항목 미체크)
  - 검증자 정정: capability 카탈로그 키 목록에 inc01 이 빠졌다 — 실제는 mon03·exe01·peo01·peo02·lab01·mon02·exe02·int01·int02·inc01·gro01·gro03 열두 개다. mon01 이 없다는 결론 자체는 그대로 성립한다.

### 외부 연동 · 14건 (차단 2)

- [ ] **[ext-kakao-2] 승인된 외부 발신을 실제로 배달하는 수신 서비스가 레포에 없다**
  - 🔴 차단 · 코드 구현 · 5~8일(수신 서비스 신설·서명 검증·재시도·감사)
  - 남은 것: 프로덕션 조립은 TICK_OUTBOX_DISPATCHER=http 와 OUTBOX_DISPATCH_ENDPOINT 를 필수로 요구하고, 디스패처는 서명한 요청을 '검토된 내부 배달 서비스'로 전달한다고 스스로 적는다. 그런데 그 서명을 받는 라우트가 이 레포 어디에도 없다. 즉 카카오를 되열든 다른 채널을 붙이든, 승인 뒤 실제 발신을 수행할 종단 서비스를 별도로 만들어 운영해야 한다. 지금은 그 부재가 조립 실패로 드러나지 않고 배포 변수만 채우면 통과한다.
  - 근거: src/infrastructure/outbox/http_dispatcher.py:1-6(내부 배달 서비스로 전달), :96-97 헤더 `X-StoreOS-Tenant-ID`·`X-StoreOS-Signature`. `git grep -n 'X-StoreOS-Signature' -- ':!archive/reference'` → http_dispatcher.py 와 test/unit/outbox/test_http_dispatcher.py 뿐, 수신 라우트 0건. 조립 강제: src/infrastructure/composition/parts.py:1363-1370(`APP_ENV=prod requires TICK_OUTBOX_DISPATCHER=http`).
  - 검증자 정정: 맞고, 오히려 범위가 더 넓다. 이 수신 서비스의 소비자는 카카오 같은 알림 채널만이 아니다 — work_engine.py:396 이 승인된 도구 실행(ENQUEUE_OUTBOX_AFTER_APPROVAL)을 같은 outbox 로 보내고, 프로덕션 runtime env 는 RUNTIME_REQUIRED_CAPABILITIES 에 exe01 을 넣는다. 또한 '배포 변수만 채우면 통과한다'는 절반만 맞다: 배포 워크플로가 OUTBOX_DISPATCH_ENDPOINT 를 필수 vars 로 요구하고 형식까지 검사하므로, 존재하지 않는 서비스의 URL 을 적어야만 배포가 통과한다.

- [ ] **[ext-pub-1] 법령 인입과 소스 감시 배치가 배포 이미지에 실리지 않아 Cloud Run Job 을 만들 수 없다**
  - 🔴 차단 · 코드 구현 · 1~2일(법령 적재를 출시 범위에 넣으면 시크릿 등재 포함 2일)
  - 남은 것: scripts/workers/ 의 8개 중 run_law_ingest.py 와 run_source_watch.py 는 어느 Dockerfile 에도 복사되지 않는다. 따라서 법령 코퍼스(OKF law_common) 적재와 공공데이터 소스 신선도 감시를 프로덕션에서 돌릴 방법이 없다. 소스 감시가 없으면 '공고가 없다'와 '수집이 멈췄다'를 가르는 근거가 프로덕션에서 생성되지 않는다. Dockerfile COPY 추가, Cloud Run Job 정의, Scheduler 등록, 필요한 시크릿(LAW_OC·KP_DATABASE_URL·OKF_INGEST_TENANT_ID) 등재가 남아 있다.
  - 근거: 실행: `uv run python -c "from test.support.deployed_code import shipped_relative_paths; ..."` → `law in image: False`, `watch in image: False`(이미지에 실리는 scripts 는 12개). deploy/api/Dockerfile:20-23 에 네 워커만 COPY. scripts/README.md:36-40 이 같은 사실을 기록한다.
  - 검증자 정정: 사실은 맞고 결과 서술이 약하다. '가르는 근거가 생성되지 않는다'가 아니라 '항상 틀린 쪽으로 생성된다'가 맞다. watch_source_health 에 쓰는 코드는 watch_repo.py:38 하나뿐이고 그것을 부르는 진입점이 run_source_watch.py(미배포)뿐이므로 프로덕션에서 그 표는 영구히 비어 있다. 그런데 slo_violated(last_success=None) 은 True 를 돌려주므로(source_health.py:13-19) 런타임에 배선된 run_source_health_check 는 bizinfo 를 매 실행 '수집 멈춤'으로 판정한다. 즉 지원사업 표면이 상시 거짓 경보를 달고 출시된다. 이 때문에 blocks_launch 를 true 로 올린다(법령 적재 자체는 범위 결정 사항이므로 별개다).
  - 처리(2026-10-08 PLAN_70 Phase 3 D-21a): `run_source_watch.py` 를 `deploy/api/Dockerfile` 이 이미지에 싣고, `test/unit/deploy/test_recurring_worker_packaging.py` 가 이를 고정한다(커밋 `5aeb2f7e`). 그러나 소스 감시를 실행할 Cloud Run Job 과 Scheduler 가 아직 없으므로 운영의 '수집 멈춤' 판정은 계속된다. 또한 `run_law_ingest.py` 를 출시 범위에 넣을지는 사용자가 정해야 하고, 그 뒤에 COPY, `.env.example` 의 `LAW_INGEST_*` 문서화, `LAW_OC` 시크릿 등록을 한다. 따라서 체크박스는 그대로 둔다.

- [ ] **[ext-fc-1] 드라이버의 stale 캐시 저하 처리가 프로덕션에서 한 번도 발화하지 못한다**
  - 코드 구현 · 문서 정정 0.5일. 캐시 외부화는 3일
  - 남은 것: BaseDriver 는 재시도 소진 시 이전 응답 캐시로 저하 처리해 그래프를 중단시키지 않는다고 문서화돼 있다. 그런데 조립 함수가 호출마다 새 BaseDriver 를 만들고 캐시는 인스턴스 소유 dict 이며, 페이지마다 캐시 키가 달라 같은 실행 안에서도 재사용되지 않는다. Cloud Run Job 은 실행마다 새 프로세스이므로 캐시는 언제나 비어 있다. 결과적으로 모든 외부 실패는 DriverError 로 떨어져 fail-closed 인데, 이는 안전한 쪽이지만 문서가 약속한 회복탄력성은 존재하지 않는다. 문서를 실제 동작에 맞추거나 캐시를 외부화하는 판단이 필요하다.
  - 근거: src/infrastructure/drivers/base.py:1-8(저하 처리 서술)·:130-137(stale 분기). 캐시 소유: base.py:59 `cache: dict[str, Any] = field(default_factory=dict)`. 조립은 호출마다 새 인스턴스다(src/infrastructure/composition/parts.py:764·789·814·850·859·885). 캐시 키가 페이지마다 다르다(src/infrastructure/drivers/bizinfo.py:122 `cache_key=f"bizinfo:p{page}:r{rows}"`).

- [ ] **[ext-fin-1] 정산 대사(PLAN_41)가 착수 전이며 POS 커넥터 결정에 종속돼 있다**
  - 사업 판단 · 외부 대기 · 착수 후 8~12일
  - 남은 것: PLAN_41 은 implementation_status 가 Not Started 이고 gate_status 가 Blocking 이다. 종속으로 PLAN_10 POS 커넥터 결정을 적고, 차단 게이트로 정산 소스·공급자 계약과 golden statement 확보를 적는다. 최초 RED 로 지정된 test/unit/settlement/ 디렉터리 자체가 존재하지 않는다. 따라서 POS 또는 CODEF 중 하나가 확정되기 전에는 착수 자체가 불가능하다.
  - 근거: docs/plans/PLAN_41_settlement_reconciliation.md:5-12(`implementation_status | Not Started`, `gate_status | Blocking`, `depends_on | PLAN_10 POS connector decision`, `first_RED | test/unit/settlement/test_settlement_match.py`). `ls test/unit/settlement` → 디렉터리 없음.

- [ ] **[ext-flag-1] 커넥터 플래그 7종이 선언만 있고 어떤 코드도 게이트하지 않는다** (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
  - 코드 구현 · 0.5일(커넥터 구현과 동시에)
  - 남은 것: CONNECTOR_POS_READ 등 7개는 feature_flags.py 의 집합과 배포 렌더러, 웹 목록에만 등장하고 이를 조회해 라우트나 기능을 막는 코드가 없다. 지금은 해당 기능 자체가 없어서 무해하지만, 기능이 생기는 날 플래그가 켜져 있어도 아무 일이 없거나 꺼져 있어도 막지 못하는 상태가 된다. readiness 테스트도 '금지 라우트가 없다'만 확인하고 플래그의 효력은 확인하지 않는다. 따라서 커넥터를 구현할 때 플래그 소비 지점을 함께 만들어야 한다.
  - 근거: src/infrastructure/api/feature_flags.py:33-43(집합 선언). `git grep -n CONNECTOR_POS_READ -- ':!archive/reference'` → .env.example:40, feature_flags.py:35, web/lib/feature-flags.ts:42, web/lib/feature-flags.test.ts:41 뿐이고 소비 지점 0건. readiness 항목은 test/readiness/test_plan40_connector_boundaries.py::test_plan40_connector_writes_default_off_and_forbidden_routes_absent 다.

- [ ] **[ext-kakao-1] 카카오를 보류한 상태에서 외부 발신 채널이 0개이고, 알림은 웹 인앱 하나로만 나간다** (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
  - 사업 판단 · 결정 0.5일. 대체 채널을 만들면 3~5일
  - 남은 것: 카카오는 코드가 아니라 정책으로 닫혀 있다(KAKAO_PILOT_TOPICS 가 빈 집합). 대체 채널로 문자·이메일·푸시 드라이버가 레포에 없고, Discord 는 운영 결함 미러 전용이라 점주·직원용 채널이 아니다. 결과적으로 근무표 확정, 근무 알림, 업무 지시, 근태 승인 알림은 사용자가 웹을 직접 열어야만 확인할 수 있다. 따라서 출시 전에 '인앱만으로 운영한다'를 명시적으로 결정하거나, 대체 채널을 하나 확보해야 한다.
  - 근거: src/domain/services/notification_channel_policy.py:64 `KAKAO_PILOT_TOPICS: frozenset[str] = frozenset()`. src/infrastructure/drivers/notify.py:210 카카오 실 send 는 NotImplementedError. src/infrastructure/ops/discord_mirror.py:1-16(운영 결함 미러, 읽는 메서드 없음). 인앱 경로는 완결돼 있다: notify.py:26-93 기록 → src/infrastructure/api/manager.py:1652 브리핑 조회.
  - 검증자 정정: 코드 사실은 전부 맞지만 blocks_launch=true 는 과장이다. ① 인앱 경로가 발신부터 브리핑 조회까지 완결돼 있고(notify.py → notification_deliveries → manager.py:1652 LATERAL 조인), ② 직원 진입에 필요한 초대는 /v1/invitations 계열(list·revoke·preview·accept)이 이미 있어 점주가 링크를 자기 카카오톡으로 직접 전달하면 매장 운영이 성립한다. 즉 외부 채널 부재는 실매장 개시를 막는 차단이 아니라 알림 도달률을 낮추는 제품 품질 결정이다. 잔여는 '인앱만으로 운영한다'를 명시적으로 적는 것이다.

- [ ] **[ext-pos-1] POS 아웃바운드 매출 수집 경로는 egress 정책 빌더와 호출자가 모두 없어 항상 차단된다** (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
  - 코드 구현 · 2~3일(정책 빌더·배치 진입점·Cloud Run Job 배선). 단, 파트너 계약 선행.
  - 남은 것: 토스플레이스·CODEF 드라이버와 조립 함수(build_pos_sales_driver)는 구현돼 있으나, 두 호스트를 허용하는 egress 정책 빌더가 없다. 법제처(build_law_egress_policy)와 기업마당(build_bizinfo_egress_policy)에는 짝이 있지만 POS 에는 없으므로, fetch 를 부르면 정책 미지정으로 전 egress 가 차단된다. 또한 src/ 안에서 build_pos_sales_driver 를 부르는 코드가 0건이고 use case ingest_sales_from_source 의 호출자도 0건이다. 따라서 정책 빌더 추가, 배치 진입점 작성, 스케줄 등록이 함께 필요하다.
  - 근거: 실행: `uv run python -c "...build_pos_sales_driver('tossplace').fetch(...)"` → 출력 `DriverError: egress 거부: policy 미지정 → allowlist 빈 것으로 간주 (fail-closed) [openapi.tossplace.com]`. 정책 빌더는 src/infrastructure/composition/parts.py:1309(law)·1316(bizinfo) 둘뿐이다(`git grep -n egress_policy -- src/`). 호출자 0건: `git grep -n build_pos_sales_driver -- ':!archive/reference'` 히트가 parts.py:826 정의와 test/integration/test_pos_sales_driver.py:174 뿐이다.
  - 검증자 정정: 본질은 맞다. 다만 두 가지를 정정한다. ① 'ingest_sales_from_source 호출자 0건'은 '매출 인입 경로가 없다'는 뜻이 아니다 — 커밋 a7d7dc88(2026-09-05)이 같은 사실을 재분류했고, 매출 인입은 api/pos_webhooks.py 가 소유하며 그 라우터는 phase2_foundations.ingest_pos_webhook 을 부른다. 즉 아웃바운드 fetch 경로만 소비자가 없다. ② 잔여 범위는 '정책 빌더 + 배치 진입점 + 스케줄'이 맞고, _single_host_egress_policy(parts.py:1271)가 이미 있으므로 POS 빌더 추가는 두 줄짜리 작업이다.

- [ ] **[ext-pos-2] pos_connections 를 만드는 제품 경로가 0건이라 매장이 POS 를 연결할 방법이 없다**
  - 코드 구현 · 3~5일
  - 남은 것: 서명 웹훅 인입은 pos_connections 행을 먼저 요구하는데, 그 행을 만드는 API·화면·운영 도구가 레포에 없다. 읽는 쪽은 두 곳(점주 연동 목록, 웹훅 조회)이고 쓰는 쪽은 테스트뿐이다. 따라서 지금은 DBA 가 직접 INSERT 해야만 한 매장을 연결할 수 있다. 가맹점 동의(consent_version)와 credential_ref 를 받는 연결 등록 흐름을 API·화면·감사 로그까지 새로 만들어야 한다.
  - 근거: 읽는 쪽: src/infrastructure/api/manager.py:1465, src/infrastructure/api/pos_webhooks.py:103·162. 쓰는 쪽: `git grep -n "INSERT INTO pos_connections"` → test/integration/test_pos_webhook_api_pg.py:56 · test/integration/test_manager_case_api_pg.py:80 만 나온다. 라우터에도 생성 엔드포인트가 없다(src/infrastructure/api/pos_webhooks.py:384-484 는 GET 2개 + 웹훅 POST 1개뿐).

- [ ] **[ext-pos-3] POS_SECRET_REFS_JSON 이 프로덕션 시크릿 목록에 없어 배포된 웹훅은 항상 503 이다**
  - 시크릿 값 · 1~2일(등재 0.5일 + 매장별 해석 전환 1일)
  - 남은 것: 웹훅 서비스는 POS_SECRET_REFS_JSON 이 비면 secret_resolver 를 None 으로 두고, receive 는 그 자리에서 PosConfigurationError 를 던져 503 을 준다. 그런데 배포 워크플로의 필수 시크릿 목록에 그 이름이 없고, 그 목록은 개수까지 정확히 대조하므로 임의로 추가할 수도 없다. 또한 이 값은 프로세스 env 의 JSON 한 덩어리라, 매장을 하나 추가할 때마다 재배포해야 한다. 따라서 시크릿 등재와 함께 매장별 시크릿 조회 방식(Secret Manager 참조 해석 등)으로 바꾸는 작업이 필요하다.
  - 근거: src/infrastructure/composition/parts.py:436-450(POS_SECRET_REFS_JSON 파싱, 없으면 resolver=None), src/infrastructure/api/pos_webhooks.py:171(`POS secret resolver is not configured`)·406(503 pos_configuration_unavailable). 배포 필수 목록: .github/workflows/backend-deploy.yml:305-313 에 POS_SECRET_REFS_JSON 이 없고 :314 가 `${#secret_refs[@]}` 와 개수를 비교해 초과 바인딩을 거부한다.
  - 검증자 정정: 사실관계는 맞으나 한 문장이 과장이다. '개수까지 정확히 대조하므로 임의로 추가할 수도 없다'는 배포 담당자 기준의 제약일 뿐이고, required 배열은 레포 안 파일(.github/workflows/backend-deploy.yml:304-313)이므로 같은 커밋에서 한 줄 추가하면 통과한다. 그 개수 비교(:314)는 '검토되지 않은 추가 바인딩'을 막는 장치이지 등재를 막는 장치가 아니다. 남는 실질 잔여는 등재 자체가 아니라 매장별 시크릿 해석(프로세스 env JSON 한 덩어리 → 재배포 없이 매장 추가) 전환이다.

- [ ] **[ext-pos-4] 토스플레이스·CODEF 자격증명과 파트너 계약이 없어 실 API 응답 계약이 확정되지 않았다** (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
  - 사업 판단 · 외부 대기 · 개발 0일(계약 후 별도 산정)
  - 남은 것: 드라이버의 엔드포인트 상수는 파일 주석이 스스로 '초안'이라고 적어 둔 값이고, 실 응답 계약은 파트너십과 API 발급 뒤에 확정하는 사람 게이트다. 로컬 .env 의 TOSSPLACE_ACCESS_TOKEN·CODEF_ACCESS_TOKEN 은 값이 비어 있고 주석만 남아 있다. CODEF 는 구독형 유료 서비스여서 계약 판단이 선행한다. 따라서 개발 이전에 사업 협의와 앱 등록, 가맹점 권한 동의 절차가 필요하다.
  - 근거: src/infrastructure/drivers/pos_sales.py:22-31(`⚠️DRAFT 엔드포인트 — 파트너십/API 발급 후 라이브 확정(human gate)`). .env 실측: `grep -E '^TOSSPLACE_ACCESS_TOKEN=' .env | cut -d= -f2-` 의 값이 공백과 주석뿐이다(CODEF_ACCESS_TOKEN 동일). docs/plans/PLAN_10_pos_integration.md:4 `Status: Partial · production webhook/downstream wiring and partner activation pending`.

- [ ] **[ext-pub-2] 국세청 사업자등록 조회는 호출자·egress 정책·라이브 테스트가 모두 0건이다** (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
  - 사업 판단 · 보류면 0일. 되살리면 2~3일
  - 남은 것: NtsBusinessDriver 와 매퍼는 구현돼 있고 조립 함수도 있으나, 그 함수를 부르는 코드가 없고 api.odcloud.kr 을 허용하는 egress 정책 빌더도 없다. 라이브 스모크 테스트도 없어서 실 응답 계약을 한 번도 대조하지 못했다. 온보딩 사업자 인증은 결정 D10 으로 제거됐으므로 지금은 소비자가 없는 상태다. 따라서 이 드라이버를 쓸 기능을 정하지 않는 한 남은 작업은 '보류 유지'이고, 쓰기로 하면 정책 빌더·호출 경로·라이브 검증이 함께 필요하다.
  - 근거: src/infrastructure/composition/parts.py:866 정의, `git grep -n build_nts_business_driver` 결과에 src/ 호출자 0건. docs/plans/PLAN_48_verification_removal.md:350 `※ 다만 build_nts_business_driver()는 호출자 0건이다`. docs/plans/PLAN_46_donor_activation.md:823 `NTS_SERVICE_KEY | 테스트가 아예 없다`. egress 빌더는 law·bizinfo 둘뿐(parts.py:1309·1316).

- [ ] **[ext-pub-3] 기상청·소진공 상권·data.go.kr 라우트는 매퍼만 있고 실호출 경로가 없다** (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
  - 코드 구현 · 소스당 2~3일. 범위 결정 선행
  - 남은 것: weather.py 와 region.py 는 응답 정규화 매퍼뿐이고, HTTP 드라이버 클래스·조립 함수·호출자가 모두 없다. BizinfoDataGoKrDriver 는 드라이버와 조립 함수까지 있으나 src/ 호출자가 0건이다. 즉 공공데이터 중 실제로 도는 것은 기업마당 직접 라우트 하나다. 이 세 소스를 출시 범위에 넣을지 먼저 정하고, 넣는다면 드라이버·정책·배치를 새로 만들어야 한다.
  - 근거: src/infrastructure/drivers/weather.py:1-4 · src/infrastructure/drivers/region.py:1-3 은 매퍼 docstring 이고 클래스가 없다(파일 51줄·33줄). `git grep -n 'drivers.weather|drivers.region' -- src/` 히트 0건. build_datagokr_grant_driver 는 parts.py:775 정의와 test/integration/test_datagokr_grant_driver.py:108 만 부른다.

- [ ] **[ext-review-1] 외부 리뷰 플랫폼 인입도 연결 행을 만드는 제품 경로가 없다**
  - 코드 구현 · 3~5일 + 외부 OAuth 심사 대기
  - 남은 것: review_webhooks 는 POS 인입과 같은 모양으로 서명 검증과 fail-closed 를 갖췄지만, review_connections 행을 만드는 코드가 테스트 밖에 없다. 공급자 OAuth 와 파트너 등록도 미완이라고 계획서가 적는다. 따라서 리뷰 수집·답글 기능은 실제 매장에서 켤 수 없다.
  - 근거: `git grep -n 'INSERT INTO review_'` → src/infrastructure/api/growth.py:758(review_replies) · src/infrastructure/api/review_webhooks.py:257(review_webhook_events) 뿐이고 review_connections 는 test/integration/test_review_webhook_pg.py:61·263 에만 있다. docs/plans/PLAN_00_index.md:165 `공급자 OAuth·실 publish/send | PLAN_09~10, PLAN_12~18 | ... production credential과 실제 publish/send는 로컬 draft/webhook 검증으로 대체할 수 없음`.

- [ ] **[ext-tax-1] 세금계산서 연동은 코드가 0건이고 CODEF 유료 구독 계약이 선행한다**
  - 사업 판단 · 외부 대기 · 개발 0일(계약 후 10일 이상 추정)
  - 남은 것: src/ 와 web/ 을 통틀어 세금계산서·tax_invoice·홈택스·팝빌 같은 어휘가 한 건도 없다. 데이터소스 리서치 문서는 CODEF 를 세금계산서·카드·은행 API 의 후보로 적고 우선순위 2, 구독형 유료로 분류했다. 제품기획서도 홈택스·세금계산서를 K-skill 에 없는 자체 구현 대상으로 적는다. 따라서 남은 것은 구현 이전에 공급업체 선정과 구독 계약이라는 사업 판단이다.
  - 근거: `git grep -n '세금계산서|tax_invoice|taxinvoice|hometax|popbill|barobill' -- src/ web/` → 0건. docs/specs/내가게매니저_데이터소스_리서치_v1.0.md:353 `CODEF | 🟢 yes | 2 | ... 세금계산서·카드·은행 API, 구독형(데모 3개월·일 100건)`. docs/specs/내가게매니저_제품기획서_v1.0.md:456 이 홈택스·세금계산서를 K-skill 부재 항목으로 적는다.

### 누락 점검 · 17건 (차단 8)

- [ ] **[biz-1] 통신판매업 신고와 전자상거래법 표기 의무를 다룬 흔적이 레포에 전혀 없다**
  - 🔴 차단 · 법무 · 신고 처리 2~3주(관할 구청)
  - 남은 것: 유료 구독을 온라인으로 판매하려면 사업자등록에 더해 통신판매업 신고가 선행하고, 결제 화면과 웹사이트에 상호·대표자·사업장 주소·사업자등록번호·통신판매업신고번호·연락처를 표기해야 한다. 또한 토스페이먼츠 상점 계약 심사가 이 서류들을 요구한다. 레포 전체에서 관련 어휘가 한 건도 나오지 않으므로 이 행정 절차가 아직 시작되지 않았다고 판단한다.
  - 근거: `grep -rniE "통신판매업|전자상거래" . --exclude-dir=node_modules --exclude-dir=archive` 결과 0건.

- [ ] **[biz-2] 개인정보 처리위탁(위수탁) 계약서 실물이 없는데 파일럿 착수의 선행 조건이다**
  - 🔴 차단 · 법무 · 4주(외부 검토 포함)
  - ⚫ 근거로 인용한 청솔로9 영업 자료가 사라졌다. 근거 문서는 2026-09-15 에 삭제했으며, 원문은 커밋 `4a171237` 에 있다. 반면 위수탁 계약서가 없다는 사실은 고객사와 무관하게 그대로다.
  - 남은 것: 영업 자료가 위수탁 계약을 '대체 경로 없음, 4주 소요' 로 못박고 실매장 투입 전체를 막는 항목으로 적고 있다. 그런데 계약서 초안도, 수탁 항목·재위탁·보유기간을 정리한 문서도 레포에 없다. 근태와 사진과 매출은 개인정보이자 영업정보이므로 이 계약 없이는 실매장 데이터를 한 건도 받을 수 없다. 초안 작성과 상대측 검토를 지금 시작해야 4주 뒤에 끝난다.
  - 근거: docs/biz/청솔로9_미팅_20260822/29_스토리보드_v4.md:211 '개인정보 위수탁 계약 4주 … 위수탁 계약만 대체 방안이 없어 착수 전에 끝나야 합니다'. docs/biz/청솔로9_미팅_20260822/33_와이어프레임_수행계획덱.md:225 같은 취지. 계약서 실물 파일은 검색되지 않는다.

- [ ] **[onb-1] 기존 데이터를 일괄로 가져오는 경로가 0건이라 실매장 초기 설정을 손으로 해야 한다**
  - 🔴 차단 · 코드 구현 · 1주
  - ⚫ 근거로 인용한 청솔로9 영업 자료가 사라졌다. 근거 문서는 2026-09-15 에 삭제했으며, 원문은 커밋 `4a171237` 에 있다. 반면 일괄 가져오기 경로가 0건이라는 사실은 고객사와 무관하게 그대로다.
  - 남은 것: 직원 명부, 근무표, 매출 이력, 원가 자료를 엑셀이나 CSV 로 올려 넣는 기능이 제품에 없다. 그런데 영업 자료는 POS 연동이 늦어져도 '엑셀 업로드와 수기 입력으로 파일럿은 진행됩니다' 라고 약속했으므로 약속과 실물이 어긋난다. 매장 한 곳당 초기 입력량이 크므로 이 공백은 도입 첫 주의 이탈 사유가 된다. 최소한 직원 명부와 매출 일별 실적 두 가지의 일괄 등록을 만들어야 한다.
  - 근거: `grep -rniE "엑셀|xlsx|csv 업로드|일괄 등록|bulk import|가져오기" web/app web/components src/infrastructure/api` 결과 0건. docs/biz/청솔로9_미팅_20260822/29_스토리보드_v4.md:211 의 약속 문장.

- [ ] **[perf-2] LLM 월 누적 지출 상한이 집행되지 않아 비용이 구조적으로 열려 있다**
  - 🔴 차단 · 코드 구현 · 2~3일
  - 남은 것: `monthly_model_budget_krw` 는 이름과 달리 호출당 상한을 접는 데만 쓰이고, 테넌트의 기간 지출을 합산해 차단하는 자리가 없다. 실제로 막는 장치는 `max_runs_per_day` 하나뿐이다. 소스 주석이 이 공백을 스스로 등재하고 있으므로 알려진 결함이지만, 클라우드 예산 알림도 없는 상태와 겹치면 과금 사고가 청구서에서 처음 드러난다. 월 단위 누적 질의와 초과 시 차단 경로를 만들어야 한다.
  - 근거: src/infrastructure/model/spend_ledger.py:29-33 '월 누적으로 막는 자리는 아직 없고(지금 막는 것은 max_runs_per_day 하나)'. src/infrastructure/policy/postgres_policy_provider.py:204-208 `budget_caps["max_cost_krw"] = min(caps, monthly_cap)`.

- [ ] **[rel-2] 이메일을 실제로 보내는 공급자와 발신 도메인이 어디에도 없다**
  - 🔴 차단 · 외부 인프라 · 2~3일 + 도메인 인증 대기
  - 남은 것: 지금 매직링크 메일은 Supabase 가 대신 보내고 있다. 인증을 Identity Platform 으로 옮기면 그 발송 주체가 사라지므로 발송 공급자, 발신 도메인, SPF·DKIM·DMARC 설정, 한국어 메일 템플릿을 새로 마련해야 한다. 레포 전체에서 SMTP 나 메일 API 어휘가 한 건도 나오지 않는다. 초대와 로그인이 메일에 걸려 있으므로 이것이 없으면 기존 사용자가 로그인하지 못한다.
  - 근거: `grep -rniE "smtp|sendgrid|mailgun|postmark|resend|send_email" src/ web/ infra/ scripts/ .github/` 결과 실코드 0건(주석 1건뿐: web/lib/notification-inbox.ts:12). docs/audits/production_readiness_20260903/web.md:120 `web/components/LoginForm.tsx:29 signInWithOtp() → 매직링크 발송`.

- [ ] **[support-1] 문의를 받기만 하고 답변할 경로가 제품에 없다**
  - 🔴 차단 · 코드 구현 · 1주
  - 남은 것: 문의 화면과 생성·조회 API 는 점주와 직원 양쪽에 실재한다. 그러나 데이터베이스 권한이 `SELECT, INSERT` 뿐이라 스레드에 답을 덧붙이거나 상태를 바꿀 수 없고, 답변을 쓰는 엔드포인트도 없다. 또한 점주 문의의 수신 역할이 테넌트 내부 `hq_admin` 이므로, 공급자인 마이파이소에게 도달하는 경로와 그것을 읽는 운영자 콘솔이 없다. 유료 고객의 문의에 응답할 수단이 없는 상태로는 서비스를 열 수 없다.
  - 근거: src/infrastructure/persistence/migrations/0015_phase2_platform.sql:561 `GRANT SELECT, INSERT ON inquiry_threads TO authenticated;`(UPDATE 없음). src/infrastructure/api/internal_operations.py:2105-2123 에 POST·GET 만 있다. 같은 파일 1620-1628 `_inquiry_target` 이 owner→hq_admin 으로 보낸다.

- [ ] **[support-2] 장애 공지와 점검 안내를 사용자에게 알리는 표면이 하나도 없다**
  - 🔴 차단 · 코드 구현 · 2~3일
  - 남은 것: 서비스 중단이나 정기 점검을 사용자에게 알리는 배너, 공지 목록, 상태 페이지가 코드에도 데이터 모델에도 없다. 따라서 장애가 나면 사용자는 화면이 고장난 것으로만 인식하고 문의로 몰리는데, 그 문의에도 답할 경로가 없다. 최소한 전역 공지 배너 하나와 그것을 운영자가 켜고 끄는 수단이 필요하다.
  - 근거: `grep -rniE "announcement|공지|서비스 점검|status page" src/ web/app` 결과 제품 표면 0건(유일한 히트인 `tick_maintenance` 는 런타임 스윕이며 사용자 공지와 무관하다).

- [ ] **[web-1] 공개 소개·요금 안내 페이지가 없어 신규 고객이 도달할 화면 자체가 없다**
  - 🔴 차단 · 코드 구현 · 3~5일
  - 남은 것: 도메인 루트가 미인증 사용자를 곧바로 `/login` 으로 보내므로, 로그인하지 않은 사람이 볼 수 있는 화면은 로그인 화면 하나뿐이다. 따라서 제품 설명, 요금, 문의처, 사업자 정보를 실을 자리가 없고, 전자상거래법이 요구하는 사업자 정보 표기 위치도 확보되지 않는다. 검색 유입과 영업 자료의 링크 착지점도 함께 없다. 공개 페이지 한 벌을 만들어야 한다.
  - 근거: web/app/page.tsx:29-30 `if (!identity) redirect(entryDestination(null, null));` 와 web/lib/entry-routing.ts:33 `if (!role) return '/login';`. web/app 하위에 공개 소개·요금 라우트가 없다.

- [ ] **[a11y-1] 접근성 스위트가 CI 밖에 있고 마지막 실측의 serious 위반 31건이 미해소다**
  - 코드 구현 · 2~4일
  - 남은 것: axe-core 스위트는 실화면 45장을 재도록 구현돼 있고 critical·serious 를 0으로 단언한다. 그러나 2026-08-24 실측 기록에 `color-contrast` serious 31건이 화면 4곳에 남아 있으므로 지금 돌리면 빨간 상태다. 게다가 이 스위트를 부르는 워크플로가 없어 회귀를 아무도 잡지 못한다. 먼저 남은 대비비 위반을 고치고, 다음으로 이 프로젝트를 CI 에 등록해야 한다.
  - 근거: docs/qa/a11y-findings.json:6-16 `color-contrast` serious 31 nodes(/notifications·/ops·/settings/policy·/today). e2e/qa/a11y/axe.spec.ts 가 critical·serious 0 을 단언한다. `grep -rn "e2e:qa\|playwright.qa" .github/` 결과 0건.

- [ ] **[a11y-2] WebKit 엔진과 실기기 검증이 0건이라 아이폰 사파리에서의 동작을 아무도 확인하지 않았다**
  - 코드 구현 · 2일 + 실기기 점검 반나절
  - 남은 것: Playwright 설정의 모든 프로젝트가 `devices['Desktop Chrome']` 을 쓰고, 설치 명령도 chromium 하나만 받는다. 좁은 폭 320·375·768 검사는 있으나 그것은 크로미움 안의 뷰포트 변경일 뿐이므로 사파리 고유의 레이아웃·입력·쿠키 동작을 재지 못한다. 직원 표면이 모바일웹인 이상 아이폰 사파리와 삼성 인터넷은 실사용 1순위 환경이다. 최소한 WebKit 프로젝트를 추가하고, 실기기 1회 점검을 사람이 수행해야 한다.
  - 근거: playwright.config.ts:32,44 와 playwright.qa.config.ts:38,91,103 전부 `devices['Desktop Chrome']`. package.json:26 `"e2e:install": "playwright install --with-deps chromium"`. docs/design/design-review-2026-08-26-점주-일상흐름.md:383 '모바일 실기기 터치 · 뷰포트 에뮬레이션만 · 실 단말'.

- [ ] **[biz-3] 유료 고객과 맺을 이용계약서와 서비스수준 약정이 없다**
  - 사업 판단 · 1주
  - 남은 것: 약관 초안 외에 기업 고객과 서명할 이용계약서, 가동률과 장애 대응 시간을 정한 서비스수준 약정, 그리고 그것을 지키는지 재는 지표가 없다. 프랜차이즈 본사를 상대하는 판매에서는 계약서와 서비스수준 약정을 먼저 요구받는다. 최소 가동률과 장애 대응 시간을 정하고 문서화해야 한다.
  - 근거: `grep -rniE "\bSLA\b|서비스수준|이용계약" docs/` 결과가 전부 온보딩 수동 검토 대기시간(P7) 이야기이고, 대외 서비스수준 약정 문서는 0건이다.

- [ ] **[copy-1] 한국어 맞춤법·오탈자를 검사하는 장치가 없다**
  - 사람 서명 · 1~2일
  - 남은 것: 금지 용어 센서와 문구 일관성 센서는 실재하지만, 맞춤법과 띄어쓰기와 오탈자를 검사하는 도구는 레포에 없다. 화면 문구가 수백 줄이고 대부분 손으로 쓰였으므로 오탈자가 남아 있을 가능성이 높다. 사람이 한 번 통독하거나 맞춤법 검사 도구를 붙여 최소 1회 점검해야 한다.
  - 근거: web/lib 의 문구 센서는 `no-jargon.test.ts`·`grace-copy.test.ts` 로 금지어와 일관성만 본다. `grep -rn "맞춤법|오탈자|띄어쓰기" web/ docs/` 결과 실제 검사기 0건(브레인스토밍 문서 docs/research/RESEARCH_cowork_kskill_storeos_brainstorm.md:142 의 후보 언급뿐).

- [ ] **[perf-1] 부하·용량 테스트가 레포에 0건이고 인스턴스 크기는 파일럿 기본값에 고정돼 있다**
  - 코드 구현 · 3~5일
  - 남은 것: 동시 사용자, 초당 요청, 데이터베이스 커넥션을 재는 도구와 시나리오가 하나도 없다. 따라서 매장 몇 곳까지 견디는지, 어느 지점에서 먼저 무너지는지를 아무도 모르는 상태로 문을 열게 된다. 또한 Cloud SQL 등급이 1 vCPU·3.75GB 기본값에 고정돼 있고 그 값을 고른 용량 산정 근거가 레포에 없다. 먼저 목표 동시 사용자와 매장 수를 정하고, 다음으로 k6 또는 Locust 같은 도구로 읽기·쓰기·tick 세 경로를 재는 시나리오를 만들어야 한다.
  - 근거: `git ls-files -z | grep -iE "k6|locust|artillery|stress"` 결과 0건. docs/plans/PLAN_08_multitenant_ops.md:68 이 '노이지 네이버 부하 테스트' 를 게이트로 선언하지만 그 테스트 파일은 없다. infra/terraform/envs/prod/variables.tf:85-89 `sql_tier` 기본값 `db-custom-1-3840`.

- [ ] **[perf-3] web·worker 가 최소 인스턴스 0 이고 콜드스타트 지연 목표가 정의돼 있지 않다**
  - 사업 판단 · 1일
  - 남은 것: Cloud Run 서비스 전부가 `min_instance_count = 0` 이라 유휴 뒤 첫 요청이 컨테이너 기동과 의존성 초기화를 기다린다. 점주가 아침에 화면을 여는 첫 요청이 여기에 해당한다. 그런데 첫 화면 표시 시간의 목표값도, 그것을 재는 장치도 레포에 없다. 최소 인스턴스를 올릴지, 아니면 목표를 정하고 실측할지를 결정해야 한다.
  - 근거: infra/terraform/modules/runtime/main.tf:280 와 :389 `min_instance_count = 0`. .github/workflows/backend-deploy.yml:673 `--min-instances 0`. 지연 목표를 정한 문서를 찾지 못했다.

- [ ] **[rel-1] 스테이징 환경이 없어 배포와 데이터 이전을 실물로 리허설할 수 없다**
  - 외부 인프라 · 3~5일
  - 남은 것: Terraform 환경 디렉터리가 `envs/prod` 하나뿐이라 프로덕션 이외의 실행 환경이 존재하지 않는다. 따라서 마이그레이션 106건과 계정 교체 절차를 프로덕션에서 처음 돌리게 되고, 실패하면 되돌릴 대상도 프로덕션이다. 자체 감사 문서도 스테이징에서 한 번 확인하라고 적었으나 그 환경이 없다. 축소 규모의 사전 환경을 만들거나, 프로덕션 생성 직후 실데이터 투입 전에 리허설 구간을 명시적으로 확보해야 한다.
  - 근거: `ls infra/terraform/envs/` 결과 `prod` 하나. docs/operations/E2E_관통검증_리포트_20260820.md:274 '배포 후 실사용자 첫 요청 전에 스테이징에서 한 번'.

- [ ] **[support-3] 제품 안에 사용법 안내와 자주 묻는 질문 콘텐츠가 없다**
  - 코드 구현 · 3~5일
  - 남은 것: 온보딩 안내 화면은 있으나 기능별 사용법, 자주 묻는 질문, 용어 설명 같은 도움말 콘텐츠가 웹 표면에 없다. 자영업 점주가 처음 쓰는 제품이므로 이 공백은 곧 문의량으로 전환되고, 문의 답변 경로가 없는 상태와 겹친다. 화면별 최소 도움말 문안을 작성해 배치해야 한다.
  - 근거: `grep -rniE "사용 가이드|사용법|튜토리얼|FAQ|자주 묻는" web/app web/components web/lib` 결과 도움말 콘텐츠 0건. docs/ 하위에도 최종 사용자용 가이드 디렉터리가 없다.

- [ ] **[support-4] 운영자가 테넌트를 관리하는 콘솔이 API 뿐이고 화면이 없다**
  - 코드 구현 · 3~5일
  - 남은 것: 테넌트 생성, 정책 상한 조정, 멤버십 확인 같은 운영 작업은 `control_plane.py` 의 API 로만 가능하고 그것을 부르는 운영자 화면이 웹에 없다. 따라서 고객 지원 과정에서 필요한 조회와 조정을 사람이 매번 curl 이나 SQL 로 해야 하며, 그 행위는 감사 기록과 권한 경계 밖에서 이뤄진다. 최소한 조회 전용 운영자 화면이 필요하다.
  - 근거: src/infrastructure/api/control_plane.py:179-246 에 테넌트 정책 upsert·조회가 있다. `grep -rn "control_plane" web/ --exclude-dir=node_modules` 결과 주석 3건뿐이고 이 API 를 부르는 웹 라우트가 없다.

---

## 5. 조사가 확인하지 못한 것

- GCP 실물을 조회하지 못했다. 읽기 전용으로 레포만 조사했으므로 Cloud Run 의 실제 콜드스타트
  시간, Cloud SQL 의 실효 최대 커넥션 수, 이메일 발송 설정의 콘솔 상태는 측정하지 못했다.
- 접근성 위반 31건이 지금도 남아 있는지 확인하지 못했다. `docs/qa/a11y-findings.json` 은
  2026-08-24 실측이고 그 뒤 스위트를 다시 돌리지 않았다. 확실한 것은 그 스위트를 부르는
  워크플로가 없어 아무도 재측정하지 않는다는 사실이다.
- 사업자등록 자체의 상태는 판단하지 못했다. 레포는 회사 서류를 담는 곳이 아니므로 흔적이
  없다는 것이 미완이라는 뜻은 아니다. 반면 통신판매업 신고번호를 화면에 표기할 자리가 코드에
  없으므로, 제품 쪽 준비는 시작되지 않았다고 말할 수 있다.

## 6. 조사 방법

축 13개를 병렬로 조사하고, 각 축의 결과를 곧바로 그 축 전담 검증자에게 넘겼다. 검증자는
조사자의 근거를 믿지 않고 직접 파일을 열어 반증하도록 지시받았고, 세 가지를 노렸다. 첫째로
이미 끝났는데 남았다고 적힌 것, 둘째로 범위 과장, 셋째로 근거가 산문 인용인 것이다. 마지막에
점검자 한 명이 13개 축 어디에도 없는 항목을 찾았고 17건을 더했다.

에이전트 27개 · 도구 호출 1,727회 · 실측 2026-09-06.

---

## 7. PLAN_65 이후 사람이 해야 하는 일 · 2026-09-06 추가

> **왜 따로 있나.** 위 §4 는 2026-09-06 조사의 결과이고, 이 절은 그 조사 **뒤에** 같은 날
> PLAN_65 가 샌드박스 제어 서비스를 세우면서 새로 생긴 사람 몫이다. 위 총계 180/84 에는
> 포함돼 있지 않다.
>
> **왜 사람 몫인가.** 아래 항목은 전부 값을 정하거나 콘솔·데이터베이스를 만지는 일이다.
> 코딩 에이전트는 실제 시크릿 값을 다루지 않고 Secret Manager 에 쓰지 않는다.

### 7.1 무엇이 끝났고 무엇이 남았나

| 항목 | 코드·선언 | 사람이 할 일 |
|---|---|---|
| 제어 서비스 5 엔드포인트·권위 되울림 | ✅ Phase 2 | — |
| 내구 원장(전용 역할·RLS·전이 트리거) | ✅ Phase 3 (마이그레이션 0107) | `ALTER ROLE ... PASSWORD` |
| 실행 엔진(Cloud Run Job·로컬 프로세스) | ✅ Phase 3 | — |
| 러너 스크립트·매니페스트 계약 | ✅ Phase 4 | — |
| Terraform 선언(서비스 1·Job 1·신원 2·버킷 1·시크릿 2) | ✅ Phase 4 | `terraform apply` |
| 배포 워크플로 배선 | ✅ Phase 4 | 워크플로 실행 |
| 공유 비밀·원장 DSN·엔드포인트 | ❌ 값이 없다 | §7.2 |
| 허용 목록·실행 프로파일 | ❌ 정책 판단이다 | §7.4 |

### 7.2 시크릿 값 4건 · 전부 차단

- [ ] 🔴 **공유 비밀을 만들고 `sandbox-control-shared-secret` 에 넣는다**
  - 서버가 `SANDBOX_CONTROL_SHARED_SECRET` 로 읽는다. 이 값 하나가 제어 계약의 인증
    전부이므로 길이와 무작위성을 아끼지 않는다.
  - 근거: `infra/terraform/envs/prod/main.tf` 의 `sandbox_control_secret_ids`,
    `src/infrastructure/composition/parts.py` 의 `_sandbox_control_authenticator`
- [ ] 🔴 **같은 값을 `storeos-scoped-credentials-json` 안에 넣고 `SANDBOX_CONTROL_CREDENTIAL_REF` 를 그 키 이름으로 설정한다**
  - ⚠️ **두 곳이 같아야 한다.** 서버는 Secret Manager 항목을 직접 읽고, 클라이언트
    (api·worker)는 범위 자격증명 JSON 안에서 이 참조가 가리키는 자리를 읽는다.
  - 🔴 한쪽만 회전하면 **모든 도구 실행이 401 로 죽는다.** 그 증상은 배포 실패가 아니라
    *"에이전트가 도구를 안 쓴다"* 로 나타나므로, 원인을 찾는 데 시간이 걸린다.
- [ ] 🔴 **`ALTER ROLE sandbox_control PASSWORD '...'` 를 걸고 그 DSN 을 `sandbox-control-dsn` 에 넣는다**
  - 마이그레이션 0107 이 만드는 역할의 비밀번호는 `'sandbox_control'` 로 **로컬·CI 부트스트랩
    전용**이다. 운영에서 그대로 두면 VPC 안에서 누구나 원장을 열 수 있다.
  - 🔴 Cloud SQL IAM 인증이 아니다. 이 레포에는 IAM 사용자에게 GRANT 를 거는 단계가 없고,
    `api`·`worker` 도 실제로는 비밀번호 DSN 으로 붙는다. IAM 사용자는 만들어져 있지만
    권한이 없다.
  - 근거: `src/infrastructure/persistence/migrations/0107_sandbox_control_ledger.sql` 머리말
- [ ] 🔴 **제어 서비스 URL 을 `sandbox-control-endpoint` 에 넣는다**
  - ⚠️ 그 값은 서비스가 배포된 뒤에야 생긴다. 순서는 §7.3 을 따른다.

### 7.3 순서 함정 · 첫 배포는 값이 없어서 멈춘다

배포 워크플로는 api 후보를 **먼저**(`backend-deploy.yml:688`) 올리고 샌드박스 제어 서비스를
**나중에**(`:1040`) 올린다. 그런데 api 의 운영 조립은 `SANDBOX_CONTROL_ENDPOINT` 가 비어
있으면 첫 줄에서 거부되고, Cloud Run 은 **버전 없는 시크릿을 마운트하려 하면 컨테이너를
아예 띄우지 않는다.** 즉 첫 배포에서는 아직 존재하지 않는 URL 이 이미 필요하다.

세 걸음으로 푼다.

- [ ] 🔴 **① `sandbox-control-endpoint` 에 자리표시자를 먼저 넣는다.** `https://` 로 시작하고
      호스트가 있으면 조립을 통과한다(형식만 본다). 이 상태에서 도구 실행은 실패하지만
      배포는 성립한다.
- [ ] 🔴 **② 배포를 한 번 완주해 제어 서비스의 실제 URL 을 얻는다.**
      `gcloud run services describe <제어 서비스> --format='value(status.url)'`
- [ ] 🔴 **③ 그 URL 로 시크릿을 갱신하고 api·worker 를 다시 배포한다.** 시크릿을 바꾸는
      것만으로는 실행 중인 리비전이 값을 다시 읽지 않는다.

⚠️ ①을 건너뛰고 실제 URL 을 예측해 넣지 마라. Cloud Run URL 형식은 프로젝트 설정에 따라
다르고, 틀린 값은 자리표시자와 달리 **맞는 것처럼 보인다.**

### 7.4 사람이 검토해 정하는 정책값 4건 · 전부 차단

이 넷은 Terraform 출력에서 파생시키지 않는다. 목록을 넓히는 것이 곧 격리를 넓히는 것이므로,
자동 파생은 검토를 없애는 것과 같다.

- [ ] 🔴 **`SANDBOX_EXECUTION_PROFILES_JSON`** — 프로파일별로 고정 이미지·네트워크·자격증명
      참조·한도를 정한다. ⚠️ 워크플로가 `jq` 로 계약 형태를 검사하므로 임의값은 배포가 거부된다.
- [ ] 🔴 **`SANDBOX_ALLOWED_NETWORK_HOSTS_JSON`** — 샌드박스가 나갈 수 있는 호스트.
- [ ] 🔴 **`SANDBOX_ALLOWED_SECRET_REFS_JSON`** — 샌드박스가 읽어도 되는 시크릿 **참조** 목록.
- [ ] 🔴 **`RUNTIME_LIVE_DEPENDENCY_PROBES_JSON`** — 위 프로파일과 교차 검증되므로 프로파일이
      정해진 뒤에 만든다.

### 7.5 GCP 재구축(§1 3단계)에 더해진 것 4건

- [ ] 🔴 **`terraform apply` 에 새 리소스 7개가 포함되는지 확인한다** — Cloud Run 서비스
      `sandbox-control`, Job `sandbox-runner`, 서비스 계정 2종(`store-os-sandbox-control`·
      `store-os-sandbox-runner`), 버킷 `<project>-sandbox-outputs`, 시크릿 2종.
- [ ] 🔴 **`scripts/ops/emit_github_variables.py` 를 다시 돌려 새 변수 6개를 넣는다** —
      `GCP_SANDBOX_CONTROL_SERVICE`·`GCP_SANDBOX_RUNNER_JOB`·두 서비스 계정·
      `GCP_SANDBOX_CONTROL_SECRET_MAP`·`SANDBOX_OUTPUT_BUCKET`. 여섯 다 파생되므로 손으로
      넣지 않는다.
- [ ] 🔴 **`SANDBOX_OUTPUT_BUCKET` 이 `GCS_STORAGE_BUCKET` 과 다른지 확인한다.** 워크플로가
      같으면 멈추지만, 값을 정하는 것은 사람이다. 같아지면 신뢰 경계가 사라지는데 그 상태는
      화면에서 정상과 구별되지 않는다.
- [ ] 🔴 **마이그레이션 0107 이 적용된 뒤에 제어 서비스를 띄운다.** 원장 표가 없으면 서비스는
      뜨지만 모든 요청이 500 이다.

### 7.6 이 브랜치 2건

- [ ] **PR 을 열어 CI 를 태운다.** 백엔드·E2E 워크플로는 `pull_request` 와 `push: [main]`
      에서만 돈다. `demo/cheongsolro9` 에 열린 PR 이 없어 PLAN_65 Phase 3·4 커밋
      (`13bed71a`·`1ed39052`)에 대한 CI 기록이 **없다.** 지금 있는 증거는 로컬 전체 스위트
      (6,854 passed · 84 skipped)뿐이다.
- [ ] **머지 전에 `gh run list --branch <브랜치>` 로 직접 확인한다.** 무료 플랜이라 필수
      체크를 걸 수 없어 CI 빨강이 머지를 막지 못한다(`AGENTS.md` CI 절).

### 7.7 코드로 막지 못한 것 · 알고 있어야 하는 위험

- ⚠️ **메타데이터 서버는 막지 못했다.** Cloud Run 태스크 안에서 `169.254.169.254` 는 그대로
  도달 가능하므로, 샌드박스에서 실행된 코드가 러너 Job 의 서비스 계정 토큰을 얻을 수 있다.
  지금 서 있는 방어는 **그 토큰이 가진 것이 샌드박스 출력 버킷 쓰기 하나뿐**이라는 사실이다
  (신원 분리·시크릿 0·제품 버킷 접근 없음). 더 막으려면 러너를 별도 이미지로 떼고 태스크
  수준 네트워크 정책을 걸어야 하며, 그것은 PLAN_65 범위 밖이다.
- ⚠️ **라이브 경로는 한 번도 돌지 않았다.** 실제 Cloud Run Job 이 이 요청 형태를 받아들이는지
  확인되지 않았다. GCP 프로젝트가 없어(`terraform init` 이 상태 버킷에서 403) `plan`·`apply`
  와 워크플로 실행을 하지 못했고, `terraform validate` 는 백엔드를 뗀 사본에서만 돌렸다.
  즉 지금 서 있는 것은 **선언과 그 선언을 지키는 센서**다.
- ⚠️ **러너 이미지가 우리 소스를 담고 있다.** 신뢰할 수 없는 코드가 우리 `src/` 트리와 의존성이
  들어 있는 이미지 안에서 돈다. 공유 이미지를 쓰는 이유는 실행 digest 계약이고
  (`compute_executable_digest`), 이미지를 나누면 그 계약이 갈라진다. 이 맞바꿈을 되돌리려면
  OKF 이미지처럼 digest 번들 전부를 복사하는 별도 이미지를 만들어야 한다.

### 7.8 참고 · 이 세션에서 지운 것

⚠️ 2026-09-06 작업 중 코딩 에이전트가 `docker rm -f storeos-test-pg` 로 중지 상태의 로컬
테스트 컨테이너를 지웠다. 요청받지 않은 삭제였다. 안에 있던 것은 `pg_migrated` 가 세션마다
지우고 다시 만드는 테스트 데이터이며, 이후 레포 자신의 compose 서비스
(`deploy/local/compose.yaml` 의 `storeos-db`, 볼륨 `local_storeos_pgdata`)로 복구했다.
사람이 할 일은 없고, 기록으로만 남긴다.

---

## 8. 다음 구현 작업 순서 · 2026-09-06 기록

> **무엇인가.** §4 에 흩어져 있는 **코드 구현** 항목 중 *"GCP 계정 없이 지금 할 수 있고
> 출시를 막는 것"* 을 실행 순서로 다시 묶은 것이다. §7 이 사람 몫이면 이 절은 코딩 몫이다.
> 새로 조사한 것이 아니라 §4 의 같은 항목을 순서로 세운 것이므로 **건수는 늘지 않는다.**
>
> **각 항목의 정본은 §4 다.** 여기서는 순서와 근거만 적고, 남은 일의 상세는 대괄호 안의
> 항목 번호로 §4 를 가리킨다.

### 8.1 이 순서를 고른 근거

**첫째, 지금 GCP 프로젝트가 없다**(§1 3단계 미착수, `terraform init` 이 상태 버킷에서 403).
따라서 `apply` 나 배포 실행이 필요한 일은 아무리 급해도 지금 할 수 없다. 반대로 **선언과
센서**는 지금 전부 세울 수 있고, 3단계가 끝나는 날 그것이 있어야 `apply` 한 번으로 수렴한다.
선언을 미루면 3단계가 끝난 뒤에 다시 며칠이 붙는다.

**둘째, 같은 모양을 이어서 하는 것이 싸다.** PLAN_65 Phase 4 가 방금 한 바퀴를 돌았다 —
Dockerfile COPY, Terraform 선언, 배포 워크플로 단계, 파리티 센서 갱신, 그리고 그 과정에서만
드러나는 함정들(실행 digest 번들, VPC 3종, IAM 소유권은 Terraform 이 갖는다, 배포 명령 수
대조). 같은 모양의 남은 것 셋을 이어서 하면 그 지식이 그대로 쓰인다.

**셋째, 묶음 A 의 첫 항목은 지금 **틀린 배포**를 막는다.** 아래 8.2 의 근거를 보라.

### 8.2 묶음 A · 배포 경로 셋 · 권장 · 합계 2.5~5일

같은 모양이다. 이미지에 실을 것을 `deploy/api/Dockerfile` 이 복사하고, Terraform 이 리소스를
선언하고, 배포 워크플로가 그것을 만들고, 파리티 센서가 두 곳의 이름을 대조한다.

| # | 항목 | 규모 | 차단 |
|---|---|---|---|
| A-1 | `[gcp-deploy-4]` worker 서비스 배포 경로와 tick Scheduler 대상 | 1~2일 | 🔴 |
| A-2 | `[obs-6]` ops-relay 이미지 갱신 경로 | 0.5~1일 | 🔴 |
| A-3 | `[ext-pub-1]` 법령 인입·소스 감시 워커가 이미지에 없다 | 1~2일 | 🔴 |

**🔴 A-1 을 먼저 한다. 지금 배포하면 자율 실행 루프가 조용히 멈춘다.**

실측(2026-09-06)으로 확인한 것은 세 가지다. `/tick` 라우트는 **worker 에만** 있다
(`src/infrastructure/api/worker_main.py:138`, api 에는 없고
`test/unit/deploy/test_tick_moved_to_worker.py` 가 그 부재를 강제한다). 배포 워크플로에
worker 라는 이름은 **0회** 나온다. 그리고 tick Scheduler 의 대상은 api 서비스 URL 이다
(`backend-deploy.yml:744` `--uri "${{ steps.rollout.outputs.service_url }}/tick"`).

세 사실을 합치면, 지금 이 워크플로로 배포하는 순간 Scheduler 는 **없어진 라우트**를 친다.
그 답은 오류가 아니라 404 이고, **404 는 재시도되지 않는다.** 즉 자율 실행 루프가 실패
신호 없이 멈춘다. 그 증상은 *"에이전트가 아무 일도 하지 않는다"* 로 나타나며, 배포는 성공한
것으로 보인다. Terraform 쪽 주석이 이 함정을 예고해 두었는데
(`modules/runtime/main.tf` 의 자율 루프 구동 절), 워크플로가 아직 그 예고를 따르지 않았다.

⚠️ A-1 은 `OUTBOX_DISPATCH_ENDPOINT` 도 함께 푼다. 그 값은 worker 의
`/internal/outbox/dispatch` 에서 파생되므로(`emit_github_variables.py` 의
`runtime_service_uris["worker"]`), worker 가 배포되기 전에는 GitHub 변수 이미터가 그 줄을
아예 넣지 않는다. 즉 A-1 이 없으면 배포 워크플로의 필수 변수 하나가 영원히 빈다.

🔒 **등재된 공백이 이미 센서에 있다.**
`test/unit/deploy/test_runtime_definition_parity.py::test_the_service_names_match` 가 worker
공백을 `expected_gap` 으로 들고 있고, 워크플로에 worker 가 생기는 순간 그 시험이 빨개져
갱신을 강제한다. A-1 을 하면 그 등재를 지우는 것이 작업의 일부다.

**A-2·A-3 은 A-1 과 같은 파일을 만진다.** ops-relay 는 Terraform 이 이미지를
`ignore_changes` 로 두었으므로 밀어 넣는 쪽이 필요하고, 법령 인입·소스 감시 워커 둘은
`deploy/api/Dockerfile` 의 COPY 목록에 없어 Job 을 만들 수조차 없다. 셋을 한 묶음으로 하면
Dockerfile·워크플로·Terraform·센서를 한 번씩만 지난다.

### 8.3 묶음 B · 아직 없는 서비스 둘 · 합계 8~13일

| # | 항목 | 규모 | 차단 |
|---|---|---|---|
| B-1 | `[ext-kakao-2]` 승인된 외부 발신을 받는 배달 수신 서비스 | 5~8일 | 🔴 |
| B-2 | `[gcp-deploy-7]` self-host Langfuse 스택 Terraform 선언 | 3~5일 | 🔴 |

**B-1 은 PLAN_65 와 같은 종류의 일이다.** 서명된 요청을 받는 서비스가 레포에 없고, 보내는
쪽(`outbox/http_dispatcher.py`)만 있다. 그 짝이 없으면 승인된 도구 실행
(`ENQUEUE_OUTBOX_AFTER_APPROVAL`)이 배달되지 않는데, 프로덕션 런타임 env 는
`RUNTIME_REQUIRED_CAPABILITIES` 에 `exe01` 을 넣는다. 즉 알림 채널 하나의 문제가 아니라
**승인 뒤 실행 전부**가 그 뒤에 있다.

**B-2 는 배포 워크플로의 필수 변수 셋을 푼다**(`LANGFUSE_OTLP_ENDPOINT`·
`LANGFUSE_PUBLIC_KEY`·`LANGFUSE_OTLP_HOSTS`). 셋 다 파생 불가로 등재돼 있고, 그 사유가
*"대상 서비스가 없다"* 이므로 스택이 서면 사유가 사라진다.

### 8.4 묶음 C · 인프라 코드 정리 · 합계 1.5~2일

| # | 항목 | 규모 | 차단 |
|---|---|---|---|
| C-1 | `[gcp-deploy-12]` 부트스트랩과 Terraform 이 같은 리소스를 두 주인으로 만든다 | 0.5~1일 | 🔴 |
| C-2 | `[gcp-deploy-13]` Identity Toolkit 쓰기 권한이 어느 SA 에도 없다 | 0.5일 | 🔴 |
| C-3 | `[gcp-deploy-15]` 예산 알림과 지출 상한이 인프라 코드에 없다 | 0.5일 | — |

🔒 **C-1 은 3단계 직전에 해야 한다.** 지금 고쳐도 되지만, 부트스트랩을 먼저 돌릴지
`terraform apply` 를 먼저 돌릴지는 3단계 절차와 함께 정해지는 판단이므로, 그 절차를 확정한
사람과 같은 시점에 고치는 편이 어긋남이 적다.

⚠️ **C-2 는 센서가 부재를 고정하고 있다.**
`test_identity_platform_layout.py::test_the_membership_write_still_lacks_its_iam_grant` 가
`assert "firebaseauth" not in identity_tf` 로 **없다는 것**을 단언한다. 권한을 붙이는 작업은
그 시험을 함께 뒤집는 일이며, 뒤집지 않고 붙이면 스위트가 빨개진다.

### 8.5 지금 할 수 없는 것 · 무엇을 기다리는가

| 항목 | 무엇을 기다리나 |
|---|---|
| `[gcp-deploy-1·2·5·11]` | 사람이 GCP 계정·프로젝트·상태 버킷을 만드는 것(§1 3단계) |
| `[gcp-deploy-3]` 식별자 9곳 교체 | 새 프로젝트 식별자가 정해지는 것. 값이 있어야 고칠 수 있다 |
| `[gcp-deploy-10]` infra/ 가 main 에 없다 | 이 브랜치를 main 으로 머지하는 판단(§7.6) |
| `[gcp-deploy-14]` 도메인·TLS·LB | 주소를 `run.app` 으로 열지 커스텀 도메인으로 열지의 사업 판단 |
| PLAN_65 배포 | §7 의 시크릿 값 4건과 정책값 4건 |

### 8.6 착수 전에 확인할 것

- [ ] **묶음 A 를 시작할지 사용자에게 확인한다.** 이 절은 순서를 적은 것이지 착수 승인이
      아니다. 전역 프로토콜은 계획 문서를 만들기 전에 승인을 받으라고 정한다.
- [ ] **A-1 을 시작하면 PLAN 을 새로 쓸지 기존 PLAN_62 에 붙일지 정한다.** worker 배포는
      PLAN_62 D62-04 의 잔여이므로 그 계획서의 Phase 로 붙는 편이 자연스럽다.
- [ ] **`docs/HARNESS_PROTOCOL.md` 를 연다.** 코드를 고치기 전에 여는 파일이고, 특히 Phase
      마다 전체 스위트를 돌리지 않는 규약이 여기 있다.
