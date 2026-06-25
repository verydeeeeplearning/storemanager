"""CredentialInjectingTransport — credential_ref→secret 주입 결정론 검증(네트워크 없음)."""

from src.infrastructure.drivers.base import DriverRequest, DriverResponse
from src.infrastructure.drivers.credential_transport import CredentialInjectingTransport


def _capture():
    seen: dict = {}

    def inner(request: DriverRequest) -> DriverResponse:
        seen["request"] = request
        return DriverResponse(status_code=200, body={"ok": True})

    return inner, seen


def test_resolves_ref_and_injects_param():
    inner, seen = _capture()
    t = CredentialInjectingTransport(
        inner,
        resolver=lambda ref: "REALKEY" if ref == "bizinfo_crtfc" else None,
        arg_key="crtfc_key",
        param_name="crtfcKey",
    )
    t(
        DriverRequest(
            target_host="www.bizinfo.go.kr",
            path="/uss/rss/bizinfoApi.do",
            params={"dataType": "json"},
            arguments={"crtfc_key": "bizinfo_crtfc"},
        )
    )
    req = seen["request"]
    assert req.params["crtfcKey"] == "REALKEY"  # 주입됨
    assert req.params["dataType"] == "json"  # 기존 param 유지
    assert req.arguments == {}  # 위임 단계 credential 미노출


def test_unknown_ref_injects_nothing():
    inner, seen = _capture()
    t = CredentialInjectingTransport(
        inner,
        resolver=lambda ref: None,
        arg_key="crtfc_key",
        param_name="crtfcKey",
    )
    t(
        DriverRequest(
            target_host="h",
            path="/p",
            params={},
            arguments={"crtfc_key": "unknown"},
        )
    )
    assert "crtfcKey" not in seen["request"].params
