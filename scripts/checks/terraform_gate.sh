#!/usr/bin/env bash
# Terraform 선언의 로컬 게이트 (PLAN_62 Phase 1).
#
# 🔴 pytest 는 Terraform 의 의미를 모른다. `test/unit/deploy/test_terraform_layout.py` 는
#    파일 구조와 금지 패턴만 본다. 선언이 실제로 성립하는지는 이 스크립트가 판단한다.
#    둘을 같은 것으로 취급하면 초록이 곧 정합이라고 믿게 된다.
#
# 🔒 이 스크립트는 **자원을 만들지 않는다.** `-backend=false` 로 초기화하므로 원격 state 에
#    접속하지 않고 GCP 자격증명도 필요 없다. `plan`·`apply` 는 여기 없다. GCP 접촉은
#    사용자 결정으로 보류돼 있다(D62-12).
#
# ⚠️ CI 에는 아직 등재하지 않는다. credit 비용으로 CI 를 멈춘 상태라(D62-10) 지금 넣으면
#    돌지 않는 게이트가 하나 더 생길 뿐이다. 재개 시점에 `backend-tests.yml` 에 넣는다.
#
# 사용:
#   bash scripts/checks/terraform_gate.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TF_ROOT="${ROOT}/infra/terraform"
ENV_DIR="${TF_ROOT}/envs/prod"

if ! command -v terraform >/dev/null 2>&1; then
  echo "terraform 이 설치돼 있지 않다. https://developer.hashicorp.com/terraform/install" >&2
  exit 127
fi

echo "== terraform version =="
terraform -version | head -1

echo "== fmt (전체 트리) =="
terraform -chdir="${TF_ROOT}" fmt -check -recursive

echo "== init (backend 없이) =="
terraform -chdir="${ENV_DIR}" init -backend=false -input=false -no-color >/dev/null

echo "== validate (환경) =="
terraform -chdir="${ENV_DIR}" validate -no-color

# 모듈은 환경에서 아직 호출되지 않는 것이 있다(각자의 Phase 가 소유한다). 호출되지 않은
# 모듈은 환경 validate 가 보지 않으므로 따로 검사한다. 이 구멍을 안 막으면 모듈이 깨진 채로
# 몇 Phase 를 지나갈 수 있다.
echo "== validate (모듈 개별) =="
for module in "${TF_ROOT}"/modules/*/; do
  name="$(basename "${module}")"
  terraform -chdir="${module}" init -backend=false -input=false -no-color >/dev/null
  terraform -chdir="${module}" validate -no-color >/dev/null
  echo "  ok: ${name}"
done

echo "== 통과 =="
