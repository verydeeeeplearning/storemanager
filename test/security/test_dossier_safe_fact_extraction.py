import pytest
from pydantic import ValidationError
from src.infrastructure.api.grants import GrantDossierAnswersBody

pytestmark = [pytest.mark.security]


def test_dossier_answer_contract_accepts_only_safe_fact_refs_and_source_hashes() -> None:
    accepted = GrantDossierAnswersBody.model_validate(
        {
            "expected_version": 1,
            "answers": [
                {
                    "field": "employee_count",
                    "safe_fact_ref": "safe-fact:employee-count:sha256",
                    "source_sha256": "a" * 64,
                }
            ],
        }
    )
    assert accepted.answers[0].safe_fact_ref.startswith("safe-fact:")

    for unsafe_ref in ("raw:ssn:secret", "document:approved:raw", "plain-text"):
        with pytest.raises(ValidationError):
            GrantDossierAnswersBody.model_validate(
                {
                    "expected_version": 1,
                    "answers": [
                        {
                            "field": "employee_count",
                            "safe_fact_ref": unsafe_ref,
                            "source_sha256": "a" * 64,
                        }
                    ],
                }
            )


def test_dossier_answer_contract_has_no_raw_fact_escape_hatch() -> None:
    with pytest.raises(ValidationError):
        GrantDossierAnswersBody.model_validate(
            {
                "expected_version": 1,
                "answers": [
                    {
                        "field": "annual_revenue_krw",
                        "safe_fact_ref": "safe-fact:revenue:sha256",
                        "source_sha256": "b" * 64,
                        "raw_value": "50000000",
                    }
                ],
            }
        )
