# P6 배포 준비와 인수 절차

기준일: 2026-11-04 · 상태: 웹 설정·검사 구현, 실제 배포 미실행

## 1. 배포 위치와 현재 범위

| 구성 | 배포 대상 | 현재 상태 |
|---|---|---|
| 점주·직원 웹과 BFF | Vercel Pro, Root Directory `web`, 함수 `icn1` | 설정·검사 구현. 프로젝트·주소 미지정 |
| manager·patrol·concierge·dossier·replay | LangSmith APAC, staging/production Dedicated 각각 1개 | 미생성. P0 무료 probe와 별개 |
| 업무 API·worker·업무 DB | GCP 서울, PLAN_62 | D62-12 접촉 보류 유지 |
| 파일·보호된 매니저 기억 | 서울 Store OS HTTP API | 실제 저장 소유자 조립·인수 잔여 |

이번에는 배포 설정과 결정론 검사를 바꿨습니다. 제품 Agent의 루프·판단·도구 호출은 바꾸지 않았으며 이 변경의 새 Native 제품 인수 run은 실행하지 않았습니다. 전체 pytest의 대역 graph 회귀는 별도입니다. 기존 근거는 [P5 기록](../p5/REPORT_p5_20261104.md)으로 유지합니다.

`web/vercel.json`은 Next.js·서울 함수 리전·빌드 전 검사·Git 자동 배포 OFF를 지정합니다. Vercel 프로젝트 Root Directory는 `web`입니다. 루트 pnpm workspace와 고정 lock으로 설치합니다. 기존 standalone 출력은 유지하고 별도 직원 프런트는 만들지 않습니다.

기존 `.github/workflows/web-deploy.yml`의 gate/deploy 2개 job은 비활성화했습니다. Cloud Run 빌드·복귀 코드는 이력으로 남습니다. Terraform web 선언·계정·출력도 동결 상태로 남아 있으므로 H9 전체 인프라 전환이 완료된 것은 아닙니다. GCP 적용 전에 제외 범위와 실제 state 영향을 검토해야 합니다. 이번에 Terraform plan/apply나 GCP API를 호출하지 않았습니다.

## 2. 웹 환경과 검사

`web/deployment-targets.json`에는 비밀이 아닌 Vercel 프로젝트 ID와 환경별 API·Supabase origin만 넣습니다. 현재는 모두 `null`입니다. 키 값이나 토큰은 이 파일에 넣지 않습니다.

| 변수 | preview | production |
|---|---|---|
| `VERCEL`, `VERCEL_ENV`, `VERCEL_PROJECT_ID` | 플랫폼의 preview·project 값 | 플랫폼의 production·project 값 |
| `STOREOS_API_URL` | 시험 API의 HTTPS origin | 운영 API의 HTTPS origin |
| `NEXT_PUBLIC_SUPABASE_URL` | 분리된 시험 인증 프로젝트 | 운영 인증 프로젝트 |
| `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` | 해당 시험 프로젝트 public 키 | 해당 운영 프로젝트 public 키 |
| `NEXT_PUBLIC_OAUTH_PROVIDERS` | callback을 설정한 kakao/google/apple | 운영 callback을 확인한 provider |
| `NEXT_PUBLIC_TOSS_CLIENT_KEY` | `test_ck_` 클라이언트 키 | `live_ck_` 클라이언트 키 |

키 값은 Vercel의 해당 환경 변수에 직접 입력합니다. 루트 `.env`를 복사하지 않습니다. public 키의 유형 검사는 실제 프로젝트 귀속·서명·로그인 성공을 증명하지 않습니다. 환경별 로그인·회원 생성·세션 갱신·결제 연결은 실제 배포에서 인수합니다. 이 검사는 결제·발송을 수행하지 않습니다.

검사는 환경 간 API/Auth host 중복, pin과 다른 프로젝트·origin, 위험 URL, 선택된 백엔드 자격증명, 미검토 public 변수, E2E 자격증명·모의 설정과 잘못된 결제 환경을 거절합니다. 앱 public 변수와 공식 Vercel framework public metadata는 유한 목록으로 허용합니다. 임의의 `NEXT_PUBLIC_VERCEL_*`는 예외가 아닙니다. 오류에 환경 변수 값을 넣지 않습니다.

```powershell
node web/scripts/check-deployment.mjs --repository
node --test web/scripts/check-deployment.test.mjs
```

첫 명령은 현재 `repositoryConfigurationValid: true`, `targetsConfigured: false`입니다. 설정 형식 통과와 대상 미구성을 구분한 결과이며 배포 준비 완료나 승인을 뜻하지 않습니다. 인자 없는 검사는 실제 Vercel preview/production 환경과 완성된 pin을 요구하며 누락 시 코드 2로 종료합니다. `buildCommand`는 이 검사 뒤에만 Next build를 실행합니다.

`plan76-deployment-checks.yml`은 PR·main push·수동 실행에서 두 검사를 수행합니다. contents read만 사용하고 배포 secret·WIF를 읽지 않습니다. 배포를 생성·승격·삭제하지 않습니다. 로컬 verify:web에도 Node 검사를 포함했습니다. 아직 푸시하지 않아 GitHub 실제 실행 결과는 없습니다.

## 3. 운영 연결의 선행 조건

1. 매니저의 현재 위임·prepared input·실제 run lease를 원격 source와 묶고 기존 게시·terminal 영수증 transaction을 연결합니다. 가짜 lease를 전달하지 않습니다.
2. 예약 service principal과 현재 위임을 canonical source에 결속합니다. owner 역할로 바꿔 검사를 통과시키지 않습니다.
3. dossier job ID·parent run·policy/schema 핀·별도 job lease와 실행 원장을 연결합니다. parent 종료를 job 중지와 혼동하거나 임의의 child run을 만들지 않습니다.
4. 실제 PG의 migration 0380~0382·RLS·경쟁 claim·중지/철회·동일 키 재시작을 인수합니다. 응답 불명인 실행을 새로 만들지 않습니다.

[P3](../p3/ASSEMBLY_contract_20261103.md)·[P4](../p4/ASSEMBLY_contract_20261103.md)·[P5 조립](../p5/ASSEMBLY_contract_20261104.md)의 이 잔여는 미완료입니다. `AGENT_REMOTE_STORE/EXECUTION/PORTS/DISPATCH`는 기본 OFF입니다. 웹 pin을 채우는 것으로 Agent 운영 연결이 완료되지 않습니다.

## 4. 자원 생성 전에 확정할 항목

| 항목 | 필요한 근거 | 현재 |
|---|---|---|
| GCP | D62-12 해제 프로젝트·도메인·자원·예산 | 미확정, 접촉 보류 |
| Vercel | team/project·Pro 상태·환경별 API/Auth·callback·도메인 | pin 미지정. read-only 조회에서 선택 team의 해당 저장소 프로젝트 0개. Pro 상태는 응답으로 확인 못 함 |
| Dedicated | staging/production 대상·용량·예산·자동 갱신 OFF | 미생성, P0 변경 없음 |
| 복구 | backup 보관 기간·PITR 범위·요청 절차·RTO/RPO·복구 후 API/키 영향 | 공식 문서의 일반 backup/PITR만 확인. 대상 조건·실제 복구 미확인 |
| 데이터·운영 | P2 Cloud 저장 암호화/삭제, 합성 자료 제한, 담당·조회·경보 수신 | 미인수 |

2026-11-04 게시 요금으로 Dedicated Small 최소 비용은 환경당 시간당 $0.5335입니다. 2개 상시 유지 시 시간당 $1.067, 30일 720시간에 $768.24입니다. autoscaling·모델·trace·세금·GCP를 제외한 최소 추정입니다. Vercel Pro 게시 기본료는 월 $20이며 추가 사용료가 있을 수 있습니다. 결제한 LangSmith Plus 좌석료와 Dedicated 자원료를 구분합니다. 계정의 실제 요금·적용 견적은 생성 전에 재확인해야 하며 이 계산은 승인이나 비용 상한 보장이 아닙니다. [Dedicated 요금](https://docs.langchain.com/langsmith/billing#langsmith-deployment-billing), [용량](https://docs.langchain.com/langsmith/cloud-platform-features#sizes), [Vercel 요금](https://vercel.com/pricing)을 근거로 계산했습니다.

## 5. 승인된 배포의 인수와 복귀

아래는 미실행 계획입니다. 자원·비용 승인은 PLAN76 공통 인계 §3을 따릅니다.

1. 검토한 source bundle·설정·migration·secret 참조·이전 revision을 기록합니다. GCP 범위가 열리면 업무 API·저장·결과 소유자부터 준비하고 헬스·RLS·기본 OFF를 확인합니다.
2. 합성 입력만 받는 staging Dedicated를 새로 생성합니다. 기존 5개 graph·custom auth·TTL·AES JSON·내장 store OFF를 유지합니다. 설치 CLI의 type 이름과 APAC workspace를 재확인해 Serverless 기본값을 그대로 쓰지 않습니다. backup·삭제·재시작을 대상에서 인수합니다.
3. 검토한 pin으로 preview를 배포합니다. BFF→서울 API→Native→모델/도구→업무 원장→화면을 같은 run으로 대조하고 trace 수신·내용을 검토합니다. 긴 실행의 재접속·승인·중지를 확인합니다.
4. production 후보는 production 환경으로 만들되 도메인을 바로 배정하지 않는 staged build로 검증합니다. preview 승격 시 환경 변수 때문에 재빌드될 수 있으므로 같은 시험 산출물로 간주하지 않습니다. 검토한 후보와 revision만 승격합니다.
5. 검증된 이전 web deployment/Agent revision으로 복귀하는 시험을 1회 수행합니다. 첫 배포는 먼저 기준 revision이 필요합니다. 복귀 후 현재 source·권한·진행 run·업무 원장을 대조합니다. 코드 복귀로 외부 효과나 DB migration이 취소됐다고 표시하지 않습니다.
6. 운영 감시는 담당·조회와 실제 경보 수신까지 확인합니다. P6 완료에는 배포 ID·revision·trace·DB·화면·복귀 증거가 모두 필요합니다.

## 6. 공식 근거와 검증 기록

- [Vercel 설정](https://vercel.com/docs/project-configuration/vercel-json), [함수 리전](https://vercel.com/docs/functions/configuring-functions/region), [Git OFF](https://vercel.com/docs/project-configuration/git-configuration), [시스템 변수](https://vercel.com/docs/environment-variables/system-environment-variables), [framework 변수](https://vercel.com/docs/environment-variables/framework-environment-variables)
- [Vercel 승격](https://vercel.com/docs/deployments/promoting-a-deployment), [복귀](https://vercel.com/docs/instant-rollback), [LangSmith 배포](https://docs.langchain.com/langsmith/deploy-to-cloud)
- [P6 준비 검증 기록](REPORT_p6_preparation_20261104.md)
