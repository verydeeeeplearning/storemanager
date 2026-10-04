"""PLAN68 M1 로컬 시연 전용 고정 응답 모델 Gateway.

## 이 Gateway가 증명하지 않는 것

이 Gateway는 실제 모델을 호출하지 않는다. 요청에 서버가 넣은 선택지(대상 매장, 근거 사실,
예상 결과)만 골라 정해진 구조화 출력을 돌려준다. 따라서 이 Gateway로 만든 초안은 배선과
저장 계약이 동작한다는 증거이며, 모델 품질, 공급자 연결, 고객 데이터, 배포 상태의 증거가
아니다. 이 구분을 잃지 않도록 생성할 때와 호출할 때마다 경고 로그를 남기고, 화면에 보이는
업무 요약 문장 앞에 '고정 모델 시연:'을 붙인다.

## 운영 차단

`APP_ENV=prod`이면 생성 시점에 `ManagerDemoInProduction`을 발생시킨다. 호출 시점에 막으면
프로세스는 이미 고정 모델로 기동한 뒤이기 때문이다. 또한 이 파일은 `deploy/api/Dockerfile`의
COPY 허용 목록에 없으므로 배포 이미지에 포함되지 않는다. 두 조건은
`test/unit/test_manager_demo_guard.py`가 고정한다.

🔒 `test/`의 `FixedModelGateway`를 import하지 않는다. `scripts/`가 시험 코드에 의존하면
   시험을 바꾸는 것만으로 시연 동작이 달라진다.
"""

from __future__ import annotations

import json
import logging
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from uuid import uuid4

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

# E402: 위 `sys.path` 삽입 뒤에 와야 한다. 이 스크립트는 레포 루트 밖에서도 실행된다.
from src.domain.interfaces.ports import (  # noqa: E402
    ModelDecision,
    ModelResult,
    ModelToolCall,
)
from src.infrastructure.app_env import is_prod  # noqa: E402

_log = logging.getLogger("storeos.manager_demo")

DEMO_BUSINESS_DATE = "2026-07-14"
"""고정 Gateway가 고르는 영업일. 시드(`seed_manager_demo.py`)가 이 날짜의 마진 원천을 넣는다.

시연 시드(`seed_franchise_demo.py`)는 오늘과 최근 7일을 쓰므로 이 날짜와 겹치지 않는다.
"""

DEMO_SUMMARY_PREFIX = "고정 모델 시연:"

FIXED_MODEL_NOTICE = (
    "고정 모델 응답이다. 서버가 넣은 선택지만 고르므로 모델 품질이나 공급자 연결의 증거가 아니다."
)


class ManagerDemoInProduction(RuntimeError):
    """운영 환경에서 로컬 시연 도구를 조립하려 했다."""


class UnsupportedDemoRequest(RuntimeError):
    """고정 Gateway가 응답을 정해 두지 않은 요청이다(매니저 해석·계획 외)."""


def refuse_in_production(env: Mapping[str, str] | None = None) -> None:
    if is_prod(env):
        raise ManagerDemoInProduction(
            "PLAN68 manager demo tools are development-only and must never assemble in prod"
        )


class ManagerDemoGateway:
    """`ModelGatewayPort` 형태의 고정 응답 Gateway. 매니저 해석과 계획 2단계만 답한다."""

    def __init__(self, env: Mapping[str, str] | None = None) -> None:
        refuse_in_production(env)
        self.stages: list[str] = []
        _log.warning("manager demo gateway assembled: %s", FIXED_MODEL_NOTICE)

    def complete(self, request: Any, policy: Any, budget: Any) -> ModelResult:
        schema = request.tool_schemas[-1]["function"]["name"]
        payload = json.loads(request.raw_payload["messages"][-1]["content"])
        if schema == "ManagerInterpretationOutput":
            stage, arguments = "interpret", self._interpretation(payload)
        elif schema == "ManagerNextActionOutput":
            stage, arguments = "plan", self._next_action(payload)
        else:
            raise UnsupportedDemoRequest(f"manager demo gateway has no answer for {schema}")
        self.stages.append(stage)
        _log.warning("manager demo gateway answered %s: %s", stage, FIXED_MODEL_NOTICE)
        return ModelResult(
            request_id=request.request_id,
            decision=ModelDecision.EXECUTE,
            output_ref="",
            tool_calls=(ModelToolCall(name=schema, arguments=arguments, call_id=str(uuid4())),),
        )

    def classify(self, request: Any, policy: Any, budget: Any) -> ModelResult:
        raise UnsupportedDemoRequest("manager demo gateway does not classify")

    def embed(self, request: Any, policy: Any, budget: Any) -> Any:
        raise UnsupportedDemoRequest("manager demo gateway does not embed")

    @staticmethod
    def _interpretation(payload: Mapping[str, Any]) -> dict[str, Any]:
        # 대상은 서버가 이 요청에 넣은 첫 번째 매장 선택지다. 대화가 매장 1곳만 담으면 그 매장이다.
        store_ref = payload["target_options"][0]["option_ref"]
        task = {
            "kind": "task",
            "workload": "margin",
            "work_summary": f"{DEMO_SUMMARY_PREFIX} 상품별 마진을 확인합니다.",
            "target_tokens": [store_ref],
            "ambiguity_codes": [],
            "due_at": None,
            "business_date": DEMO_BUSINESS_DATE,
        }
        return {"items": [task]}

    @staticmethod
    def _next_action(payload: Mapping[str, Any]) -> dict[str, Any]:
        # 근거는 서버가 준 마지막 사실(작업 증거)이고, 결과는 서버가 준 첫 예상 결과다.
        return {
            "action_kind": "propose_action",
            "basis_refs": [payload["facts"][-1]["ref"]],
            "tool_name": None,
            "arguments": {},
            "expected_result_ref": payload["expected_results"][0],
            "reason_code": "review_needed",
            "confidence_basis": "observed",
            "missing_inputs": [],
            "wait_condition": None,
            "next_check_at": None,
        }
