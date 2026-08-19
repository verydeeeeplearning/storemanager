"""애플리케이션 설정.

모델 문자열은 전부 환경변수로 주입한다(`STORE_OS_*`). 기본값은 provider 형식만
맞춘 placeholder이며, 실제 문자열은 `.env`에서 덮어쓴다.

설계서 7.1의 제약 — 근거 대조는 Analyst와 다른 모델이어야 한다 — 을 여기서 강제한다.
같은 모델이 자기 판정을 검토하면 통과율만 올라가고 게이트가 무력해진다.
"""

from __future__ import annotations

from typing import Self

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """조립 시점에 한 번 읽는 설정."""

    model_config = SettingsConfigDict(
        env_prefix="STORE_OS_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    # --- 모델 슬롯 (역할별로 분리) ---------------------------------------
    analyst_model: str = "deepseek:deepseek-v4-flash"
    """판정 후보 생성. 재현율 우선이라 호출량이 많다."""

    review_model: str = "deepseek:deepseek-v4-pro"
    """근거 대조 전용. analyst_model과 반드시 달라야 한다."""

    concierge_model: str = "deepseek:deepseek-v4-flash"
    searcher_model: str = "deepseek:deepseek-v4-flash"

    # --- 판정/알림 예산 ---------------------------------------------------
    daily_signal_budget: int = 5
    """매장당 하루 알림 상한. 초과분은 강등된다."""

    freshness_hours: int = 24
    """이 시간을 넘긴 관측은 stale로 본다."""

    # --- 메모리 백엔드 -----------------------------------------------------
    # 🚧 도너의 `postgres_dsn`/`use_postgres`는 착지시키지 않았다(PLAN_45 Phase 2.6).
    # 도너는 이 DSN으로 자기 `PostgresStore`·`PostgresSaver`를 열었지만, 그 경로는
    # tenant 개념이 없고 checkpointer가 `thread_id=case_id`를 써서 Store OS 규약
    # `{tenant_id}:{run_id}`와 충돌한다. DB 연결 설정은 골격 composition root가
    # 단일 소유한다 — 여기에 두 번째 DSN 출처를 만들면 prod/dev가 어긋난다.

    # --- 검색 백엔드 (6B Searcher) ----------------------------------------
    tavily_api_key: str | None = Field(default=None, validation_alias="TAVILY_API_KEY")
    """Tavily 검색 키. provider 키라 `STORE_OS_` prefix가 아니라 SDK 표준 이름을
    쓴다(DEEPSEEK_API_KEY와 같은 결). 있으면 Searcher가 실제 웹 검색을, 없으면
    (로컬/테스트) 검색을 건너뛰거나 대역을 쓴다. Searcher 어댑터에 명시 주입한다."""

    @property
    def use_tavily(self) -> bool:
        """Tavily 검색을 쓰는가. 키 유무로 결정한다."""
        return bool(self.tavily_api_key)

    # --- MCP 서버 (6A) ----------------------------------------------------
    # MCP 서버는 **따로 배포**되는 stateless streamable-HTTP 서비스다.
    # 서버는 Postgres(DSN)를 소유하고 host:port에 바인딩한다.
    # 에이전트는 URL만 알고 그 서버에 붙는다(subprocess 안 띄움).
    mcp_host: str = "127.0.0.1"
    """MCP 서버 바인드 호스트(서버 측)."""

    mcp_port: int = 8000
    """MCP 서버 바인드 포트(서버 측)."""

    mcp_url: str | None = None
    """에이전트가 붙을 MCP 엔드포인트(에이전트 측). 없으면 host:port로 유도."""

    @property
    def mcp_endpoint(self) -> str:
        """에이전트가 연결할 MCP URL. 명시 URL 우선, 없으면 로컬 host:port."""
        return self.mcp_url or f"http://{self.mcp_host}:{self.mcp_port}/mcp"

    @model_validator(mode="after")
    def _reviewer_must_be_independent(self) -> Self:
        if self.analyst_model == self.review_model:
            msg = (
                "review_model이 analyst_model과 같습니다"
                f"({self.analyst_model!r}). 자기 평가는 통과율만 올리므로 "
                "근거 대조는 다른 모델이어야 합니다(설계서 7.1). "
                "STORE_OS_REVIEW_MODEL을 다른 모델로 설정하세요."
            )
            raise ValueError(msg)
        return self
