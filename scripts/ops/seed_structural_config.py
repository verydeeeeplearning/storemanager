"""비밀이 아닌 구조적 설정값을 Secret Manager 에 넣는다.

## 🔴 왜 비밀이 아닌 값이 Secret Manager 에 있는가

Cloud Run 은 시크릿으로 마운트하는 항목에 **버전이 없으면 컨테이너를 띄우지 않는다.** 이
목록의 값들은 그 자체로는 비밀이 아니지만 시크릿으로 마운트되므로, 비어 있으면 서비스가
뜨지 못한다. 즉 여기 있는 이유는 기밀성이 아니라 **마운트 계약** 때문이다.

⚠️ 그래서 이 스크립트는 값을 **출력한다.** `put_secrets.py`(진짜 자격증명)와 정반대다.
값이 보이는 것이 여기서는 검증 수단이다.

## 🔒 "빈 값" 이 정직한 값인 자리

두 항목은 *"아직 아무것도 설정하지 않았다"* 를 명시적으로 표현한다. 자리표시자를 지어내는
것과 다르다.

- `mcp-manifest-json` = `{"version": "1", "servers": []}`
  prod 는 MCP 허용목록을 **생략할 수 없다**(`APP_ENV=prod requires MCP_ENABLED=true`).
  그 단정의 목적은 *"검수된 허용목록 없이 배포되지 않게"* 하는 것이므로, **명시적으로 빈
  허용목록**은 그 목적을 그대로 만족시킨다. 서버가 0개이면 늘어나는 도구도 0개다.
  🔒 단정을 약화시키지 않고 만족시켰다는 점이 중요하다.

- `storeos-scoped-credentials-json` = `{}`
  `ScopedCredentialResolver.from_json` 이 빈 사상을 받는다(루프가 돌지 않는다). 어떤
  테넌트에도 범위 자격증명이 없다는 뜻이고, 그것을 요구하는 호출은 그 시점에 실패한다.
  ⚠️ 조립은 통과하고 호출은 실패한다 — 그 구별이 의도다.

## 쓰는 법

    uv run python scripts/ops/seed_structural_config.py
"""

from __future__ import annotations

import json
import os
import subprocess

PROJECT = os.environ.get("GCP_PROJECT_ID", "").strip()

#: (시크릿 이름, 값, 왜 이 값인가)
STRUCTURAL: tuple[tuple[str, str, str], ...] = (
    (
        "mcp-manifest-json",
        json.dumps({"version": "1", "servers": []}, separators=(",", ":")),
        "명시적 빈 허용목록. prod 단정을 약화시키지 않고 만족시킨다",
    ),
    (
        "storeos-scoped-credentials-json",
        "{}",
        "범위 자격증명 없음. 요구하는 호출은 그 시점에 실패한다",
    ),
)


def has_version(name: str) -> bool:
    result = subprocess.run(
        ["gcloud", "secrets", "versions", "list", name, f"--project={PROJECT}", "--format=json"],
        capture_output=True,
        text=True,
        shell=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode != 0:
        return False
    try:
        return any(v.get("state") == "ENABLED" for v in json.loads(result.stdout or "[]"))
    except json.JSONDecodeError:
        return False


def put(name: str, value: str) -> None:
    result = subprocess.run(
        ["gcloud", "secrets", "versions", "add", name, f"--project={PROJECT}", "--data-file=-"],
        input=value.encode("utf-8"),
        capture_output=True,
        shell=True,
    )
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", errors="replace")[:300]
        raise SystemExit(f"🔴 {name} 을 넣지 못했다: {detail}")


def main() -> int:
    if not PROJECT:
        raise SystemExit("GCP_PROJECT_ID must name an approved deployment project")
    for name, value, why in STRUCTURAL:
        if has_version(name):
            print(f"  {name:34s} 이미 값이 있다 — 건너뛴다")
            continue
        put(name, value)
        print(f"  {name:34s} {value}")
        print(f"  {'':34s} → {why}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
