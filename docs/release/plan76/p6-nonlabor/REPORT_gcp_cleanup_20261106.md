# GCP 실행 자원 정리

기준일: 2026-11-06 · 사용자 요청: 현재 GCP에서 실행되는 자원 제거

## 실행 결과

현재 로그인 계정의 활성 프로젝트를 조회했습니다. 새 Store OS 시험 프로젝트는 이미 00:45 KST에 자동 결제 해제·삭제 요청이 끝났습니다. 사용자 요청 뒤에도 `storeos-p76n-261105-70fc55`의 `billingEnabled=false`와 `DELETE_REQUESTED`를 재확인했습니다. 영구 삭제 완료는 확인하지 않았습니다. 새 생성·배포 작업은 중단했습니다.

별도 `acp-demo-2026`에 남은 Cloud Run 4개는 서비스 설정·IAM을 암호화 백업한 뒤 순서대로 삭제했습니다. 각 삭제 작업의 완료와 후속 목록 0개를 확인했습니다.

| 대상 | 결과 |
|---|---|
| `acp-dev-worker` | 삭제 완료 |
| `acp-dev-gateway` | 삭제 완료 |
| `acp-dev-console` | 삭제 완료 |
| `acp-dev-identity` | 삭제 완료 |
| `acp-dev-reseed` 예약 | PAUSED 재조회 확인. 매일 04:00 KST 자동 실행 중지 |

서비스 삭제는 모든 revision과 트래픽 제공을 제거하는 [Cloud Run의 공식 삭제 동작](https://docs.cloud.google.com/run/docs/reference/rest/v2/projects.locations.services/delete)을 사용했습니다. 서비스 이름과 현재 etag를 함께 대조했습니다. SQL·VM·프로젝트 전체를 추가 삭제하지 않았습니다.

## 재조회와 남은 자원

08:34 KST 재조회 기준으로 `acp-demo-2026`, `aci-sandbox-260910-c77e`의 Cloud Run 서비스와 실행 VM·SQL은 0개입니다. 43개 지역씩 Job·worker pool·예약을 조회한 258개 결과와 Job 실행 이력 209개를 확인했습니다. 조회 가능한 지역에서 진행 중인 Job, worker pool, 활성 예약이 없었습니다. 지원하지 않거나 조회를 거절한 지역 응답은 원본에 구분해 남겼습니다.

`aci-sandbox-vm`은 `TERMINATED`, `acp-dev-db`는 `activationPolicy=NEVER`였습니다. 이 중지 자원과 데이터·디스크·저장소는 보존했습니다. SQL API의 `state=RUNNABLE` 표시만으로 서버가 켜져 있다고 판단하지 않았습니다. API가 꺼진 다른 프로젝트의 API를 새로 활성화하지 않았습니다. 따라서 모든 GCP 제품의 모든 자산이 삭제됐거나 청구액이 0이라는 보고가 아닙니다.

[최종 재조회](evidence/gcp-cleanup-closeout.json), [서비스 삭제 기록](evidence/gcp-services-cleanup.json), [예약 중지](evidence/gcp-scheduler-paused.json), [시험 프로젝트 상태](evidence/user-cleanup-trial-state.json)를 봅니다.

## 복원 자료

서비스 4개와 예약 1개의 원본 설정은 로컬 `tmp/gcp-cleanup-20261106/encrypted-backups/`에 암호화해 보관했습니다. [Windows DPAPI CurrentUser](https://learn.microsoft.com/en-us/dotnet/api/system.security.cryptography.protecteddata.protect)는 같은 Windows 사용자로 복호화하도록 보호합니다. 저장 전 암호화·복호화 대조와 파일 바이트 검사를 수행했습니다. 설정의 비밀 값은 평문 문서·채팅·저장소에 복사하지 않았습니다. 암호화 백업은 Git에 포함하지 않습니다.

새 모델 실행, LangSmith P0 변경, Git 커밋·푸시는 하지 않았습니다. 로컬 Docker 엔진과 검증 이미지는 유지했습니다.
