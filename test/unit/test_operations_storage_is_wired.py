"""사진 스토리지가 **조립 지점에서 실제로 넘어간다** — PLAN_57 Phase 6.

## 🔴 무엇이 있었나 (실측 2026-08-25)

`PostgresOperationsService` 는 `storage=` 를 받도록 만들어 뒀는데, 유일한 조립 지점
(`build_operations_service`)이 그것을 **넘기지 않았다.** 그래서 사진 제출은 라우트도 BFF 도
화면도 다 있는 채로 **어느 환경에서도 `503 feature_not_configured`** 였다 —
프로덕션 첫 요청이 곧 첫 실행이 되는 모양이다([[wiring-exists-vs-wiring-runs]]).

## 🔒 그리고 로컬에는 스토리지가 없다

Supabase 자격증명이 없으면 `build_storage_adapter()` 는 `None` 이다. 시연은 로컬에서 도는데
그 상태로는 직원 업로드가 **항상** 거부되므로, Phase 3 에서 만든 경로를 한 번도 실행해 볼
수 없다. 그래서 dev 전용 파일 스토리지를 두되 **두 조건을 동시에** 요구한다.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from src.infrastructure.composition import build_local_file_storage, build_operations_service
from src.infrastructure.storage.local_file_storage import LocalFileStorage

_DSN = "postgresql://app:app@127.0.0.1:5433/storeos_dev"


def _clear(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "SUPABASE_URL",
        "SUPABASE_SERVICE_ROLE_KEY",
        "STOREOS_LOCAL_UPLOAD_DIR",
        "APP_ENV",
    ):
        monkeypatch.delenv(name, raising=False)


class TestTheAssemblyActuallyHandsOverStorage:
    def test_supabase_credentials_reach_the_operations_service(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """🔴 이 단언이 없어서 배선이 비어 있는 것을 아무도 몰랐다."""
        _clear(monkeypatch)
        monkeypatch.setenv("DATABASE_URL", _DSN)
        monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
        monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "service-role-value")

        service = build_operations_service()

        assert service is not None
        # 🔒 내부 속성을 본다 — 공개 표면으로는 *"제출이 거부되는지"* 로만 알 수 있고,
        #    그것을 확인하려면 DB 가 필요하다. 여기서 재는 것은 **조립**이다.
        assert getattr(service, "_storage", None) is not None, (
            "조립 지점이 storage 를 넘기지 않는다 — 사진 제출이 모든 환경에서 503 이 된다"
        )

    def test_without_any_storage_the_service_still_assembles_but_carries_none(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """🥇 **양성 대조.** 위 단언이 *"항상 채워진다"* 라서 통과한 것이 아니라는 증거.

        ⚠️ 그리고 이것이 옳은 동작이다 — 스토리지가 없다고 서비스 전체를 못 뜨게 하면
           근태·급여 같은 다른 기능까지 함께 죽는다. 거부는 **그 기능에서** 한다.
        """
        _clear(monkeypatch)
        monkeypatch.setenv("DATABASE_URL", _DSN)

        service = build_operations_service()

        assert service is not None
        assert getattr(service, "_storage", None) is None


class TestTheDevSwitchNeedsTwoThings:
    def test_it_is_off_unless_the_directory_is_named(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _clear(monkeypatch)
        assert build_local_file_storage() is None

    def test_naming_the_directory_turns_it_on(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        _clear(monkeypatch)
        monkeypatch.setenv("STOREOS_LOCAL_UPLOAD_DIR", str(tmp_path / "uploads"))
        assert isinstance(build_local_file_storage(), LocalFileStorage)

    def test_prod_refuses_at_assembly_time(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """🔒 조용히 무시하지 않는다. 무시하면 *"켰는데 왜 안 되지"* 가 되고, 더 나쁘게는
        누군가 prod 에서 이것으로 파일을 받고 있었다는 뜻이 된다."""
        _clear(monkeypatch)
        monkeypatch.setenv("STOREOS_LOCAL_UPLOAD_DIR", str(tmp_path / "uploads"))
        monkeypatch.setenv("APP_ENV", "prod")
        with pytest.raises(RuntimeError, match="dev-only"):
            build_local_file_storage()

    def test_supabase_wins_when_both_are_present(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """⚠️ 순서가 뒤집히면 자격증명이 있는 환경에서 파일이 **디스크에 남는다** —
        그리고 그 디스크는 Cloud Run 에서 요청마다 사라진다(증빙이 조용히 증발한다)."""
        _clear(monkeypatch)
        monkeypatch.setenv("DATABASE_URL", _DSN)
        monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
        monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "service-role-value")
        monkeypatch.setenv("STOREOS_LOCAL_UPLOAD_DIR", str(tmp_path / "uploads"))

        service = build_operations_service()

        assert service is not None
        assert not isinstance(getattr(service, "_storage", None), LocalFileStorage)


class TestTheLocalAdapterIsAsStrictAsTheRealOne:
    """🔒 대역이 실물보다 관대하면 로컬에서 통과한 것이 배포에서 깨진다."""

    def test_it_refuses_to_overwrite(self, tmp_path: Path) -> None:
        storage: Any = LocalFileStorage(tmp_path)
        storage.put("t/store/a.png", b"first", content_type="image/png")
        with pytest.raises(FileExistsError):
            storage.put("t/store/a.png", b"second", content_type="image/png")
        assert storage.get("t/store/a.png") == b"first"

    def test_a_missing_key_raises_instead_of_returning_empty_bytes(self, tmp_path: Path) -> None:
        """🔒 `b""` 를 돌려주면 인입이 빈 문서를 색인하고 상태만 `processed` 가 된다 —
        실패가 아니라 침묵이다."""
        storage: Any = LocalFileStorage(tmp_path)
        with pytest.raises(LookupError):
            storage.get("t/store/missing.png")
        assert storage.exists("t/store/missing.png") is False

    @pytest.mark.parametrize("key", ["../escape.png", "/absolute.png", "t/../../escape.png", ""])
    def test_it_refuses_keys_that_escape_the_root(self, tmp_path: Path, key: str) -> None:
        storage: Any = LocalFileStorage(tmp_path)
        with pytest.raises(ValueError):
            storage.put(key, b"x", content_type="image/png")

    def test_the_round_trip_works_for_a_normal_key(self, tmp_path: Path) -> None:
        """🥇 양성 대조 — 위 거부들이 *"항상 거부한다"* 라서 통과한 것이 아니다."""
        storage: Any = LocalFileStorage(tmp_path)
        assert storage.put("t/store/ok.png", b"bytes", content_type="image/png") == (
            "t/store/ok.png"
        )
        assert storage.exists("t/store/ok.png") is True
        assert storage.get("t/store/ok.png") == b"bytes"
