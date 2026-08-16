"""웹이 읽는 env 키가 `web/.env.example`에 문서화됐는가 (PLAN_47 Phase 0.2).

## 왜 웹에도 따로 필요한가

`test_env_key_parity.py`는 **`src/`(파이썬)만** 본다. 웹은 다른 언어·다른 프로세스·다른
env 파일이라 그 센서의 사정권 밖이고, 실제로 사각이었다: `STOREOS_BFF_TIMEOUT_MS`·
`E2E_MOCK`·`E2E_TEST_SECRET`은 코드가 읽는데 **어떤 템플릿에도 없었다**(2026-08-16 확인).

## 이 부류의 사고가 어떻게 나는가

Next는 **`web/`에서** 실행되므로 `web/.env.local`만 읽는다. 레포 루트의 `.env.local`은
읽지 않는다. 그런데 루트 `.env.local`에는 Supabase 값이 채워져 있었고 `web/`에는 env 파일이
**하나도 없었다** — 값은 있는데 닿지 않는 상태다. 증상은 "BFF가 전부 503"인데, 원인은
"파일이 한 디렉터리 위에 있다"였다. 템플릿이 있으면 이 착시가 줄어든다.

문서 초과 키는 허용한다(배포·미래 키). 방향은 한쪽이다: **코드가 읽는 키 ⊆ 문서 키**.
"""

from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_WEB = _ROOT / "web"
_TEMPLATE = _WEB / ".env.example"

_READ = re.compile(r"process\.env\.(?P<key>[A-Za-z_][A-Za-z0-9_]*)")

#: 런타임/툴체인이 주는 키 — 운영자가 설정하는 대상이 아니다.
_AMBIENT = frozenset({"NODE_ENV", "VERCEL", "VERCEL_ENV", "CI", "PORT"})

_SKIP_DIRS = frozenset({"node_modules", ".next", "dist", "coverage"})


def _sources() -> list[Path]:
    out: list[Path] = []
    for path in _WEB.rglob("*.ts*"):
        if any(part in _SKIP_DIRS for part in path.parts):
            continue
        if path.name.endswith((".test.ts", ".test.tsx", ".d.ts")):
            continue
        out.append(path)
    return out


def _keys_read() -> set[str]:
    keys: set[str] = set()
    for path in _sources():
        keys |= set(_READ.findall(path.read_text(encoding="utf-8", errors="replace")))
    return keys - _AMBIENT


def _documented() -> set[str]:
    keys: set[str] = set()
    for raw in _TEMPLATE.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        keys.add(line.split("=", 1)[0].strip())
    return keys


def test_the_inventory_is_not_empty() -> None:
    """열거가 0건이면 아래가 **공허하게** 통과한다."""

    assert len(_sources()) >= 20, "웹 소스를 거의 찾지 못했다 — 스캔 경로가 어긋났다"
    assert len(_keys_read()) >= 4, f"env 읽기를 {len(_keys_read())}건만 찾았다 — 패턴이 어긋났나?"


def test_every_env_key_the_web_reads_is_documented() -> None:
    missing = sorted(_keys_read() - _documented())

    assert not missing, (
        f"웹 코드가 읽는데 `web/.env.example`에 없는 키: {missing}\n"
        "운영자가 무엇을 설정해야 하는지 알 방법이 없다. 템플릿에 키와 설명을 추가해라."
    )


def test_the_template_never_carries_a_service_role_key() -> None:
    """🔒 웹 프로세스에 RLS 우회 크레덴셜이 들어오면 안 된다.

    특히 `NEXT_PUBLIC_` 접두사가 붙으면 **번들에 담겨 브라우저로 나간다**.
    """

    documented = _documented()
    forbidden = sorted(
        key
        for key in documented
        if "SERVICE_ROLE" in key.upper()
        or (key.startswith("NEXT_PUBLIC_") and "SECRET" in key.upper())
    )
    assert not forbidden, f"웹 env 템플릿에 있으면 안 되는 키: {forbidden}"
