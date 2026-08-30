"""대화 표면의 **조립** — 분류기와 문장 작성기가 실제로 꽂히는가 (PLAN_60 P5.1).

## 🔴 왜 이 파일이 따로 있나

같은 날(2026-08-29) 인접한 자리에서 정확히 이 병에 당했다: 호출부가 옳고 빌더도 옳은데
값이 **조용히 버려졌다**(`build_model_gateway(budget_ledger=…)`). 소스를 읽는 센서는
그때도 초록이었다 — 결함이 호출부 반대편에 있었기 때문이다
([[wiring-exists-vs-wiring-runs]] 세 번째 형태).

그래서 여기서는 **런타임으로** 묻는다: 서비스가 유스케이스에 넘긴 `phrasing` 이 실제로
있는가. 없으면 답변 문장은 영원히 결정론적이고, 그 증상은 오류가 아니라 *"문장이
딱딱하다"* 뿐이라 아무도 말하지 않는다.

## 🔒 대역은 문맥 빌더까지만

DB 는 건드리지 않는다 — 조립의 갈래가 관심사이고, 그것은 리더 앞에서 갈린다.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from src.domain.entities.assistant import AnswerKind, QueryAnswer, QueryScope
from src.infrastructure.api.assistant import AssistantService, ConversationBody
from src.infrastructure.assistant.keyword_classifier import KeywordIntentClassifier
from src.infrastructure.assistant.model_classifier import ModelIntentClassifier
from src.infrastructure.assistant.model_phrasing import ModelAnswerPhraser
from test.builders import make_identity, make_policy

_TENANT = "11111111-1111-1111-1111-111111111111"
_ACTOR = "22222222-2222-4222-8222-222222222222"


class _Identity:
    tenant_id = _TENANT
    actor_id = _ACTOR
    role = "owner"
    store_id = None


def _context(*_args: Any, **_kwargs: Any) -> tuple[Any, Any, Any, Any]:
    from src.domain.interfaces.ports import TokenBudget

    return (
        object(),
        replace(make_policy(), tenant_id=_TENANT),
        TokenBudget(max_input_tokens=8000, max_output_tokens=512, max_cost_krw=50),
        replace(make_identity(), tenant_id=_TENANT),
    )


def _service(model_context: Any) -> AssistantService:
    def _no_db() -> Any:  # pragma: no cover - 이 파일은 DB 를 건드리지 않는다
        raise AssertionError("조립 테스트가 DB 를 열었다")

    return AssistantService(_no_db, model_context=model_context)


def test_without_a_context_builder_both_ports_degrade() -> None:
    """🔒 키가 없는 환경(로컬·CI)에서도 표면은 **답을 한다**."""
    classifier, phrasing = _service(None)._model_ports(_Identity(), "assistant:test")
    assert isinstance(classifier, KeywordIntentClassifier)
    assert phrasing is None, "모델이 없는데 문장 작성기가 붙었다"


def test_a_none_context_degrades_both_ports() -> None:
    """빌더가 `None` 을 돌려주는 것은 **실패가 아니다**(정책 미설정·키 없음)."""
    classifier, phrasing = _service(lambda **_: None)._model_ports(_Identity(), "assistant:test")
    assert isinstance(classifier, KeywordIntentClassifier)
    assert phrasing is None


def test_a_raising_builder_degrades_both_ports() -> None:
    """🔒 조립 실패가 표면을 죽이면 안 된다."""

    def _boom(**_: Any) -> Any:
        raise RuntimeError("정책 조회 실패")

    classifier, phrasing = _service(_boom)._model_ports(_Identity(), "assistant:test")
    assert isinstance(classifier, KeywordIntentClassifier)
    assert phrasing is None


def test_a_live_context_builds_both_ports() -> None:
    """🚨 **본문** — 문맥이 서면 분류기와 **문장 작성기가 둘 다** 선다."""
    classifier, phrasing = _service(_context)._model_ports(_Identity(), "assistant:test")
    assert isinstance(classifier, ModelIntentClassifier)
    assert isinstance(phrasing, ModelAnswerPhraser), (
        "문장 작성기가 조립되지 않았다 — 답변은 영원히 결정론적이고 그 사실은 조용하다"
    )


def test_the_two_ports_share_one_model_context() -> None:
    """🔒 문맥을 두 번 만들면 테넌트 정책을 두 번 읽고 **신원이 갈린다**.

    감사에서 한 질문이 두 run 으로 보이고, 예산 원장도 서로 다른 run 으로 센다.
    """
    calls: list[str] = []

    def _counting(**kwargs: Any) -> Any:
        calls.append(str(kwargs.get("request_scope")))
        return _context()

    _service(_counting)._model_ports(_Identity(), "assistant:test")
    assert calls == ["assistant:test"], f"문맥 조립이 {len(calls)}회다 — 한 번이어야 한다"


def test_the_phraser_actually_reaches_the_use_case(monkeypatch: Any) -> None:
    """🚨 **본문 ②** — 조립된 작성기가 유스케이스까지 **간다**.

    ⚠️ 위 테스트는 *"작성기가 만들어졌다"* 까지만 본다. 만들어 놓고 안 넘기면 그것도
       초록이다 — 인접한 자리에서 실제로 그런 결함이 있었다.
    """
    captured: dict[str, Any] = {}

    class _Recorder:
        def __init__(self, **kwargs: Any) -> None:
            captured.update(kwargs)

        def execute(self, **_: Any) -> QueryAnswer:
            return QueryAnswer(kind=AnswerKind.UNKNOWN, text="확인이 어려워요.")

    class _Reader:
        def __init__(self, *_args: Any) -> None: ...

        def resolve_scope(self) -> QueryScope:
            return QueryScope(tenant_id=_TENANT, store_ids=())

    import src.infrastructure.api.assistant as module

    monkeypatch.setattr(module, "AnswerStoreQueryUseCase", _Recorder)
    monkeypatch.setattr(module, "PostgresStoreQueryReader", _Reader)

    _service(_context).answer(_Identity(), ConversationBody(message="칠곡점 남는 게 얼마예요"))

    assert isinstance(captured.get("phrasing"), ModelAnswerPhraser), (
        f"유스케이스가 받은 phrasing 이 {captured.get('phrasing')!r} 다 — "
        "만들어 놓고 안 넘기면 답변은 영원히 결정론적이다"
    )
