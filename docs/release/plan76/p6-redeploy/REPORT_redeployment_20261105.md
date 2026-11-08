# Cloud 재배포 준비와 로컬 인수 검증

작성일: 2026-11-05 · 상태: 가입 권한·배포 연결 수정, 로컬 검증 완료 · 실제 Cloud 재배포·운영 인수 미완료

## 이번에 수정한 문제

서울 시험 API는 전역 tenant를 열거하는 `STOREOS_SERVICE_DSN`을 받지 않도록 설계돼 있었습니다. 반면 가입 서비스는 그 연결을 요구했습니다. 이 상태로 배포하면 운영 API 시작 또는 신규 가입이 실패합니다. 공개 API에 관리자 연결을 추가하지 않고, `STOREOS_WORKSPACE_PROVISIONING_DSN`과 전용 `workspace_bootstrap` 로그인을 연결했습니다.

운영에서는 이 전용 연결을 필수로 요구합니다. DSN의 사용자 이름과 실제 DB 로그인 권한을 모두 검사합니다. superuser·RLS 우회·DB 생성·역할 생성·복제와 다른 역할 상속을 거절합니다. tenant를 모르는 시점에는 확인된 사용자 ID 한 개로 tenant를 찾는 함수만 호출합니다. 전역 사용자·tenant 조회는 0행이며 함수 소유자 역할로 전환할 수 없습니다. tenant를 만든 뒤 서버가 설정하는 tenant·actor 범위에서 사용자와 소속을 저장합니다.

추가 migration `0388_workspace_bootstrap_login.sql`은 처음에 비활성 로그인으로 역할을 만듭니다. 운영 migration은 SQL 적용 뒤 자격증명과 기존 권한을 검사하고 SCRAM 비밀번호·로그인을 활성화합니다. 소속 claim을 재동기화하는 기존 행 잠금에는 PostgreSQL의 UPDATE 권한이 필요했습니다. `tenant_memberships.id` 한 열에만 권한을 주었고 role·status·store_id·user_id 변경 권한은 없는지 실제 DB에서 확인했습니다. 기존 migration 327개의 원문은 바꾸지 않습니다.

서울 Terraform의 API·migration에는 가입 Secret을 주고 dispatcher에는 주지 않습니다. 기존 수동 production 경로의 자격증명 생성 도구, bootstrap, 배포 workflow와 Terraform migration Job에도 같은 계약을 반영했습니다. 실제 Secret 생성이나 workflow 실행은 하지 않았습니다.

서울 시험 root에서 가입 후 인증 claim 갱신에는 API 서비스 계정의 `firebaseauth.users.update` 권한 한 개를 선언했습니다. 검토된 runtime을 켤 때만 연결하며 기본 기반 구성에는 만들지 않습니다. 이 역할에는 사용자 열거·생성·삭제 권한이 없습니다. 이 권한은 [Identity Platform accounts:update 공식 계약](https://docs.cloud.google.com/identity-platform/docs/reference/rest/v1/projects.accounts/update)을 따릅니다. [Google 공식 지원 목록](https://docs.cloud.google.com/iam/docs/custom-roles-permissions-support)에서도 custom role 지원을 확인했습니다. 실제 Cloud IAM·인증 프로젝트 초기화와 JWT 검증을 통과했다는 뜻은 아닙니다.

## 실제 로컬 실행과 실패·복구

별도 Docker PG16.15에서 합성 자료와 제한된 관리자를 사용했습니다. migration 관리자는 superuser·RLS 우회 권한이 없고 DB·역할 생성은 허용했습니다. 플랫폼 관리자는 DB 초기화·카탈로그 읽기 설정·격리 결과 대조·정리에 사용했습니다. HTTP 검사의 인증 신원과 claim 갱신은 대역이며 DB 저장과 권한 검사는 실제 PG를 사용했습니다. 공유 개발 DB·실제 고객 자료·외부 모델은 사용하지 않았습니다.

첫 DB 실행은 bootstrap에 허용 RLS 정책이 없어 tenant INSERT를 거절했습니다. 새 migration에 tenant·actor 정책을 연결한 뒤 두 번째 실행에서 소속 재동기화의 행 잠금 권한 누락을 확인했습니다. `UPDATE(id)`만 추가했습니다. 각 SQL 변경 뒤 이번에 만든 임시 DB를 새로 시작해 기존 설치 이력을 바꾸지 않았습니다. 최종 실제 PG 검사는 **9 passed**입니다. 제한 관리자·가입 전용 로그인 각각의 HTTP 가입→매장 등록/조회, 다른 tenant 거절, 기존 가입 재동기화, 전역 열거·역할 전환·카탈로그 접근 거절, migration 재실행·checksum·실패 rollback을 포함합니다.

최종 API 이미지의 실제 운영 migration도 새 로컬 DB에서 두 번 실행했습니다. SQL **328개**와 가입 로그인 활성화는 완료했습니다. 두 번 모두 `LAB-01 trusted reviewer keyring is invalid`로 exit 1을 반환했습니다. 기대한 보호 조건을 확인한 음성 검증이며 운영 migration 인수 성공이 아닙니다. [실행 결과](evidence/production-image-result.json)에 `production_accepted=false`로 남깁니다.

관련 배포 단위·운영 조립·Secret 생성/전달 검사, mypy 1,074개 소스, Ruff가 통과했습니다. 서울 Terraform mock 검사 **18 passed, 0 failed**와 기존 production Terraform 문법 검증도 통과했습니다. mock plan·가짜 환경의 조립 검사를 실제 Cloud 연결·IAM·adapter 검증으로 세지 않습니다. 최종 전체 검사 결과와 소스/문서 고정 여부는 [전체 검사 원본](evidence/full-gate.json)이 정본입니다. 검사 중에는 소스와 문서를 바꾸지 않습니다.

첫 전체 검사 준비 때 호스트 메모리 부족을 관찰했고 이후 검사 세션이 사라져 종료 결과를 확보하지 못했습니다. 이를 [중단](evidence/full-gate-interrupted.json)으로 보존했습니다. 다음 전체 실행은 백엔드 12,927개를 통과했으나 웹의 삭제 심볼 검사가 5초를 넘겨 exit 1로 끝났습니다. 소스와 문서는 실행 전후 같았습니다. [실패 원본](evidence/full-gate-web-timeout.json)을 남겼으며 이 실행에서 웹 빌드와 별도 보안 검사는 시작되지 않았습니다.

해당 웹 검사는 단독 실행에서 15개가 통과했습니다. 같은 파일들을 항목마다 다시 읽는 부분을 한 번 읽은 소스에 대조하도록 바꿨습니다. 파일 범위와 15개 검사는 유지했습니다. 수정 전 단독 검사 본문 6.01초, 수정 후 0.089초로 통과했습니다. 변경한 테스트의 lint·타입과 최종 전체 검사도 통과했습니다. Agent나 사용자 기능의 실행 루프를 바꾼 수정은 아닙니다.

최종 `pnpm run verify:full`은 **2026-11-05 21:44:18 KST**에 **exit 0**으로 끝났습니다. 코드·설정 **10,341개**와 Markdown **737개**가 검사 전후 같아 엄격한 입력 고정도 통과했습니다. Next 생성 타입은 빌드 형태로 먼저 준비했으며 이번에는 생성 파일 변경도 없습니다. 백엔드는 `12927 passed, 5086 skipped, 1 xfailed, 342 warnings, 79 subtests passed in 1201.78s (0:20:01)`, 별도 보안 검사는 `1125 passed, 1052 skipped, 15837 deselected, 1 warning in 79.09s`입니다. 웹은 4,682 passed·6 skipped, Node 14개와 직원 화면 61개도 통과했습니다. 정적 검사·타입·OpenAPI 대조·웹 빌드가 모두 포함됩니다. 일반 suite의 skip은 별도 실제 PG 9개와 합산하지 않습니다. [전체 실행 로그](evidence/full-gate.log)와 [입력 고정 원본](evidence/full-gate.json)을 봅니다.

기존 DB pool 종료 시 `I/O operation on closed file` 로깅 오류와 웹 lint·테스트 DOM 경고는 원본 로그에 남겼습니다. 이를 새 Agent 행동 실패나 운영 인수 성공의 근거로 쓰지 않습니다. 검사 종료 뒤 이 보고서와 공통 인계의 결과 설명을 갱신했습니다. [최종 재조회](evidence/closeout.json)에서 현재 소스·이전 SQL·dependency lock·이미지와 임시 컨테이너 상태를 확인합니다.

## 실행 이미지와 코드

작업 위치는 W checkout, 브랜치는 `codex/plan71-handoff-20261017`, 출발 HEAD는 `c87dc5a99ac2b3d7e78eb6ff5e8bd5374ffac0c5`입니다. 후속 변경은 미커밋 상태이며 기본 Desktop 폴더와 같다고 보지 않습니다. 공유 `.venv` 대신 기존 P2 격리 환경을 사용했고 root dependency lock은 바꾸지 않습니다.

| 대상 | 로컬 tag | 이미지 ID |
|---|---|---|
| API·dispatcher | `codex/storeos-plan76-api:20261105-redeploy1` | `sha256:b92dcfbfa48474af3fe3cdcb2507028b809b3274826a77b5146283d42803be26` |
| 별도 인입 | `codex/storeos-plan76-ingest:20261105-redeploy1` | `sha256:f5acd06ec8bf4fbdf752a0a5d5f100d101fdcad591a69e1bb66c9ab9332acf69` |

둘 다 amd64로 빌드했고 네트워크를 차단한 이미지 내부에서 실행 해시를 직접 구했습니다. 둘의 실행 해시는 현재 코드와 같은 `sha256:7b99800abce7acadbf4a07777d0dbe3aea1ea88297889dc4f6fe5044f30c1bee`입니다. [이미지 대조](evidence/images.json)를 봅니다. Registry push는 하지 않았으며 이전 DB 수정 이미지·manifest와 섞지 않습니다.

[로컬 검사 환경](evidence/check-environment-versions.json)은 Python 3.13.12, [API 이미지](evidence/image-versions.json)는 Python 3.12.13입니다. 둘의 LangGraph 1.2.11·LangChain 1.3.15·Deep Agents 0.7.5·psycopg 3.3.4는 같습니다. 별도 인입 이미지는 Python 3.12.16·psycopg 3.3.8이며 API/Agent와 같은 SDK 환경으로 합산하지 않습니다.

## 실제 배포 전에 남은 조건

새 오프라인 점검기 `scripts/checks/check_plan76_redeployment.py --require-ready`는 준비가 부족하면 exit 2를 반환합니다. 키 값·DSN·검증 오류의 원문을 출력하지 않습니다. [현재 점검 결과](evidence/preflight.json)는 다음 조건을 미충족으로 판정했습니다.

- 독립 노무 검토 서명과 신뢰할 공개키 설정
- 새 시험 project·billing·비용/접촉 승인 참조와 인증 프로젝트 연결
- 가입 전용 DSN의 실제 Secret 설정
- 현재 실행 해시에 맞는 runtime artifact manifest와 필수 capability 준비
- 실제 migration·runtime adapter·인증 검증

서명 자료가 아직 없다는 사용자의 이전 답변을 유지합니다. [검토 요청 안내](README_lab01_review.md)와 [전달용 ZIP](lab01-review-request.zip)을 준비했습니다. 검토 대상 14개 파일의 해시를 고정했으며 승인 JSON·개인키·검토 완료 commit을 만들지 않았습니다. 합성 서명이나 임의 adapter로 운영 검사를 통과시키지 않았습니다.

이전 2시간·$5 시험 프로젝트는 2026-11-05 14:49:58 KST에 결제를 해제하고 삭제 요청으로 종료했습니다. Terraform destroy는 네트워크 producer 사용 중 오류로 완전 성공하지 않았고 최종 영구 삭제는 미확인입니다. 그 프로젝트·state·종료된 시험 시간을 재사용하거나 초기화하지 않습니다. 이번 후속 작업에서 새 GCP 자원·Dedicated·Cloud API 배포·Secret·유료 모델 호출·Git 커밋/푸시는 **0회**입니다. 기존 무료 P0도 변경하지 않았습니다.

서명과 새 대상 설정을 준비한 뒤 실제 Cloud의 migration·tenant 격리·인증·Storage·API와 Dedicated를 순서대로 검증해야 합니다. 그 다음 배포된 Agent의 대표 업무를 실행해 실제 trace 수신·도구 인자/결과·저장·사용자 화면을 대조해야 합니다. 이번에는 Agent 판단·실모델 호출 경로를 변경하거나 새로 실행하지 않았으므로 신규 Agent trace ID가 없습니다. 운영 모니터링 담당·조회·경보 수신, P7과 PLAN71 잔여도 미인수입니다.
