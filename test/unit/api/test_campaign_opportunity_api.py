"""Typed F10 API contracts remain proposal-only and observational."""

from src.infrastructure.api.growth import (
    CampaignObservationListDTO,
    ManualCampaignResultBody,
    ManualCampaignResultDTO,
    create_growth_router,
)


def test_f10_router_methods_are_bounded_to_read_preview_and_manual_result() -> None:
    routes = {route.path: route.methods for route in create_growth_router(
        identity_resolver=None, service=None
    ).routes}
    assert routes["/v1/growth/campaign-opportunities"] == {"GET"}
    assert routes["/v1/growth/campaign-opportunities/{opportunity_id}/plans"] == {"POST"}
    assert routes[
        "/v1/growth/campaigns/{campaign_id}/manual-result-attestations"
    ] == {"POST"}
    assert routes["/v1/growth/campaigns/{campaign_id}/observations"] == {"GET"}


def test_manual_result_contract_never_renames_observed_sales_as_incremental() -> None:
    body = ManualCampaignResultBody.model_validate(
        {
            "plan_version_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
            "performed_at": "2026-07-14T18:00:00+09:00",
            "observation_start": "2026-07-14",
            "observation_end": "2026-07-14",
            "sends": 10,
            "deliveries": 9,
            "opt_outs": 1,
            "complaints": 0,
            "observed_sales_krw": 250000,
            "evidence_refs": ["manual:pos-closing-20260714"],
            "limitations": ["no_control_group"],
            "idempotency_key": "f10-manual-result-1",
        }
    )
    assert body.observed_sales_krw == 250000
    schemas = (
        ManualCampaignResultBody.model_json_schema(),
        ManualCampaignResultDTO.model_json_schema(),
        CampaignObservationListDTO.model_json_schema(),
    )
    assert all("incremental_sales" not in str(schema) for schema in schemas)
    observation = CampaignObservationListDTO(campaign_id="campaign", items=())
    assert observation.causal_claim_allowed is False
