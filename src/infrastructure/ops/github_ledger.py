"""GitHub Issues 결함 원장 어댑터 (PLAN_62 Phase 5 · `.infra` D-001).

## 🔴 멱등성은 여기서 실물이 된다

포트가 요구하는 것은 *"이미 기록된 `event_id` 면 아무것도 쓰지 않는다"* 인데, GitHub 에는
그 질문에 답하는 API 가 없다. 그래서 **본문과 코멘트에 보이지 않는 표지를 심고** 그것을
읽는다.

    <!-- storeos-event:0.abcdef -->

⚠️ 표지를 코멘트에만 심으면 안 된다. 항목을 연 사건은 코멘트가 아니라 **본문**에 실리므로,
본문을 안 보면 첫 재전송이 새 발생으로 잡힌다. at-least-once 에서 첫 재전송이 가장 흔한
입력이라 그 구멍은 거의 항상 열린다.

## 🔒 조회 키는 라벨이다

`defect:<fingerprint>` 라벨로 찾는다. 제목이나 본문 검색이 아니다. 제목은 사람이 고치고,
본문은 마스킹으로 바뀔 수 있다. 라벨만이 기계가 소유하는 안정된 키다.

## 🔒 상태는 GitHub 의 open/closed 보다 넓다

`.infra/spec.md` 의 상태 기계는 다섯이고 GitHub 는 둘이다. 그 차이를 라벨로 메운다.
사람이 `state:triaged` 를 붙이면 신호가 와도 그 분류를 되돌리지 않는다.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

import httpx

from src.domain.ops.defect import DEFECT_LABEL_PREFIX, DefectState
from src.domain.ops.ports import LedgerEntry

_log = logging.getLogger(__name__)

_API = "https://api.github.com"

#: 사람 눈에 보이지 않고 기계가 읽는 사건 표지.
_EVENT_MARKER = "<!-- storeos-event:{event_id} -->"

#: GitHub 의 open/closed 로는 표현되지 않는 상태를 나르는 라벨.
_STATE_LABELS = {
    DefectState.TRIAGED: "state:triaged",
    DefectState.IN_PROGRESS: "state:in_progress",
    DefectState.REOPENED: "state:reopened",
}


def event_marker(event_id: str) -> str:
    return _EVENT_MARKER.format(event_id=event_id)


class GitHubDefectLedger:
    """GitHub Issues 를 결함 원장으로 쓴다."""

    def __init__(
        self,
        *,
        repository: str,
        token: str,
        client: httpx.Client | None = None,
        timeout_s: float = 10.0,
    ) -> None:
        if "/" not in repository:
            raise ValueError("repository must be 'owner/name'")
        self._repository = repository
        self._client = client or httpx.Client(timeout=timeout_s)
        self._headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    # ── 조회 ────────────────────────────────────────────────────────────────
    def find(self, fingerprint: str) -> LedgerEntry | None:
        response = self._client.get(
            f"{_API}/repos/{self._repository}/issues",
            headers=self._headers,
            params={
                "labels": f"{DEFECT_LABEL_PREFIX}{fingerprint}",
                # 🔒 `all` 이어야 한다. `open` 만 보면 해소된 항목을 못 찾아 **새로 연다**.
                #    그러면 같은 결함의 이력이 둘로 갈리고, 그 갈라짐은 조용하다.
                "state": "all",
                "per_page": 1,
            },
        )
        response.raise_for_status()
        issues = response.json()
        if not issues:
            return None
        return self._to_entry(issues[0], fingerprint)

    def _to_entry(self, issue: dict, fingerprint: str) -> LedgerEntry:
        labels = {label["name"] for label in issue.get("labels", []) if isinstance(label, dict)}
        if issue.get("state") == "closed":
            state = DefectState.RESOLVED
        else:
            state = next(
                (value for value, name in _STATE_LABELS.items() if name in labels),
                DefectState.OPEN,
            )
        return LedgerEntry(
            ref=str(issue["number"]),
            fingerprint=fingerprint,
            state=state,
            url=issue.get("html_url"),
        )

    # ── 쓰기 ────────────────────────────────────────────────────────────────
    def open_entry(
        self,
        *,
        fingerprint: str,
        event_id: str,
        title: str,
        body: str,
        labels: Sequence[str],
    ) -> LedgerEntry:
        response = self._client.post(
            f"{_API}/repos/{self._repository}/issues",
            headers=self._headers,
            json={
                # 🔴 표지를 **본문**에 심는다. 코멘트에만 심으면 이 사건이 기록되지 않은
                #    것으로 남아 첫 재전송이 새 발생으로 잡힌다.
                "body": f"{body}\n\n{event_marker(event_id)}",
                "title": title,
                "labels": list(labels),
            },
        )
        response.raise_for_status()
        return self._to_entry(response.json(), fingerprint)

    def reopen_entry(self, entry: LedgerEntry, *, note: str) -> LedgerEntry:
        self._client.post(
            f"{_API}/repos/{self._repository}/issues/{entry.ref}/comments",
            headers=self._headers,
            json={"body": note},
        ).raise_for_status()
        response = self._client.patch(
            f"{_API}/repos/{self._repository}/issues/{entry.ref}",
            headers=self._headers,
            json={"state": "open"},
        )
        response.raise_for_status()
        self._add_label(entry, _STATE_LABELS[DefectState.REOPENED])
        return LedgerEntry(
            ref=entry.ref,
            fingerprint=entry.fingerprint,
            state=DefectState.REOPENED,
            url=entry.url,
        )

    def append_occurrence(self, entry: LedgerEntry, *, event_id: str, note: str) -> bool:
        if self._has_event(entry, event_id):
            return False
        self._client.post(
            f"{_API}/repos/{self._repository}/issues/{entry.ref}/comments",
            headers=self._headers,
            json={"body": f"{note}\n\n{event_marker(event_id)}"},
        ).raise_for_status()
        return True

    def _has_event(self, entry: LedgerEntry, event_id: str) -> bool:
        """표지를 **본문과 코멘트 양쪽**에서 찾는다. 위 머리말 참조."""
        marker = event_marker(event_id)

        issue = self._client.get(
            f"{_API}/repos/{self._repository}/issues/{entry.ref}",
            headers=self._headers,
        )
        issue.raise_for_status()
        if marker in (issue.json().get("body") or ""):
            return True

        page = 1
        while True:
            response = self._client.get(
                f"{_API}/repos/{self._repository}/issues/{entry.ref}/comments",
                headers=self._headers,
                params={"per_page": 100, "page": page},
            )
            response.raise_for_status()
            comments = response.json()
            if any(marker in (comment.get("body") or "") for comment in comments):
                return True
            # ⚠️ 한 쪽만 보고 끝내면 오래된 이슈에서 표지를 놓쳐 중복 코멘트가 쌓인다.
            if len(comments) < 100:
                return False
            page += 1

    def _add_label(self, entry: LedgerEntry, label: str) -> None:
        try:
            self._client.post(
                f"{_API}/repos/{self._repository}/issues/{entry.ref}/labels",
                headers=self._headers,
                json={"labels": [label]},
            ).raise_for_status()
        except httpx.HTTPError:
            # 라벨은 편의이고 원장 기록이 아니다. 실패가 재오픈을 되돌리지 않는다.
            _log.warning("failed to add label %s to %s", label, entry.ref)
