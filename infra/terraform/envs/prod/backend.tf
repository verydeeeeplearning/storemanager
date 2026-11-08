# state 는 원격 버킷에 둔다.
#
# 로컬 state 는 두 가지로 나쁘다. 첫째, 기계 하나가 죽으면 인프라의 현재 상태를 잃는다.
# 둘째, 실수로 커밋되면 시크릿이 함께 들어간다. Terraform state 는 리소스의 현재 값을
# 평문으로 담기 때문이다.
#
# 이 레포는 두 번째 사고를 이미 한 번 겪었다(.env.bak.20260815). 그래서
# test/unit/deploy/test_terraform_layout.py 가 state 추적 여부를 git ls-files 로 실판정한다.
#
# 버킷 자체는 Terraform 이 만들지 않는다. state 를 담을 곳을 state 로 관리하면 순환이 된다.
# 생성은 PLAN_62 Phase 1 의 수동 절차이고, 지금은 사용자 결정(D62-12)으로 보류돼 있다.
terraform {
  backend "gcs" {
    # Supply bucket explicitly with terraform init -backend-config=...
    prefix = "envs/prod"
  }
}
