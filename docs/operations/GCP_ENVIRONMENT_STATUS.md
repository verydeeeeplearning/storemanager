# GCP 운영 환경 상태

기준일: 2026-11-06

2026-11-06 사용자가 현재 GCP 실행 자원을 제거하도록 지시했습니다. [최신 정리 결과](../release/plan76/p6-nonlabor/REPORT_gcp_cleanup_20261106.md)를 봅니다. 11월 5일에 만든 후속 노무 제외 시험 프로젝트 `storeos-p76n-261105-70fc55`는 11월 6일 00:45 KST에 결제 해제·삭제 요청이 끝났으며, 사용자 요청 뒤에도 `billingEnabled=false`·`DELETE_REQUESTED`를 확인했습니다. 영구 삭제는 미확인입니다. 실제 migration Job은 성공했으나 공개 API·Dedicated·Agent 운영 인수는 완료하지 않았습니다. 새 Cloud 생성·배포는 중단했습니다.

현재 로그인 계정의 별도 `acp-demo-2026`에서 남아 있던 Cloud Run `acp-dev-worker`, `acp-dev-gateway`, `acp-dev-console`, `acp-dev-identity`를 암호화 설정 백업 뒤 삭제했고, 매일 04:00 KST의 `acp-dev-reseed` 예약을 PAUSED로 바꿨습니다. 이 프로젝트와 `aci-sandbox-260910-c77e`의 서비스·실행 VM·실행 SQL·Job 실행·worker pool·활성 예약이 없음을 조회했습니다. 중지 상태의 `aci-sandbox-vm`, `acp-dev-db`와 저장 데이터는 유지했습니다. API가 비활성화된 프로젝트는 API를 켜서 검사하지 않았으며, 모든 저장 자원 삭제나 청구액 0을 뜻하지 않습니다. 아래는 이전 시험과 계정 정리의 이력입니다.

2026-11-05 사용자가 2시간·$5 새 서울 시험 생성·검증·정리를 승인했습니다. 새 프로젝트 `storeos-p76-stg-261105-7abde5`만 예외로 생성했습니다. 시험 DB·Job·Registry·Secret·백업·버킷의 잔여 0과 결제 해제, 프로젝트 `DELETE_REQUESTED`를 확인했습니다. Terraform destroy는 서비스 네트워크 연결 사용 중(code 9)으로 실패했으므로 내부 네트워크/프로젝트 영구 삭제는 미확인입니다. [실제 시험 기록](../release/plan76/p6-cloud/REPORT_trial_20261105.md)의 종료 상태를 먼저 확인합니다. 영구 운영 대상은 여전히 지정하지 않았습니다. 아래 이전 프로젝트 기록은 이번 시험과 별개이며 그 프로젝트를 다시 조회·복구하지 않았습니다.

이전 고객 환경은 결제 연결을 해제한 뒤 프로젝트 전체 삭제를 요청했습니다. 조회한 상태는 `DELETE_REQUESTED`와 `billingEnabled: false`입니다. DB·VM·디스크·저장소·이미지·서비스가 프로젝트 삭제 범위에 포함됩니다. 영구 삭제에는 Google의 복구 유예 기간이 적용됩니다.

현재 마이파이소의 새 GCP 운영 프로젝트는 지정하지 않았습니다. GitHub `production` 환경의 이전 프로젝트 변수를 제거했고, 인프라 정기 점검 워크플로를 비활성화했습니다. 공통 애플리케이션, 프랜차이즈 데모, 컨테이너와 Terraform 모듈은 유지합니다.

새 운영 환경을 만들 때는 승인된 프로젝트와 결제·도메인·인증·저장소를 먼저 정합니다. 운영 도구는 `GCP_PROJECT_ID`를 명시해야 실행됩니다. `terraform.tfvars.example`을 로컬 `terraform.tfvars`로 복사해 새 환경의 식별자를 입력하고, `terraform init -backend-config=...`로 승인된 상태 버킷을 지정합니다. 이전 프로젝트나 계정의 값을 복사하지 않습니다. 공통 배포 절차는 [Agent 운영 배포 지침](AGENT_RUNTIME_PRODUCTION_ROLLOUT.md)을 따릅니다.

이번 정리는 현재 파일과 전용 브랜치에 적용합니다. 공통 기능이 함께 들어 있는 과거 Git 커밋은 재작성하지 않습니다. 과거 문서와 Git 상태 기록의 종료 고객 식별정보와 제거된 문서 참조는 중립 표기로 바꿨으며, 그 기록을 현재 운영 환경의 검증 근거로 사용하지 않습니다. Git 상태 기록의 변경 전후 해시는 해당 기준선 파일에 구분해 남겼습니다.

삭제한 프로젝트 ID는 재사용할 수 없으므로 새 환경에는 새 ID를 정합니다([[gcp-project-id-is-burned-on-delete]]).
