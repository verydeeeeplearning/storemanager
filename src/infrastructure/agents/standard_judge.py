"""기준에 비추어 판정하는 **실 모델 어댑터** (PLAN_61 Phase 9.4).

`judge_against_standard` 는 `JudgeModel` 을 주입받는다. 그 구현이 production 에 **0건**
이어서(2026-08-31 실측) 판정 경로 전체가 테스트에서만 돌았다 — 이 파일이 그 자리다.

## 🥇 인용은 **서버가 매긴 번호**로만 한다

모델에게 근거를 *"적어 내라"* 고 하면 그 자리가 곧 지어낼 수 있는 자리다. 그래서 서버가
쓸 수 있는 근거를 열거해 번호를 매기고 모델은 **번호만** 고른다. 없는 번호는 거부다 —
가장 가까운 것으로 접으면 지어낸 인용이 통과한다.

🔒 그렇다고 `verify_groundings` 를 지우지 않는다. 여기서 구조적으로 막는 것은 **이
어댑터**뿐이고, 판정자는 앞으로 늘어난다([[sensor-fires-boundary-may-be-wrong]]).

## ⚠️ 단정 규율은 **내려 적되 기록한다**

M1 근거로 `PASS` 가 오면 `JudgeResult` 생성자가 `InvalidValue` 를 낸다. 그것을 그대로
흘리면 모델 응답 한 번이 그 매장의 선언 run 전체를 죽인다. 조용히 지우면 모델이 규율을
어긴 사실이 사라진다. 그래서 `status` 를 내리고 **이유에 남긴다.**

## 🔴 문서 근거는 여기서 못 쓴다

`Grounding(DOCUMENT)` 은 sha256 발췌 해시가 필수인데 `AdmittedGrounds.documents` 는
`doc_id -> 쪽 수` 뿐이다. 해시를 지어내면 *"해시가 있다"* 가 **비교할 수 없는 값**이 된다.
지금은 `PostgresGroundingRepository` 가 `documents={}` 로 fail-closed 하므로 그 분기가 돌지
않지만, 도는 날 **조용히 무시하지 않고 죽는다** — 무시하면 문서를 가진 고객의 M3 근거가
판정에서 사라지는데 화면은 정상이다([[readers-without-a-writer]]).
"""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Any, cast, get_args

from src.application.use_cases.judge_against_standard import JudgeAsk, JudgeDecision, JudgeModel
from src.domain.entities.grounding import Grounding, GroundingKind
from src.domain.entities.judge_result import JudgeStatus
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import ModelDecision
from src.domain.services.grounding_scope import AdmittedGrounds
from src.infrastructure.agents.model_seam import build_agent_model_request

if TYPE_CHECKING:
    from src.domain.interfaces.ports import ModelGatewayPort, RunContext, TokenBudget

__all__ = ["PROMPT_REF", "build_standard_judge_model"]

PROMPT_REF = "prompt:standard_judge:v1"
"""프롬프트 버전. 🔒 문구를 고치면 **올린다** — 판정 회귀를 되짚을 유일한 손잡이다."""

_JSON = re.compile(r"\{.*\}", re.DOTALL)

_STATUSES: frozenset[str] = frozenset(get_args(JudgeStatus))
"""🔒 허용 값은 도메인에서 **파생**한다 — 손으로 적으면 둘이 갈린다."""

_DEFAULT_SIGNAL = "평소와 다른데 맞나요?"
"""M1 이 낼 수 있는 것은 확인 요청까지다 — 모델이 안 적었을 때의 자리를 비워 두지 않는다."""


def build_standard_judge_model(
    *, ctx: RunContext, gateway: ModelGatewayPort, budget: TokenBudget
) -> JudgeModel:
    """`JudgeAsk -> JudgeDecision`. 🔒 예산은 **이 run 의 것**을 받는다.

    ⚠️ 여기서 상수 예산을 쓰면 분류용 상한이 문장 생성을 자르고, 결과는 오류가 아니라
    **빈 문자열**이라 조용하다([[max-tokens-is-not-answer-length]]).
    """

    def judge(ask: JudgeAsk) -> JudgeDecision:
        citable = _citable(ask.admitted)
        may_assert = any(g.maturity.may_assert_a_verdict() for g in citable)
        text = _ask_model(
            gateway,
            ctx=ctx,
            budget=budget,
            prompt=_prompt(ask, citable, may_assert=may_assert),
            item_id=ask.item_id,
        )
        parsed = _parse(text)
        groundings = _resolve_citations(parsed.get("cites"), citable)
        rationale = str(parsed.get("rationale") or "").strip()
        if not rationale:
            raise InvalidValue(
                "판정에 이유가 없다 — 근거를 대고도 이유를 안 적으면 사람이 못 읽는다"
            )
        status = _status(parsed.get("status"))
        signal = str(parsed.get("signal") or "").strip() or None
        # 🔴 **인용한 근거로 다시 센다.** 프롬프트의 `may_assert` 는 *"물어봐도 되는가"* 이고
        #    여기 필요한 것은 *"이 판정이 성립하는가"* 다. 둘은 갈린다 — 확인된 근거가
        #    있어도 모델이 관측만 인용하면 `JudgeResult` 는 **M1 로 계산**한다. 그때
        #    citable 기준으로 status 를 통과시키면 생성자가 raise 하고, 그 예외가 엔진의
        #    judge 노드를 죽여 **그 매장의 선언 run 전체**가 실패한다.
        cited_may_assert = any(g.maturity.may_assert_a_verdict() for g in groundings)
        if status is not None and not cited_may_assert:
            # 🔴 내려 적되 **남긴다.** 조용히 지우면 규율을 어긴 사실이 사라진다.
            rationale = (
                f"{rationale} (모델이 {status} 로 단정하려 했으나 근거가 확인 전이라 내려 적었다)"
            )
            status = None
            # 🔒 자리를 비워 두지 않는다 — M1 의 **제품 산출물이 확인 요청**이다. 단정을
            #    지우고 그 자리를 비우면 점주 화면에 아무것도 안 뜬다.
            signal = signal or _DEFAULT_SIGNAL
        elif status is None and cited_may_assert:
            # ⚠️ M2 이상은 **단정해야** 한다(`JudgeResult` 가 그것을 요구한다). 신호로
            #    접으면 확인된 기준이 영원히 확인 요청만 낸다.
            raise InvalidValue(
                "확인된 근거를 인용하고도 판정을 내지 않았다 — 확인 요청으로 접지 않는다"
            )
        elif status is None and signal is None:
            # ⚠️ 여기는 다르다. 단정도 신호도 없으면 **형식을 안 지킨 것**이고, 그것을
            #    기본 문장으로 메우면 모델이 답을 안 한 사실이 사라진다.
            raise InvalidValue(
                "모델이 판정도 확인 요청도 내지 않았다 — 빈 답을 기본 문장으로 메우지 않는다"
            )
        return JudgeDecision(
            rationale=rationale,
            confidence=_confidence(parsed.get("confidence")),
            groundings=groundings,
            status=status,
            signal=signal if status is None else None,
        )

    return judge


def _citable(admitted: AdmittedGrounds) -> tuple[Grounding, ...]:
    """모델이 **번호로 고를 수 있는** 근거 전부. 순서가 곧 번호다(1-based)."""
    if admitted.documents:
        raise InvalidValue(
            "문서 근거는 이 판정자가 인용할 수 없다 — 발췌 해시가 없으면 "
            "'해시가 있다' 가 비교할 수 없는 값이 된다(document grounding unsupported here). "
            "문서 span 을 실어 주는 경로가 생기면 그때 이 분기를 연다"
        )
    grounds = list(admitted.observations) + list(admitted.confirmations)
    grounds += [
        Grounding(kind=GroundingKind.DEFAULT, default_source=source)
        for source in sorted(admitted.default_sources)
    ]
    if not grounds:
        raise InvalidValue("쓸 수 있는 근거가 하나도 없다 — 판정하지 않는다")
    return tuple(grounds)


def _prompt(ask: JudgeAsk, citable: tuple[Grounding, ...], *, may_assert: bool) -> str:
    """🔒 근거를 **번호와 함께** 준다. 모델은 그 번호 밖을 가리킬 수단이 없다."""
    lines = [
        "당신은 매장 운영 점검 판정자입니다. 아래 '쓸 수 있는 근거' 안에서만 판단하십시오.",
        "",
        f"## 점검 항목\n{ask.item_id}",
        "",
        "## 쓸 수 있는 근거 (번호로만 인용)",
    ]
    lines += [f"{index}. {_describe(ground)}" for index, ground in enumerate(citable, start=1)]
    lines += [
        "",
        f"## 관측\n{json.dumps(dict(ask.observation.signals), ensure_ascii=False)}",
        "",
        "## 답변 형식 (JSON 만, 다른 말 금지)",
    ]
    if may_assert:
        lines.append(
            '{"cites": [번호…], "status": "PASS" 또는 "FAIL", "rationale": "...", '
            '"confidence": 0~1}'
        )
    else:
        lines += [
            '{"cites": [번호…], "signal": "확인을 요청하는 한 문장", "rationale": "...", '
            '"confidence": 0~1}',
            "🔴 근거가 아직 사람 확인 전이므로 **단정하지 마십시오.** PASS/FAIL 을 쓰지 말고,",
            "   '평소와 다른데 맞나요?' 처럼 **확인을 요청**하십시오.",
        ]
    return "\n".join(lines)


def _describe(ground: Grounding) -> str:
    if ground.kind is GroundingKind.OBSERVED:
        return (
            f"[관측] 최근 {ground.observed_window_days}일 {ground.observed_n}건, "
            f"범위 {ground.observed_lo}~{ground.observed_hi} ({ground.observed_metric})"
        )
    if ground.kind is GroundingKind.CONFIRMED:
        return f"[확인됨] {ground.confirmed_by} 가 {ground.confirmed_at:%Y-%m-%d} 에 확인함"
    if ground.kind is GroundingKind.DEFAULT:
        return f"[임시 기준] 업종 기본값 {ground.default_source}"
    # 🔒 `_citable` 이 이미 막는다. 여기 오면 그 가드가 사라진 것이므로 조용히 지나가지 않는다.
    raise InvalidValue(f"설명할 수 없는 근거 종류다: {ground.kind!r}")


def _ask_model(
    gateway: ModelGatewayPort,
    *,
    ctx: RunContext,
    budget: TokenBudget,
    prompt: str,
    item_id: str,
) -> str:
    """🔒 조립은 `build_agent_model_request` 하나로 한다.

    privacy 판정을 여기서 다시 짓지 않는다 — 같은 데이터가 경로에 따라 다른 등급으로 나간다.
    """
    request = build_agent_model_request(
        ctx,
        purpose="manual_check",
        data_class="internal",
        prompt_ref=PROMPT_REF,
        raw_payload={"prompt": prompt},
        request_id=f"judge:{ctx.identity.run_id}:{item_id}",
    )
    result = gateway.complete(request, ctx.policy, budget)
    if result.decision is ModelDecision.BLOCK:
        # 🔴 차단을 판정으로 바꾸면 게이트웨이가 막은 것이 **PASS 로 새어 나간다.**
        raise InvalidValue(f"모델 호출이 차단됐다 — 판정하지 않는다 (blocked: {result.reason})")
    return (result.output_ref or "").strip()


def _parse(text: str) -> dict[str, Any]:
    """⚠️ 응답이 잘리면 **빈 문자열**이 온다 — 기본값으로 메우지 않는다."""
    match = _JSON.search(text)
    if match is None:
        raise InvalidValue(f"모델 응답에서 JSON 을 못 찾았다(잘렸을 수 있다): {text[:120]!r}")
    try:
        parsed = json.loads(match.group(0))
    except json.JSONDecodeError as exc:
        raise InvalidValue(f"모델 응답 JSON 이 깨졌다: {exc}") from None
    if not isinstance(parsed, dict):
        raise InvalidValue("모델 응답이 객체가 아니다")
    return parsed


def _resolve_citations(raw: Any, citable: tuple[Grounding, ...]) -> tuple[Grounding, ...]:
    """번호 → **서버가 준 그 근거 객체**. 🔒 접거나 건너뛰지 않는다."""
    if not isinstance(raw, list) or not raw:
        raise InvalidValue("모델이 근거 번호를 하나도 대지 않았다 — 결과로 채택하지 않는다")
    resolved: list[Grounding] = []
    for entry in raw:
        if isinstance(entry, bool) or not isinstance(entry, int):
            raise InvalidValue(f"근거 번호가 정수가 아니다: {entry!r}")
        if not 1 <= entry <= len(citable):
            raise InvalidValue(
                f"쓸 수 있는 근거 밖의 번호를 댔다: {entry} (1~{len(citable)}) — "
                "가까운 것으로 접지 않는다"
            )
        ground = citable[entry - 1]
        if ground not in resolved:
            resolved.append(ground)
    return tuple(resolved)


def _status(raw: Any) -> JudgeStatus | None:
    """🔒 반환 타입이 `JudgeStatus` 인 것이 요점이다 — `str` 로 두면 오타가 아래까지 간다."""
    if raw is None:
        return None
    value = str(raw).strip().upper()
    if value not in _STATUSES:
        # ⚠️ 모르는 값을 `None` 으로 접으면 *"단정 안 함"* 과 구별되지 않는다.
        raise InvalidValue(f"모르는 판정 값이다: {raw!r}")
    return cast("JudgeStatus", value)


def _confidence(raw: Any) -> float:
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise InvalidValue(f"confidence 가 숫자가 아니다: {raw!r}") from None
    if not 0.0 <= value <= 1.0:
        raise InvalidValue(f"confidence 는 0~1 이다: {value}")
    return value
