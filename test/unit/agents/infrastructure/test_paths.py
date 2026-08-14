"""경로 규약.

`split_route`는 CompositeBackend의 접두사 제거 규칙을 재현한다. 이 규칙이 어긋나면
에이전트가 쓴 문서를 조회 어댑터가 못 읽는다.
"""

import pytest
from src.infrastructure.agents.persistence import paths


class TestSplitRoute:
    @pytest.mark.parametrize(
        ("path", "expected"),
        [
            (paths.CRITERIA_PREFIX, (paths.STORE_PREFIX, "/criteria/")),
            (paths.OPERATIONS_PREFIX, (paths.STORE_PREFIX, "/operations/")),
            (paths.PROFILE_PREFIX, (paths.STORE_PREFIX, "/profile/")),
            (paths.NOTICES_PREFIX, (paths.SHARED_PREFIX, "/notices/")),
            (paths.LEDGER_PREFIX, (paths.LEDGER_PREFIX, "/")),
            ("/store/profile/p.json", (paths.STORE_PREFIX, "/profile/p.json")),
        ],
    )
    def test_strips_the_route_prefix_like_composite_backend(
        self, path: str, expected: tuple[str, str]
    ) -> None:
        assert paths.split_route(path) == expected

    def test_unrouted_path_raises_instead_of_guessing(self) -> None:
        # /scratch/ 는 default 백엔드가 받는다 — 스토어 키가 아니다.
        with pytest.raises(ValueError, match="라우트에 속하지 않는"):
            paths.split_route(paths.SCRATCH_PREFIX)

    def test_relative_path_raises(self) -> None:
        with pytest.raises(ValueError, match="라우트에 속하지 않는"):
            paths.split_route("criteria/a.json")

    def test_longest_prefix_wins(self) -> None:
        # /store/ 와 /shared/ 가 겹치지 않도록 정렬 순서를 고정한다.
        route, _ = paths.split_route("/shared/notices/n.json")
        assert route == paths.SHARED_PREFIX
