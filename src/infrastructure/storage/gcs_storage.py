"""GCS 스토리지 어댑터 — StoragePort 구현 (PLAN_63 Phase D).

Supabase Storage 를 대체한다. 계약은 `SupabaseStorageAdapter` 와 **같아야 한다** — 소비자는
`StoragePort` 만 알고 어느 구현인지 모른다.

## 🔒 키 안전 규칙을 다시 쓰지 않는다

`_normalize_storage_key` 를 Supabase 어댑터에서 **가져다 쓴다.** 그 함수는 경로 탈출·인코딩
우회·테넌트 접두사 누락을 막는데, 구현이 둘이 되면 한쪽만 고쳐지고 그 차이는 보안 사고로만
드러난다. 규칙이 하나면 고치는 자리도 하나다.

## 🔴 서명 URL 이 이 어댑터에서 가장 미묘한 자리다

Cloud Run 의 서비스 계정에는 **개인키가 없다.** 따라서 로컬에서 서명할 수 없고, IAM 의
`signBlob` 을 거쳐야 한다. `generate_signed_url` 에 `service_account_email` 과 `access_token`
을 넘기면 클라이언트가 그 흐름을 대신 밟는다.

⚠️ 그러려면 그 서비스 계정에 자기 자신에 대한 `roles/iam.serviceAccountTokenCreator` 가
있어야 한다. 없으면 **업로드는 되는데 서명 URL 만 실패한다** — 부분 실패라 배포 직후에는
정상으로 보인다.

⚠️ 토큰은 만료된다. 그래서 서명할 때마다 갱신한다. 한 번 받아 두고 재사용하면 몇 시간 뒤부터
조용히 실패한다.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from src.infrastructure.storage.supabase_storage import _normalize_storage_key


class GcsStorageAdapter:
    """StoragePort — Google Cloud Storage. 버킷은 하나이고 테넌트 접두사는 키에 있다."""

    def __init__(
        self,
        *,
        bucket: str,
        project_id: str | None = None,
        client: Any = None,
        credentials: Any = None,
    ) -> None:
        self._bucket_name = bucket
        self._project_id = project_id
        self._client = client
        self._credentials = credentials

    # ── 연결 ────────────────────────────────────────────────────────────────
    def _gcs(self) -> Any:
        """클라이언트를 늦게 만든다. import 시점에 자격증명을 요구하지 않기 위해서다."""
        if self._client is None:
            from google.cloud import storage

            self._client = storage.Client(project=self._project_id)
        return self._client

    def _blob(self, key: str) -> Any:
        return self._gcs().bucket(self._bucket_name).blob(key)

    # ── StoragePort ─────────────────────────────────────────────────────────
    def put(self, key: str, data: bytes, *, content_type: str) -> str:
        """오브젝트를 올리고 키를 돌려준다. 테넌트 접두사는 호출자가 붙인다."""
        from google.api_core import exceptions as gcs_errors

        safe_key = _normalize_storage_key(key)
        try:
            self._blob(safe_key).upload_from_string(
                data, content_type=content_type, if_generation_match=0
            )
        except gcs_errors.PreconditionFailed as exc:
            raise FileExistsError(f"append-only storage cannot overwrite: {safe_key}") from exc
        return safe_key

    def get(self, key: str) -> bytes:
        """원본 바이트. 없으면 `LookupError` — **빈 바이트가 아니다.**

        🔒 Supabase 어댑터의 같은 메서드가 이유를 적어 두었다: 여기서 조용히 `b""` 를 주면
        인입 워커가 빈 문서를 색인하고 잡은 `processed` 로 끝난다. 검색에는 안 잡히는데
        상태는 성공이므로 아무 신호도 나지 않는다.
        """
        from google.api_core import exceptions as gcs_errors

        safe_key = _normalize_storage_key(key)
        try:
            return bytes(self._blob(safe_key).download_as_bytes())
        except gcs_errors.NotFound as exc:
            raise LookupError(f"storage object not found: {safe_key}") from exc

    def exists(self, key: str) -> bool:
        return bool(self._blob(_normalize_storage_key(key)).exists())

    def signed_url(self, key: str, *, ttl_s: int = 3600) -> str:
        """만료 시각이 붙은 서명 URL. 비공개 버킷을 한시적으로 공유한다."""
        safe_key = _normalize_storage_key(key)
        blob = self._blob(safe_key)
        email, token = self._signing_identity()
        if email is None:
            # 개인키를 들고 있는 자격증명이다(로컬 서비스 계정 키 파일 등). 직접 서명한다.
            return str(
                blob.generate_signed_url(
                    version="v4", expiration=timedelta(seconds=ttl_s), method="GET"
                )
            )
        return str(
            blob.generate_signed_url(
                version="v4",
                expiration=timedelta(seconds=ttl_s),
                method="GET",
                service_account_email=email,
                access_token=token,
            )
        )

    # ── 서명 신원 ───────────────────────────────────────────────────────────
    def _signing_identity(self) -> tuple[str | None, str | None]:
        """`(서비스계정 이메일, 액세스 토큰)`. 직접 서명이 가능하면 `(None, None)`.

        ⚠️ **매번 갱신한다.** 토큰은 만료되므로 한 번 받아 재사용하면 몇 시간 뒤부터 서명이
        조용히 실패한다. 갱신 비용은 메타데이터 서버 호출 한 번이고, 실패의 대가보다 싸다.
        """
        import google.auth
        import google.auth.transport.requests

        credentials = self._credentials
        if credentials is None:
            credentials, _ = google.auth.default()

        # 개인키를 들고 있으면 클라이언트가 알아서 서명한다. IAM 을 거칠 필요가 없다.
        if getattr(credentials, "signer_email", None) and hasattr(credentials, "signer"):
            return None, None

        credentials.refresh(google.auth.transport.requests.Request())
        email = getattr(credentials, "service_account_email", None)
        if not email:
            raise RuntimeError(
                "GCS 서명 URL 에는 서비스 계정 신원이 필요하다. "
                "이 런타임의 자격증명에는 개인키도 service_account_email 도 없다"
            )
        return str(email), str(credentials.token)
