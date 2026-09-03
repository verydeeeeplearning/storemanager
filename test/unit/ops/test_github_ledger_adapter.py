"""GitHub 어댑터가 포트의 멱등 계약을 실제로 지킨다 (PLAN_62 Phase 5).

## 왜 어댑터를 따로 검증하나

use case 는 페이크 원장으로 검증했다. 페이크는 `event_id` 집합을 들고 있으니 멱등하기가
쉽다 — **어댑터가 어려운 쪽이다.** GitHub 에는 "이 사건을 이미 기록했는가" 를 묻는 API 가
없어서, 표지를 심고 찾는 일을 어댑터가 직접 해야 한다.

⚠️ 페이크만 검증하면 그 어려운 쪽이 통째로 미검증으로 남는다
([[fakes-cannot-say-it-runs]]).
"""

from __future__ import annotations

import json

import httpx
import pytest
from src.domain.ops.defect import DefectState
from src.domain.ops.ports import LedgerEntry
from src.infrastructure.ops.github_ledger import GitHubDefectLedger, event_marker

REPO = "owner/repo"
FINGERPRINT = "0123456789abcdef"


class FakeGitHub:
    """요청을 기록하고 미리 정한 응답을 돌려준다."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.issues: list[dict] = []
        self.issue_body = ""
        self.comment_pages: list[list[dict]] = [[]]
        self.posted_comments: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path

        if request.method == "GET" and path.endswith("/issues"):
            return httpx.Response(200, json=self.issues)
        if request.method == "GET" and path.endswith("/comments"):
            page = int(request.url.params.get("page", "1"))
            index = page - 1
            payload = self.comment_pages[index] if index < len(self.comment_pages) else []
            return httpx.Response(200, json=payload)
        if request.method == "GET":
            return httpx.Response(200, json={"number": 7, "body": self.issue_body, "labels": []})
        if request.method == "POST" and path.endswith("/comments"):
            self.posted_comments.append(json.loads(request.content)["body"])
            return httpx.Response(201, json={"id": 1})
        if request.method == "POST" and path.endswith("/issues"):
            created = json.loads(request.content)
            self.issue_body = created["body"]
            return httpx.Response(
                201,
                json={
                    "number": 7,
                    "state": "open",
                    "body": created["body"],
                    "labels": [{"name": name} for name in created["labels"]],
                    "html_url": "https://github.com/owner/repo/issues/7",
                },
            )
        return httpx.Response(200, json={})


@pytest.fixture
def github() -> FakeGitHub:
    return FakeGitHub()


@pytest.fixture
def ledger(github: FakeGitHub) -> GitHubDefectLedger:
    client = httpx.Client(transport=httpx.MockTransport(github.handler))
    return GitHubDefectLedger(repository=REPO, token="t", client=client)


def _entry(state: DefectState = DefectState.OPEN) -> LedgerEntry:
    return LedgerEntry(ref="7", fingerprint=FINGERPRINT, state=state)


# ── 조회 ─────────────────────────────────────────────────────────────────────
def test_find_looks_up_by_label(ledger: GitHubDefectLedger, github: FakeGitHub) -> None:
    ledger.find(FINGERPRINT)
    assert github.requests[0].url.params["labels"] == f"defect:{FINGERPRINT}"


def test_find_searches_closed_entries_too(ledger: GitHubDefectLedger, github: FakeGitHub) -> None:
    """🔴 `open` 만 보면 해소된 항목을 못 찾아 **새로 연다.**

    그러면 같은 결함의 이력이 둘로 갈리고, 그 갈라짐은 아무 오류도 내지 않는다.
    """
    ledger.find(FINGERPRINT)
    assert github.requests[0].url.params["state"] == "all"


def test_a_closed_issue_reads_as_resolved(ledger: GitHubDefectLedger, github: FakeGitHub) -> None:
    github.issues = [{"number": 7, "state": "closed", "labels": [], "html_url": "u"}]
    entry = ledger.find(FINGERPRINT)
    assert entry is not None
    assert entry.state is DefectState.RESOLVED


def test_a_human_triage_label_reads_as_triaged(
    ledger: GitHubDefectLedger, github: FakeGitHub
) -> None:
    """GitHub 은 open/closed 둘뿐이다. 나머지 상태는 라벨이 나른다."""
    github.issues = [
        {"number": 7, "state": "open", "labels": [{"name": "state:triaged"}], "html_url": "u"}
    ]
    entry = ledger.find(FINGERPRINT)
    assert entry is not None
    assert entry.state is DefectState.TRIAGED


def test_no_match_reads_as_absent(ledger: GitHubDefectLedger) -> None:
    assert ledger.find(FINGERPRINT) is None


# ── 멱등성 ───────────────────────────────────────────────────────────────────
def test_opening_an_entry_stamps_the_event_into_the_body(
    ledger: GitHubDefectLedger, github: FakeGitHub
) -> None:
    """🔴 표지가 본문에 있어야 첫 재전송이 잡힌다.

    항목을 연 사건은 코멘트가 아니라 본문에 실린다. 코멘트만 뒤지면 그 사건은 "기록되지
    않은 것" 으로 남고, at-least-once 에서 가장 흔한 입력인 첫 재전송이 새 발생이 된다.
    """
    ledger.open_entry(
        fingerprint=FINGERPRINT,
        event_id="evt-1",
        title="t",
        body="b",
        labels=[f"defect:{FINGERPRINT}"],
    )
    assert event_marker("evt-1") in github.issue_body


def test_an_event_recorded_in_the_body_is_not_appended_again(
    ledger: GitHubDefectLedger, github: FakeGitHub
) -> None:
    github.issue_body = f"body\n\n{event_marker('evt-1')}"
    assert ledger.append_occurrence(_entry(), event_id="evt-1", note="n") is False
    assert github.posted_comments == []


def test_an_event_recorded_in_a_comment_is_not_appended_again(
    ledger: GitHubDefectLedger, github: FakeGitHub
) -> None:
    github.comment_pages = [[{"body": f"n\n\n{event_marker('evt-9')}"}]]
    assert ledger.append_occurrence(_entry(), event_id="evt-9", note="n") is False
    assert github.posted_comments == []


def test_a_new_event_is_appended_with_its_marker(
    ledger: GitHubDefectLedger, github: FakeGitHub
) -> None:
    assert ledger.append_occurrence(_entry(), event_id="evt-2", note="재발") is True
    assert len(github.posted_comments) == 1
    assert event_marker("evt-2") in github.posted_comments[0]
    assert "재발" in github.posted_comments[0]


def test_a_marker_on_a_later_comment_page_is_still_found(
    ledger: GitHubDefectLedger, github: FakeGitHub
) -> None:
    """⚠️ 한 쪽만 보고 끝내면 오래된 이슈에서 중복 코멘트가 쌓인다.

    그리고 그 결함은 **오래된 이슈에서만** 나타나므로 새 이슈로 하는 시험에서는 안 보인다.
    """
    github.comment_pages = [
        [{"body": f"n{index}"} for index in range(100)],
        [{"body": f"n\n\n{event_marker('evt-late')}"}],
    ]
    assert ledger.append_occurrence(_entry(), event_id="evt-late", note="n") is False
    assert github.posted_comments == []


# ── 재오픈 ───────────────────────────────────────────────────────────────────
def test_reopen_patches_the_same_issue_rather_than_creating_one(
    ledger: GitHubDefectLedger, github: FakeGitHub
) -> None:
    result = ledger.reopen_entry(_entry(DefectState.RESOLVED), note="재발")

    assert result.state is DefectState.REOPENED
    assert result.ref == "7"
    created = [r for r in github.requests if r.method == "POST" and r.url.path.endswith("/issues")]
    assert created == [], "재오픈이 새 이슈를 만들었다. 이력이 둘로 갈린다."


def test_the_repository_must_be_owner_slash_name() -> None:
    with pytest.raises(ValueError, match="owner/name"):
        GitHubDefectLedger(repository="justname", token="t")
