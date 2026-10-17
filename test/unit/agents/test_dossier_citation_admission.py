"""내부 근거 ref와 초안의 공식 URL 인용은 별도 계약입니다."""

from src.infrastructure.agents.dossier_result_projection import _citation_refs


def test_internal_fact_sources_never_enter_the_artifact_url_citation_allowlist():
    projection = {
        "citation_refs": ["https://official.example/notice", "safe-fact:internal"],
        "facts": [
            {"citation_ref": "safe-fact:store-profile:internal"},
            {"citation_ref": "https://official.example/legacy-fact"},
            {"citation_ref": "https:/missing-host"},
        ],
    }
    assert _citation_refs(projection) == {
        "https://official.example/notice",
        "https://official.example/legacy-fact",
    }
