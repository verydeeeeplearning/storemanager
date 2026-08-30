"""로컬 파일 스토리지 — **개발·시연 전용** (PLAN_57 Phase 6).

## 🔴 왜 필요했나

`submit_manual_check` 는 스토리지가 없으면 **fail-closed** 로 거부한다(사진 없는 증빙은
증빙이 아니다). 그런데 `build_storage_adapter()` 는 Supabase 자격증명이 없으면 `None` 이라,
로컬에서는 직원 업로드 폼이 **항상 503** 이었다 — 즉 Phase 3 에서 만든 경로를 로컬에서
한 번도 실행해 볼 수 없었다. 시연은 실 DB 를 로컬에서 띄운다.

## 🔒 이 어댑터가 실물과 **같은 봉쇄 의미**를 갖게 한다

대역이 실물보다 관대하면 로컬에서 통과한 것이 배포에서 깨진다
([[narrow-test-runs-hide-broken-doubles]]). 그래서 여기서도:

* **덮어쓰지 않는다** — 이미 있는 키는 거부한다(append-only).
* **없는 키는 예외**다(`LookupError`). `b""` 를 돌려주면 인입이 빈 문서를 색인하고
  상태만 `processed` 가 된다 — 실패가 아니라 침묵이다.
* 키에 경로 탈출(`..`)이 있으면 거부한다.

## ⚠️ prod 에서는 조립되지 않는다

`build_storage_adapter()` 가 그 판정을 소유한다(`is_prod` + 명시 env). 이 모듈 자체는
어디서 쓰이는지 모르므로, 여기서 환경을 다시 판정하지 않는다 — 두 곳에서 판정하면
언젠가 갈리고, 갈린 쪽이 맞는지 알 방법이 없다.
"""

from __future__ import annotations

from pathlib import Path


class LocalFileStorage:
    """`StoragePort` 구현 — 키를 디렉터리 아래 파일 하나로 둔다."""

    def __init__(self, root: Path) -> None:
        self._root = root
        self._root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        # 🔒 키는 `tenant/store/...` 형태라 구분자가 정상이다. 다만 `..` 는 **탈출**이다 —
        #    업로드 드라이버가 키를 만들지만, 그 사실에 기대지 않고 여기서도 막는다.
        if not key or key.startswith("/") or ".." in key.split("/"):
            raise ValueError(f"unsafe storage key: {key!r}")
        return self._root.joinpath(*key.split("/"))

    def put(self, key: str, data: bytes, *, content_type: str) -> str:
        target = self._path(key)
        if target.exists():
            # 🔒 실물(Supabase)도 append-only 다. 여기서 덮어쓰게 두면 로컬에서만 통과하는
            #    코드가 생긴다.
            raise FileExistsError(f"append-only storage cannot overwrite: {key}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return key

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def get(self, key: str) -> bytes:
        target = self._path(key)
        if not target.is_file():
            raise LookupError(key)
        return target.read_bytes()

    def signed_url(self, key: str, *, ttl_s: int = 3600) -> str:
        # ⚠️ 서명 URL 이라는 개념이 로컬에는 없다. **서명한 척하지 않는다** — 이 문자열이
        #    브라우저로 새어 나가면 즉시 눈에 띄어야 한다.
        return f"file://{self._path(key)}"
