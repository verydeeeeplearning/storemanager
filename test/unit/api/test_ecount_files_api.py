"""P71-F050 위의 이카운트 재고 파일 미리보기 API.

미리보기는 DB를 읽지도 쓰지도 않는다. 확정은 기존 `POST /v1/inventory/snapshots`(sourceMode CSV)가
맡으므로, 이 API는 그 본문에 넣을 줄 후보와 멱등 키를 돌려준다. 확인하는 것:

1. 기본 열 이름은 추정으로 표시되고, 열을 지정하면 `custom`으로 바뀐다.
2. 파일에 없는 단가와 일 사용량은 지어내지 않고 경고로 알린다.
3. 오류 행은 확정 후보에서 빠지고 `can_apply`가 거짓이 되지는 않으나 오류 개수가 드러난다.
4. 직원과 다른 매장의 신원은 403이다. 파일이 아닌 본문, 너무 큰 본문, 모르는 필드는 422다.
"""

from __future__ import annotations

import base64

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.ecount_files import create_ecount_files_router

STORE = "11111111-1111-4111-8111-111111111111"
OTHER_STORE = "22222222-2222-4222-8222-222222222222"
GOOD = "품목코드,재고수량,단위,단가\nbeans,12,kg,1000\nmilk,30,L,2000\n"


@pytest.fixture
def client():
    identities = {
        "owner": ProductIdentity("t1", "owner-1", "owner", STORE),
        "wide": ProductIdentity("t1", "hq-1", "hq_admin", None),
        "staff": ProductIdentity("t1", "staff-1", "staff", STORE),
        "auditor": ProductIdentity("t1", "audit-1", "auditor", STORE),
    }
    app = FastAPI()
    app.include_router(
        create_ecount_files_router(identity_resolver=lambda token: identities[token])
    )
    return TestClient(app)


def _body(text: str | bytes = GOOD, **overrides):
    raw = text.encode("utf-8") if isinstance(text, str) else text
    return {
        "store_id": STORE,
        "file_name": "재고.csv",
        "content_base64": base64.b64encode(raw).decode(),
    } | overrides


def _post(client, body, token="owner"):
    return client.post(
        "/v1/inventory/ecount-file-preview", headers={"Authorization": f"Bearer {token}"}, json=body
    )


def test_assumed_headers_preview_gives_snapshot_lines_and_a_stable_idempotency_key(client):
    response = _post(client, _body())
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "previewed"
    data = response.json()["item"]
    assert data["format_key"] == "ecount-inventory-csv-v1"
    assert data["mapping_basis"] == "assumed_headers" and data["headers_assumed"] is True
    assert data["counts"] == {"total": 2, "valid": 2, "invalid": 0}
    request = data["snapshot_request"]
    assert request["sourceMode"] == "CSV"
    assert request["sourceWatermark"].startswith("ecount-file:")
    assert request["idempotencyKey"] == f"ecount-file:{STORE}:{data['file_sha256']}"
    assert [line["sku"] for line in request["lines"]] == ["beans", "milk"]
    assert request["lines"][0] == {
        "sku": "beans",
        "quantity": 12,
        "unit": "kg",
        "dailyUsageUnits": 0,
        "unitCostKrw": 1000,
        "confidence": 0.5,
    }
    assert "daily_usage_missing" in data["warnings"] and "unit_cost_missing" not in data["warnings"]
    assert data["default_headers"]["item_code"] == "품목코드"
    again = _post(client, _body()).json()["item"]
    assert again["approval_digest"] == data["approval_digest"]
    assert again["snapshot_request"]["idempotencyKey"] == request["idempotencyKey"]


def test_unknown_headers_need_a_mapping_and_a_mapping_marks_it_custom(client):
    raw = "자재,현재고,단위명\nbeans,12,kg\n"
    blocked = _post(client, _body(raw)).json()["item"]
    assert "mapping_required" in blocked["file_errors"]
    assert blocked["snapshot_request"] is None and blocked["can_apply"] is False
    assert blocked["headers"] == ["자재", "현재고", "단위명"]
    mapping = {"item_code": "자재", "quantity": "현재고", "unit": "단위명"}
    mapped = _post(client, _body(raw, column_mapping=mapping)).json()["item"]
    assert mapped["mapping_basis"] == "custom" and mapped["headers_assumed"] is False
    assert mapped["can_apply"] is True and mapped["snapshot_request"]["lines"][0]["sku"] == "beans"
    assert {"unit_cost_missing", "daily_usage_missing"} <= set(mapped["warnings"])


def test_invalid_rows_are_left_out_of_the_candidate_lines_and_reported(client):
    raw = "품목코드,재고수량,단위\nbeans,12,kg\nmilk,1.5,L\ntea,-1,box\n"
    data = _post(client, _body(raw)).json()["item"]
    assert data["counts"] == {"total": 3, "valid": 1, "invalid": 2}
    assert [line["sku"] for line in data["snapshot_request"]["lines"]] == ["beans"]
    assert [row["error_codes"] for row in data["rows"]] == [
        [],
        ["quantity_not_integer"],
        ["quantity_negative"],
    ]
    assert data["can_apply"] is True and data["invalid_rows_excluded"] == 2


def test_a_file_with_no_valid_row_cannot_be_applied(client):
    data = _post(client, _body("품목코드,재고수량,단위\nbeans,x,kg\n")).json()["item"]
    assert data["can_apply"] is False and data["snapshot_request"] is None


@pytest.mark.security
def test_roles_scope_and_input_validation(client):
    assert _post(client, _body(), "staff").status_code == 403
    assert _post(client, _body(), "auditor").status_code == 403
    assert _post(client, _body(store_id=OTHER_STORE), "owner").status_code == 403
    assert _post(client, _body(store_id=OTHER_STORE), "wide").status_code == 200
    assert client.post("/v1/inventory/ecount-file-preview", json=_body()).status_code in {401, 403}
    assert _post(client, _body(content_base64="***not base64***")).status_code == 422
    assert _post(client, _body(extra_field=1)).status_code == 422
    assert _post(client, _body(store_id="nope")).status_code == 422
    assert _post(client, _body(column_mapping={"nope": "품목코드"})).status_code == 422
    assert _post(client, _body(column_mapping={"item_code": "없는열"})).status_code == 422
    huge = {"store_id": STORE, "content_base64": "A" * (2 * 1024 * 1024)}
    assert _post(client, huge).status_code == 422
