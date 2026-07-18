from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from src.infrastructure.persistence.lab01_rules import (
    LAB01_REQUIREMENTS,
    LAB01_REVIEW_PATHS,
    lab01_approval_signing_payload,
    load_reviewed_lab01_bundle,
    review_target_sha256,
)

ROOT = Path(__file__).resolve().parents[3]
PACKAGE = ROOT / "docs/release/lab01/2026-review-package.json"


def test_2026_review_package_contains_official_rates_and_holidays():
    package = json.loads(PACKAGE.read_text(encoding="utf-8"))

    assert package["status"] == "pending_independent_labor_review"
    assert (
        package["rate_set"]
        | {
            "pension_rate": 0.0475,
            "health_rate": 0.03595,
            "employment_rate": 0.009,
            "minimum_wage_hourly": 10320,
        }
        == package["rate_set"]
    )
    dates = {row[0] for row in package["holiday_calendar"]}
    assert {"2026-03-02", "2026-05-25", "2026-06-03", "2026-08-17", "2026-10-05"} <= dates
    assert all(source["url"].startswith("https://") for source in package["official_sources"])


def test_seed_drafts_are_bound_to_review_package_digest():
    digest = hashlib.sha256(PACKAGE.read_bytes()).hexdigest()
    for relative in (
        "src/infrastructure/persistence/seeds/labor_rate_set_2026.sql",
        "src/infrastructure/persistence/seeds/holiday_calendar_2026.sql",
    ):
        assert digest in (ROOT / relative).read_text(encoding="utf-8")


def test_review_artifacts_are_checkout_invariant_lf_bytes():
    # byte-digest(Ed25519 사인오프) 대상은 체크아웃 불변이어야 한다 — Windows autocrlf가
    # CRLF로 체크아웃하면 review_target_sha256·seed 고정 digest가 전부 어긋난다.
    # .gitattributes의 eol=lf 고정이 이 불변식을 보장한다(2026-07-18).
    for relative in (*LAB01_REVIEW_PATHS, "docs/release/lab01/2026-approval.json.example"):
        assert b"\r\n" not in (ROOT / relative).read_bytes(), relative


def _reviewed_root(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    paths = []
    for relative in LAB01_REVIEW_PATHS:
        destination = tmp_path / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes((ROOT / relative).read_bytes())
        paths.append(destination)
    approval = {
        "schema_version": 2,
        "status": "approved",
        "reviewed_by": "Independent Reviewer",
        "reviewer_credential_ref": "firm-license:123",
        "reviewed_at": "2026-07-13T10:00:00+09:00",
        "reviewed_commit_sha": "a" * 40,
        "review_target_sha256": review_target_sha256(paths, root=tmp_path),
        "approved_requirements": sorted(LAB01_REQUIREMENTS),
        "signature_algorithm": "Ed25519",
        "reviewer_key_id": "labor-reviewer-test",
        "signature_base64": "",
    }
    private_key = Ed25519PrivateKey.generate()
    approval["signature_base64"] = base64.b64encode(
        private_key.sign(lab01_approval_signing_payload(approval))
    ).decode("ascii")
    approval_path = tmp_path / "docs/release/lab01/2026-approval.json"
    approval_path.write_text(json.dumps(approval), encoding="utf-8")
    return tmp_path, {
        "labor-reviewer-test": base64.b64encode(private_key.public_key().public_bytes_raw()).decode(
            "ascii"
        )
    }


def test_reviewed_bundle_requires_exact_human_evidence_and_normalizes_rules(tmp_path: Path):
    root, trusted_keys = _reviewed_root(tmp_path)

    bundle = load_reviewed_lab01_bundle(root, trusted_reviewer_keys=trusted_keys)

    assert bundle.effective_from.isoformat() == "2026-01-01"
    assert dict(bundle.rate_set)["minimum_wage_hourly"] == 10320
    assert len(bundle.holidays) == 21
    assert bundle.reviewer_credential_ref == "firm-license:123"
    assert bundle.reviewer_key_id == "labor-reviewer-test"
    assert bundle.review_target_sha256 == review_target_sha256(
        [root / relative for relative in LAB01_REVIEW_PATHS], root=root
    )
    assert (
        bundle.approval_file_sha256
        == hashlib.sha256((root / "docs/release/lab01/2026-approval.json").read_bytes()).hexdigest()
    )
    assert (
        bundle.package_sha256
        == hashlib.sha256(
            (root / "docs/release/lab01/2026-review-package.json").read_bytes()
        ).hexdigest()
    )

    approval_path = root / "docs/release/lab01/2026-approval.json"
    approval = json.loads(approval_path.read_text(encoding="utf-8"))
    approval["self_approved"] = True
    approval_path.write_text(json.dumps(approval), encoding="utf-8")
    with pytest.raises(RuntimeError, match="schema is not exact"):
        load_reviewed_lab01_bundle(root, trusted_reviewer_keys=trusted_keys)


def test_reviewed_bundle_rejects_tampered_or_untrusted_signature(tmp_path: Path):
    root, trusted_keys = _reviewed_root(tmp_path)
    approval_path = root / "docs/release/lab01/2026-approval.json"
    approval = json.loads(approval_path.read_text(encoding="utf-8"))
    approval["reviewed_by"] = "Forged Reviewer"
    approval_path.write_text(json.dumps(approval), encoding="utf-8")

    with pytest.raises(RuntimeError, match="signature verification failed"):
        load_reviewed_lab01_bundle(root, trusted_reviewer_keys=trusted_keys)
    with pytest.raises(RuntimeError, match="not in the trusted keyring"):
        load_reviewed_lab01_bundle(root, trusted_reviewer_keys={"other-key": "AA=="})
