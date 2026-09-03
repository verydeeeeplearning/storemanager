"""확인 카드 API (PLAN_61 Phase 6.13).

🔴 **저작 화면이 아니다.** 저작(*"매뉴얼 전체를 편집"*)은 D-1 기획 대기이고, 이 표면은
*"이 한 문장 맞나요?"* ✓/✗/나중에 세 버튼이다. 정보구조 결정이 얕아 기획을 안 기다린다.

## 🔒 이 API 는 **권한을 발급한다**

✓ 하나가 그 항목의 성숙도를 M2 로 올리고, M2 부터 `BLOCK` 게이트가 강등되지 않는다(Q5).
그러니 여기 인가는 UX 가 아니라 보안 경계다 — 세 겹이 그것을 지킨다:

    ① 라우터   `_require_store` (직원은 자기 매장 밖으로 못 나간다)
    ② use case `CONFIRMING_ROLES` allowlist
    ③ RLS      `0103` 의 `WITH CHECK`

## ⚠️ 카드가 없는 것은 **정상 상태**다

전부 확인했거나 아직 아무것도 없다. 404 로 주면 화면이 오류를 그리고, 그것이
*"아직 물을 것이 없다"* 와 구별되지 않는다 — `{"card": null}` 로 200 을 준다.

## 🔴 카드와 **목록**을 함께 준다

목록이 없으면 두 가지가 화면에서 사라진다. ① 확인된 기준 — 그러면 *"임시"* 표시가 모든
줄에 붙어 장식이 되고 아무도 읽지 않는다(6.6 의 두 번째 단언이 그것을 막는다).
② 철회 — 잘못 누른 ✓ 를 되돌릴 자리가 제품에 없어진다.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any, NoReturn
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from psycopg import Connection
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.confirm_standard import (
    confirm_standard,
    decline_standard,
    withdraw_standard,
)
from src.application.use_cases.next_confirmation_card import standards_overview
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import WorkItemRef
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity
from src.infrastructure.api.authz import require_store_in_scope
from src.infrastructure.persistence.confirmation_candidates import (
    PostgresConfirmationCandidates,
)
from src.infrastructure.persistence.standard_confirmations import (
    PostgresStandardConfirmations,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_log = logging.getLogger("storeos.api.standards")

ConnFactory = Callable[[], Connection]
Clock = Callable[[], datetime]

#: 🔒 카드를 **보는** 사람은 쓰는 사람과 같다. 감사자에게 ✓ 버튼이 보이면 100% 실패하는
#: 버튼이 되고(`[[ui-capability-vs-backend-authority]]`), 직원에게 보이면 자기 영업을
#: 막는 기준을 세우는 길이 열린다.
_CARD_ROLES = frozenset({"owner", "hq_admin", "store_manager"})


class CardDecisionBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")
    template_id: UUID = Field(alias="templateId")
    template_version: int = Field(alias="templateVersion", ge=1)
    item_id: str = Field(alias="itemId", min_length=1, max_length=100)
    #: 🔒 철회 사유는 원문이 아니라 **정제 참조**다(PLAN_50) — 사유에 사람 이름이 온다.
    reason_ref: str | None = Field(default=None, alias="reasonRef", max_length=500)


class StandardCardService:
    """카드를 읽고, 결정을 남긴다. 도메인 규칙은 전부 안쪽이 소유한다.

    ## 🔴 어댑터에 **범위 걸린 연결**을 준다

    `GucTenantScope` 는 `set_config(..., is_local=true)` 라 **트랜잭션 로컬**이다. 그래서
    인가에서 한 번 걸어 두고 어댑터가 *새 연결*을 열면 그 연결에는 GUC 가 없고, RLS 는
    fail-closed 라 **0행**을 준다 — 화면에는 *"확인할 기준이 없습니다"* 로 보인다.
    권한 오류가 아니라 **정상 상태와 똑같은 문장**이라 아무도 결함으로 읽지 않는다
    ([[fakes-cannot-say-it-runs]] — 통합테스트가 service-role 로만 돌아 이 층이 미실행이었다).

    ⇒ 어댑터를 `__init__` 에서 만들지 않고 **요청마다** 범위 걸린 factory 로 만든다.

    ⚠️ 그 factory 는 연결이 아니라 **컨텍스트 매니저**를 돌려준다. 팩토리 결과를 변수에
    담는 순간 풀 전환에서 깨진다 — 풀 팩토리가 주는 것에는 `close()` 가 없다.
    """

    def __init__(self, conn_factory: ConnFactory, *, clock: Clock | None = None) -> None:
        self._connect = conn_factory
        self._clock = clock or (lambda: datetime.now(UTC))

    @staticmethod
    def _scope(identity: Any) -> GucTenantScope:
        return GucTenantScope(
            identity.tenant_id, actor_id=identity.actor_id, actor_role=identity.role
        )

    @contextmanager
    def _scoped_conn(self, identity: Any) -> Iterator[Connection]:
        """GUC 를 건 채로 연결을 빌려 준다.

        🔴 **팩토리 결과를 변수에 담아 손으로 닫으면 안 된다** — 팩토리는 풀의 컨텍스트
        매니저를 돌려줄 수 있고 그것에는 `close()` 가 없다(PLAN_51 Phase 2 ·
        `test_connection_factory_contract`). 그래서 여는 것도 닫는 것도 `with` 하나가 한다.
        """
        with self._connect() as conn:
            self._scope(identity).apply(conn)
            yield conn

    def _scoped(self, identity: Any) -> Callable[[], Any]:
        """어댑터가 `with` 로 열면 **이미 범위가 걸린** 연결이 나오는 factory.

        ⚠️ 반환 타입이 `Any` 인 것은 `composition._conn_factory` 와 같은 이유다 —
        돌려주는 것은 연결이 아니라 **컨텍스트 매니저**이고, 어댑터들은 그것을 `with` 로만
        쓴다. 어댑터 쪽 `ConnFactory = Callable[[], Connection]` 은 그 사실보다 좁다.
        """
        return lambda: self._scoped_conn(identity)

    def _authorize(self, identity: Any, store_id: str) -> None:
        if identity.role not in _CARD_ROLES:
            raise PermissionDenied("this role may not decide standards")
        with self._connect() as conn:
            self._scope(identity).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                # 🔒 JWT 의 `store_id` 를 믿지 않고 **멤버십**을 다시 본다.
                require_store_in_scope(cur, identity, store_id)

    def overview(self, identity: Any, store_id: str) -> dict[str, Any]:
        self._authorize(identity, store_id)
        seen = standards_overview(
            tenant_id=identity.tenant_id,
            store_id=store_id,
            candidates=PostgresConfirmationCandidates(self._scoped(identity)),
            now=self._clock(),
        )
        return {
            "card": None if seen.card is None else _card_payload(seen.card),
            # 🔒 확인된 것도 함께 준다 — 사라지면 *"임시"* 가 모든 줄에 붙어 장식이 되고,
            #    되돌릴 자리(철회)도 화면에서 없어진다.
            "standards": [_standard_payload(item) for item in seen.standards],
        }

    def decide(self, identity: Any, body: CardDecisionBody, *, event: str) -> None:
        store_id = str(body.store_id)
        self._authorize(identity, store_id)
        ref = WorkItemRef(
            template_id=str(body.template_id),
            template_version=body.template_version,
            item_id=body.item_id,
        )
        common = {
            "tenant_id": identity.tenant_id,
            "store_id": store_id,
            "ref": ref,
            "actor_id": identity.actor_id,
            "actor_role": identity.role,
            "at": self._clock(),
            "confirmations": PostgresStandardConfirmations(self._scoped(identity)),
        }
        if event == "confirm":
            confirm_standard(**common)
        elif event == "decline":
            decline_standard(**common)
        else:
            withdraw_standard(**common, reason_ref=body.reason_ref)


def _card_payload(card: Any) -> dict[str, Any]:
    """🔒 화면이 **문장을 짓는다.** 여기서는 사실만 준다 — 카피가 백엔드에 박히면
    기획이 문구를 바꿀 때마다 배포가 필요하다."""
    observation = card.observation
    return {
        "templateId": card.template_id,
        "templateVersion": card.template_version,
        "itemId": card.item_id,
        "label": card.label,
        "severityOnMiss": card.severity_on_miss,
        "defaultSource": card.default_source,
        "missCount": card.miss_count,
        "observation": None
        if observation is None
        else {
            "lo": observation.observed_lo,
            "hi": observation.observed_hi,
            "samples": observation.observed_n,
            "windowDays": observation.observed_window_days,
            "metric": str(observation.observed_metric),
        },
    }


def _standard_payload(card: Any) -> dict[str, Any]:
    """목록 한 줄. 🔒 `confirmed` 가 곧 성숙도 경계다 — 아니면 M1(추정)이고 임시다."""
    return {
        "templateId": card.template_id,
        "templateVersion": card.template_version,
        "itemId": card.item_id,
        "label": card.label,
        "severityOnMiss": card.severity_on_miss,
        "defaultSource": card.default_source,
        "confirmed": card.confirmed,
        "hasObservation": card.observation is not None,
    }


def create_standards_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: StandardCardService | None,
) -> APIRouter:
    router = APIRouter()

    def identity(request: Request) -> Any:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        return resolve_http_product_identity(
            request, identity_resolver, _log, "standards identity verification unavailable"
        )

    def configured() -> StandardCardService:
        if service is None:
            raise HTTPException(status_code=503, detail="standards_not_configured")
        return service

    def translate(exc: Exception) -> NoReturn:
        if isinstance(exc, PermissionDenied):
            raise HTTPException(status_code=403, detail="forbidden") from exc
        if isinstance(exc, InvalidValue):
            raise HTTPException(status_code=422, detail="invalid_standard_decision") from exc
        raise exc

    @router.get("/v1/standards")
    def standards(storeId: str, request: Request) -> dict[str, object]:  # noqa: N803
        """⚠️ 카드가 없으면 `{"card": null}` 로 **200** 이다 — 404 는 오류로 읽힌다."""
        try:
            payload = configured().overview(identity(request), storeId)
        except Exception as exc:
            translate(exc)
        return {"status": "ok", **payload}

    def _decide(event: str) -> Callable[[CardDecisionBody, Request], dict[str, object]]:
        def handler(body: CardDecisionBody, request: Request) -> dict[str, object]:
            try:
                configured().decide(identity(request), body, event=event)
            except Exception as exc:
                translate(exc)
            return {"status": "recorded", "event": event}

        return handler

    router.add_api_route(
        "/v1/standards/confirm", _decide("confirm"), methods=["POST"], status_code=201
    )
    router.add_api_route(
        "/v1/standards/decline", _decide("decline"), methods=["POST"], status_code=201
    )
    router.add_api_route(
        "/v1/standards/withdraw", _decide("withdraw"), methods=["POST"], status_code=201
    )
    return router
