"""Append one observed rejection without altering completed jobs or their costs."""

from datetime import datetime
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from src.infrastructure.okf.dossier_result_admission import DossierResultRejected


def record_dossier_result_rejection(
    cur: Any, row: dict[str, Any], rejection: DossierResultRejected, now: datetime
) -> None:
    observed = rejection.observed_digest or row["output_digest"]
    binding = (
        f"{row['tenant_id']}:{row['case_id']}:{row['job_id']}:{row['output_digest']}:"
        f"{rejection.reason}:{observed}"
    )
    rejection_id = str(uuid5(NAMESPACE_URL, "store-os:dossier-result-rejection:" + binding))
    cur.execute(
        "INSERT INTO grant_dossier_result_rejections(rejection_id,tenant_id,store_id,case_id,"
        "case_version,job_id,expected_digest,observed_digest,reason,observed_at) "
        "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
        (
            rejection_id,
            row["tenant_id"],
            row["store_id"],
            row["case_id"],
            row["version"],
            row["job_id"],
            row["output_digest"],
            observed,
            rejection.reason,
            now,
        ),
    )
