"""Validate and atomically provision independently reviewed LAB-01 rule data."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import math
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

ROOT = Path(__file__).resolve().parents[3]
LAB01_REQUIREMENTS = frozenset({"lab01_calc_accuracy", "lab01_eligibility_exposure"})
LAB01_REVIEW_PATHS = (
    "docs/release/lab01/2026-review-package.json",
    "src/domain/entities/payroll.py",
    "src/domain/services/labor_payroll.py",
    "src/domain/services/labor_eligibility.py",
    "src/domain/services/labor_headcount.py",
    "src/application/use_cases/run_payroll.py",
    "src/application/use_cases/run_labor_eligibility.py",
    "src/infrastructure/api/operations.py",
    "src/infrastructure/persistence/lab01_rules.py",
    "src/infrastructure/persistence/migrations/0008_lab01.sql",
    "src/infrastructure/persistence/migrations/0013_lab01_calc_accuracy.sql",
    "src/infrastructure/persistence/migrations/0037_lab01_review_provenance.sql",
    "src/infrastructure/persistence/seeds/labor_rate_set_2026.sql",
    "src/infrastructure/persistence/seeds/holiday_calendar_2026.sql",
)

_APPROVAL_KEYS = frozenset(
    {
        "schema_version",
        "status",
        "reviewed_by",
        "reviewer_credential_ref",
        "reviewed_at",
        "reviewed_commit_sha",
        "review_target_sha256",
        "approved_requirements",
        "signature_algorithm",
        "reviewer_key_id",
        "signature_base64",
    }
)
_PACKAGE_KEYS = frozenset(
    {
        "schema_version",
        "package_id",
        "status",
        "effective_from",
        "effective_to",
        "rate_set",
        "holiday_calendar",
        "official_sources",
        "golden_vectors",
        "required_independent_approvals",
    }
)
_NUMERIC_RATE_COLUMNS = (
    "pension_rate",
    "health_rate",
    "employment_rate",
    "long_term_care_rate",
    "overtime_premium",
    "night_premium",
    "holiday_premium",
    "weekly_holiday_threshold_hours",
    "daily_regular_hours",
    "annual_leave_min_attendance_rate",
)
_INTEGER_RATE_COLUMNS = ("minimum_wage_hourly", "severance_min_service_days")
_RATE_COLUMNS = (*_NUMERIC_RATE_COLUMNS, *_INTEGER_RATE_COLUMNS)
_FRACTION_RATE_COLUMNS = frozenset(
    {
        "pension_rate",
        "health_rate",
        "employment_rate",
        "long_term_care_rate",
        "overtime_premium",
        "night_premium",
        "holiday_premium",
        "annual_leave_min_attendance_rate",
    }
)
_PROVISION_LOCK_ID = 7_120_260_736
_SOURCE_URL = (
    "https://github.com/verydeeeeplearning/storemanager/blob/"
    "{commit}/docs/release/lab01/2026-review-package.json"
)


@dataclass(frozen=True)
class ReviewedLab01Bundle:
    effective_from: date
    effective_to: date
    rate_set: tuple[tuple[str, Decimal | int], ...]
    holidays: tuple[tuple[date, str, str], ...]
    reviewed_by: str
    reviewed_at: datetime
    reviewed_commit_sha: str
    reviewer_credential_ref: str
    reviewer_key_id: str
    review_target_sha256: str
    approval_file_sha256: str
    package_sha256: str


def review_target_sha256(paths: list[Path], *, root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(paths, key=lambda item: item.relative_to(root).as_posix()):
        relative = path.relative_to(root).as_posix()
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def lab01_trusted_reviewer_keys(
    env: Mapping[str, str] = os.environ,
) -> dict[str, str]:
    """Parse the deploy-pinned Ed25519 reviewer keyring without accepting defaults."""

    source = env.get("LAB01_TRUSTED_REVIEWER_KEYS_JSON", "")
    try:
        value = json.loads(source)
    except json.JSONDecodeError as exc:
        raise RuntimeError("LAB-01 trusted reviewer keyring is invalid") from exc
    if (
        not isinstance(value, dict)
        or not value
        or any(not isinstance(key, str) or not key.strip() for key in value)
        or any(not isinstance(item, str) or not item for item in value.values())
    ):
        raise RuntimeError("LAB-01 trusted reviewer keyring is invalid")
    return dict(value)


def lab01_approval_signing_payload(approval: Mapping[str, Any]) -> bytes:
    """Return the canonical detached-signature payload for an approval document."""

    unsigned = {key: value for key, value in approval.items() if key != "signature_base64"}
    return json.dumps(
        unsigned,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def _verify_approval_signature(
    approval: Mapping[str, Any], trusted_reviewer_keys: Mapping[str, str]
) -> None:
    key_id = approval.get("reviewer_key_id")
    if approval.get("signature_algorithm") != "Ed25519" or not isinstance(key_id, str):
        raise RuntimeError("LAB-01 approval signature metadata is invalid")
    encoded_key = trusted_reviewer_keys.get(key_id)
    if not isinstance(encoded_key, str):
        raise RuntimeError("LAB-01 approval signer is not in the trusted keyring")
    try:
        public_key = base64.b64decode(encoded_key, validate=True)
        signature = base64.b64decode(str(approval.get("signature_base64", "")), validate=True)
        if len(public_key) != 32 or len(signature) != 64:
            raise ValueError
        Ed25519PublicKey.from_public_bytes(public_key).verify(
            signature, lab01_approval_signing_payload(approval)
        )
    except (binascii.Error, InvalidSignature, TypeError, ValueError) as exc:
        raise RuntimeError("LAB-01 approval signature verification failed") from exc


def _load_approval(
    root: Path, trusted_reviewer_keys: Mapping[str, str]
) -> tuple[dict[str, Any], datetime, bytes]:
    path = root / "docs/release/lab01/2026-approval.json"
    review_paths = [root / relative for relative in LAB01_REVIEW_PATHS]
    if not path.is_file() or not all(item.is_file() for item in review_paths):
        raise RuntimeError("LAB-01 approval or exact review target is missing")
    try:
        source = path.read_bytes()
        approval = json.loads(source)
    except (json.JSONDecodeError, OSError) as exc:
        raise RuntimeError("LAB-01 approval is not valid JSON") from exc
    if not isinstance(approval, dict) or frozenset(approval) != _APPROVAL_KEYS:
        raise RuntimeError("LAB-01 approval schema is not exact")

    reviewed_by = approval["reviewed_by"]
    credential = approval["reviewer_credential_ref"]
    requirements = approval["approved_requirements"]
    try:
        reviewed_at = datetime.fromisoformat(str(approval["reviewed_at"]).replace("Z", "+00:00"))
    except ValueError as exc:
        raise RuntimeError("LAB-01 approval reviewed_at is invalid") from exc
    valid = (
        type(approval["schema_version"]) is int
        and approval["schema_version"] == 2
        and approval["status"] == "approved"
        and isinstance(reviewed_by, str)
        and reviewed_by == reviewed_by.strip()
        and bool(reviewed_by)
        and isinstance(credential, str)
        and credential == credential.strip()
        and bool(credential)
        and reviewed_at.tzinfo is not None
        and reviewed_at.utcoffset() is not None
        and isinstance(requirements, list)
        and len(requirements) == len(LAB01_REQUIREMENTS)
        and all(isinstance(item, str) for item in requirements)
        and frozenset(requirements) == LAB01_REQUIREMENTS
        and re.fullmatch(r"[0-9a-f]{40}", str(approval["reviewed_commit_sha"])) is not None
        and approval["review_target_sha256"] == review_target_sha256(review_paths, root=root)
    )
    if not valid:
        raise RuntimeError("LAB-01 approval does not match the exact review target")
    _verify_approval_signature(approval, trusted_reviewer_keys)
    return approval, reviewed_at, source


def lab01_approval_results(
    root: Path = ROOT,
    *,
    trusted_reviewer_keys: Mapping[str, str] | None = None,
) -> dict[str, bool]:
    try:
        keys = (
            lab01_trusted_reviewer_keys()
            if trusted_reviewer_keys is None
            else trusted_reviewer_keys
        )
        _load_approval(root, keys)
    except (KeyError, TypeError, RuntimeError, OSError, ValueError):
        return {requirement: False for requirement in LAB01_REQUIREMENTS}
    return {requirement: True for requirement in LAB01_REQUIREMENTS}


def _load_package(root: Path) -> tuple[dict[str, Any], bytes]:
    path = root / "docs/release/lab01/2026-review-package.json"
    try:
        source = path.read_bytes()
        package = json.loads(source)
    except (json.JSONDecodeError, OSError) as exc:
        raise RuntimeError("LAB-01 review package is not valid JSON") from exc
    if not isinstance(package, dict) or frozenset(package) != _PACKAGE_KEYS:
        raise RuntimeError("LAB-01 review package schema is not exact")
    return package, source


def load_reviewed_lab01_bundle(
    root: Path = ROOT,
    *,
    trusted_reviewer_keys: Mapping[str, str] | None = None,
) -> ReviewedLab01Bundle:
    keys = lab01_trusted_reviewer_keys() if trusted_reviewer_keys is None else trusted_reviewer_keys
    approval, reviewed_at, approval_source = _load_approval(root, keys)
    package, source = _load_package(root)
    try:
        effective_from = date.fromisoformat(package["effective_from"])
        effective_to = date.fromisoformat(package["effective_to"])
    except (TypeError, ValueError) as exc:
        raise RuntimeError("LAB-01 effective period is invalid") from exc
    if (
        type(package["schema_version"]) is not int
        or package["schema_version"] != 1
        or package["package_id"] != "lab01-kr-2026-v1"
        or package["status"] != "pending_independent_labor_review"
        or effective_from != date(2026, 1, 1)
        or effective_to != date(2026, 12, 31)
        or package["required_independent_approvals"] != sorted(LAB01_REQUIREMENTS)
    ):
        raise RuntimeError("LAB-01 review package identity or period is invalid")

    rates = package["rate_set"]
    if not isinstance(rates, dict) or frozenset(rates) != frozenset(_RATE_COLUMNS):
        raise RuntimeError("LAB-01 rate-set fields are invalid")
    normalized_rates: list[tuple[str, Decimal | int]] = []
    for name in _NUMERIC_RATE_COLUMNS:
        value = rates[name]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise RuntimeError(f"LAB-01 rate {name} is not numeric")
        numeric = float(value)
        if not math.isfinite(numeric) or numeric <= 0:
            raise RuntimeError(f"LAB-01 rate {name} is outside its allowed range")
        if name in _FRACTION_RATE_COLUMNS and numeric > 1:
            raise RuntimeError(f"LAB-01 rate {name} is outside its allowed range")
        normalized_rates.append((name, Decimal(str(value))))
    for name in _INTEGER_RATE_COLUMNS:
        value = rates[name]
        if type(value) is not int or value <= 0:
            raise RuntimeError(f"LAB-01 rate {name} must be a positive integer")
        normalized_rates.append((name, value))

    raw_holidays = package["holiday_calendar"]
    if not isinstance(raw_holidays, list) or not raw_holidays:
        raise RuntimeError("LAB-01 holiday calendar is empty or invalid")
    holidays: list[tuple[date, str, str]] = []
    holiday_keys: set[tuple[date, str]] = set()
    for raw in raw_holidays:
        if not isinstance(raw, list) or len(raw) != 3:
            raise RuntimeError("LAB-01 holiday row is invalid")
        raw_date, kind, label = raw
        try:
            calendar_date = date.fromisoformat(raw_date)
        except (TypeError, ValueError) as exc:
            raise RuntimeError("LAB-01 holiday date is invalid") from exc
        if (
            not effective_from <= calendar_date <= effective_to
            or not isinstance(kind, str)
            or kind not in {"public", "laborers_day"}
            or not isinstance(label, str)
            or not label.strip()
        ):
            raise RuntimeError("LAB-01 holiday row is outside the exact calendar")
        key = (calendar_date, kind)
        if key in holiday_keys:
            raise RuntimeError("LAB-01 holiday row is outside the exact calendar")
        holiday_keys.add(key)
        holidays.append((calendar_date, kind, label))

    sources = package["official_sources"]
    vectors = package["golden_vectors"]
    if (
        not isinstance(sources, list)
        or not sources
        or any(
            not isinstance(item, dict)
            or frozenset(item) != {"claim", "url"}
            or not isinstance(item["claim"], str)
            or not item["claim"].strip()
            or not isinstance(item["url"], str)
            or not item["url"].startswith("https://")
            for item in sources
        )
        or not isinstance(vectors, list)
        or not vectors
        or any(
            not isinstance(item, dict)
            or not isinstance(item.get("id"), str)
            or not item["id"].strip()
            for item in vectors
        )
    ):
        raise RuntimeError("LAB-01 official sources or golden vectors are invalid")

    return ReviewedLab01Bundle(
        effective_from=effective_from,
        effective_to=effective_to,
        rate_set=tuple(normalized_rates),
        holidays=tuple(holidays),
        reviewed_by=approval["reviewed_by"],
        reviewed_at=reviewed_at,
        reviewed_commit_sha=approval["reviewed_commit_sha"],
        reviewer_credential_ref=approval["reviewer_credential_ref"],
        reviewer_key_id=approval["reviewer_key_id"],
        review_target_sha256=approval["review_target_sha256"],
        approval_file_sha256=hashlib.sha256(approval_source).hexdigest(),
        package_sha256=hashlib.sha256(source).hexdigest(),
    )


def _drifted_fields(row: dict[str, Any], expected: dict[str, Any]) -> tuple[str, ...]:
    return tuple(name for name, value in expected.items() if row.get(name) != value)


def provision_reviewed_lab01_rules(dsn: str, bundle: ReviewedLab01Bundle) -> None:
    """Promote the reviewed global rule bundle once, rejecting all approved drift."""
    import psycopg
    from psycopg.rows import dict_row

    source_url = _SOURCE_URL.format(commit=bundle.reviewed_commit_sha)
    provenance = {
        "source_url": source_url,
        "source_sha256": bundle.package_sha256,
        "approval_file_sha256": bundle.approval_file_sha256,
        "review_target_sha256": bundle.review_target_sha256,
        "reviewer_credential_ref": bundle.reviewer_credential_ref,
        "reviewer_key_id": bundle.reviewer_key_id,
        "review_status": "approved",
        "reviewed_by": bundle.reviewed_by,
        "reviewed_at": bundle.reviewed_at,
    }
    with psycopg.connect(dsn, autocommit=True, row_factory=dict_row) as conn:
        with conn.transaction():
            role_row = conn.execute("SELECT current_user").fetchone()
            if role_row is None:
                raise RuntimeError("could not verify the LAB-01 provisioning role")
            role = role_row["current_user"]
            if str(role).casefold() in {"app", "authenticated"}:
                raise RuntimeError("LAB-01 reviewed rules require a migration/admin role")
            conn.execute("SELECT pg_advisory_xact_lock(%s)", (_PROVISION_LOCK_ID,))

            rate_rows = conn.execute(
                "SELECT * FROM labor_rate_set WHERE tenant_id IS NULL "
                "AND effective_from <= %s "
                "AND coalesce(effective_to, '9999-12-31') >= %s FOR UPDATE",
                (bundle.effective_to.isoformat(), bundle.effective_from.isoformat()),
            ).fetchall()
            unexpected_rates = [
                row["effective_from"]
                for row in rate_rows
                if row["effective_from"] != bundle.effective_from.isoformat()
            ]
            if unexpected_rates:
                raise RuntimeError(f"unexpected global LAB-01 rate sets: {unexpected_rates}")

            expected_rate = {
                "effective_to": bundle.effective_to.isoformat(),
                **dict(bundle.rate_set),
                **provenance,
            }
            rate_row = rate_rows[0] if rate_rows else None
            if rate_row is None:
                columns = ("effective_from", *expected_rate)
                conn.execute(
                    "INSERT INTO labor_rate_set (id, tenant_id, "
                    + ", ".join(columns)
                    + ") VALUES (gen_random_uuid(), NULL, "
                    + ", ".join("%s" for _ in columns)
                    + ")",
                    (bundle.effective_from.isoformat(), *expected_rate.values()),
                )
            elif rate_row["review_status"] == "approved":
                drift = _drifted_fields(rate_row, expected_rate)
                if drift:
                    raise RuntimeError(f"approved LAB-01 rate-set drift: {drift}")
            elif rate_row["review_status"] == "draft":
                assignments = ", ".join(f"{name} = %s" for name in expected_rate)
                result = conn.execute(
                    f"UPDATE labor_rate_set SET {assignments} "
                    "WHERE id = %s AND review_status = 'draft'",
                    (*expected_rate.values(), rate_row["id"]),
                )
                if result.rowcount != 1:
                    raise RuntimeError("LAB-01 rate-set draft promotion lost its lock")
            else:
                raise RuntimeError("retired LAB-01 rate-set cannot be promoted")

            expected_holidays = {
                (calendar_date, kind): {
                    "calendar_date": calendar_date,
                    "kind": kind,
                    "label": label,
                    **provenance,
                }
                for calendar_date, kind, label in bundle.holidays
            }
            holiday_rows = conn.execute(
                "SELECT * FROM holiday_calendar WHERE tenant_id IS NULL "
                "AND calendar_date BETWEEN %s AND %s FOR UPDATE",
                (bundle.effective_from, bundle.effective_to),
            ).fetchall()
            existing_holidays = {(row["calendar_date"], row["kind"]): row for row in holiday_rows}
            unexpected = sorted(set(existing_holidays) - set(expected_holidays))
            if unexpected:
                raise RuntimeError(f"unexpected global LAB-01 holidays: {unexpected}")

            for key, expected in expected_holidays.items():
                row = existing_holidays.get(key)
                if row is None:
                    columns = tuple(expected)
                    conn.execute(
                        "INSERT INTO holiday_calendar (id, tenant_id, "
                        + ", ".join(columns)
                        + ") VALUES (gen_random_uuid(), NULL, "
                        + ", ".join("%s" for _ in columns)
                        + ")",
                        tuple(expected.values()),
                    )
                elif row["review_status"] == "approved":
                    drift = _drifted_fields(row, expected)
                    if drift:
                        raise RuntimeError(f"approved LAB-01 holiday drift at {key}: {drift}")
                elif row["review_status"] == "draft":
                    update = {
                        name: value
                        for name, value in expected.items()
                        if name not in {"calendar_date", "kind"}
                    }
                    assignments = ", ".join(f"{name} = %s" for name in update)
                    result = conn.execute(
                        f"UPDATE holiday_calendar SET {assignments} "
                        "WHERE id = %s AND review_status = 'draft'",
                        (*update.values(), row["id"]),
                    )
                    if result.rowcount != 1:
                        raise RuntimeError("LAB-01 holiday draft promotion lost its lock")
                else:
                    raise RuntimeError(f"retired LAB-01 holiday cannot be promoted: {key}")
