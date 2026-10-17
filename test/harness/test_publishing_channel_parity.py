"""웹의 게시 채널 안내가 백엔드 게시 계약과 같은 채널을 말하는가 (P71-F037, F039).

`web/lib/publishing-channels.ts` 의 `PUBLISHING_CHANNEL_KEYS` 는 백엔드
`PublicationChannel`(`src/domain/interfaces/ports/channel_publishing.py`)과 같아야 한다.
한쪽에만 채널이 생기면 화면이 계약에 없는 채널을 안내하거나, 계약에 있는 채널을 숨긴다.

같은 파일의 `APPROVAL_LABEL` 은 `ProviderApproval` 의 모든 값에 문구가 있어야 한다.
승인 상태가 하나 늘었는데 문구가 없으면 화면은 '상태 확인 불가'로 떨어진다.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import get_args

from src.domain.interfaces.ports.channel_publishing import PublicationChannel

_ROOT = Path(__file__).resolve().parents[2]
_WEB_FILE = _ROOT / "web" / "lib" / "publishing-channels.ts"


def _source() -> str:
    return _WEB_FILE.read_text(encoding="utf-8")


def _string_literals(block: str) -> list[str]:
    return re.findall(r"'([a-z_]+)'", block)


def _web_channel_keys(text: str) -> list[str]:
    match = re.search(r"PUBLISHING_CHANNEL_KEYS\s*=\s*\[(.*?)\]\s*as const", text, re.S)
    assert match, "PUBLISHING_CHANNEL_KEYS 선언을 찾지 못했다"
    return _string_literals(match.group(1))


def _provider_approvals(text: str) -> list[str]:
    match = re.search(r"type ProviderApproval\s*=\s*([^;]+);", text)
    assert match, "ProviderApproval 선언을 찾지 못했다"
    return _string_literals(match.group(1))


def _approval_label_keys(text: str) -> list[str]:
    match = re.search(r"APPROVAL_LABEL\s*:[^=]*=\s*\{(.*?)\};", text, re.S)
    assert match, "APPROVAL_LABEL 선언을 찾지 못했다"
    return re.findall(r"^\s*([a-z_]+)\s*:", match.group(1), re.M)


def test_the_parsers_read_the_declarations() -> None:
    """양성 대조: 파서가 실제 선언을 읽지 못하면 아래 대조가 빈 목록끼리 통과한다."""

    text = _source()
    assert _web_channel_keys(text)
    assert _provider_approvals(text)
    assert _approval_label_keys(text)


def test_web_channel_keys_match_the_backend_publication_channels() -> None:
    assert _web_channel_keys(_source()) == list(get_args(PublicationChannel))


def test_every_provider_approval_has_a_label() -> None:
    text = _source()
    assert sorted(_approval_label_keys(text)) == sorted(_provider_approvals(text))
