"""PLAN_12~14/17 local growth drafts, consent-filtered previews, and scenarios.

Every handler uses the app role plus a transaction-local tenant GUC and rechecks
the caller's active store membership.  This module intentionally exposes no
Google/Meta/Kakao adapter, OAuth, publish, or send operation.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Any, Literal, NoReturn, cast
from uuid import UUID, uuid4

import jwt
from fastapi import APIRouter, HTTPException, Query, Request
from psycopg import Connection
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.application.use_cases.phase2_growth import (
    build_customer_segment,
    draft_review_reply,
    draft_sns_content,
    ingest_reviews,
    schedule_instagram,
    simulate_location_scenario,
)
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.phase2_growth import (
    BrandVoice,
    Campaign,
    Customer,
    LocationBrief,
    LocationFact,
    Review,
    ReviewPlatform,
    SnsDraft,
    make_location_brief,
)
from src.domain.errors import CrossTenantAccess, InvalidValue, PermissionDenied
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_log = logging.getLogger("storeos.api.growth")

ConnFactory = Callable[[], Connection]
IdentityResolver = Callable[[str], object]
_READ_ROLES = frozenset({"owner", "hq_admin", "store_manager", "auditor"})
_WRITE_ROLES = frozenset({"owner", "hq_admin", "store_manager"})


class GrowthConflict(Exception):
    """A request repeats a durable idempotency key."""


class GrowthNotFound(Exception):
    """A local growth record is absent from the caller's tenant scope."""


class BrandVoiceBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    tone: str = Field(min_length=1, max_length=300)
    signature: str = Field(min_length=1, max_length=300)


class ReviewInputBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")
    source_review_id: str = Field(alias="sourceReviewId", min_length=1, max_length=300)
    platform: Literal["google", "naver", "kakao", "baemin"]
    rating: int = Field(ge=1, le=5)
    text: str = Field(min_length=1, max_length=10_000)
    metadata: dict[str, Any] = Field(default_factory=dict)
    captured_at: datetime | None = Field(default=None, alias="capturedAt")

    @field_validator("captured_at")
    @classmethod
    def _captured_at_is_aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("capturedAt must be timezone-aware")
        return value


class ReviewIngestBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    reviews: list[ReviewInputBody] = Field(min_length=1, max_length=100)


class SocialDraftBody(BrandVoiceBody):
    store_id: UUID = Field(alias="storeId")
    subject: str = Field(min_length=1, max_length=1_000)
    hashtags: list[str] = Field(default_factory=list, max_length=30)
    suggested_hour: int = Field(default=18, alias="suggestedHour", ge=0, le=23)
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=200)


class SocialScheduleBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    account_id: str = Field(alias="accountId", min_length=1, max_length=300)
    consent_ref: str = Field(alias="consentRef", min_length=1, max_length=500)
    scheduled_at: datetime = Field(alias="scheduledAt")

    @field_validator("scheduled_at")
    @classmethod
    def _scheduled_at_is_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("scheduledAt must be timezone-aware")
        return value


class CustomerBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")
    customer_ref: str = Field(alias="customerRef", min_length=1, max_length=300)
    visits: int = Field(ge=0)
    consent_id: UUID | None = Field(default=None, alias="consentId")
    opted_out: bool = Field(default=False, alias="optedOut")
    sends_in_period: int = Field(default=0, alias="sendsInPeriod", ge=0)


class CustomerSegmentBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")
    name: str = Field(min_length=1, max_length=300)
    purpose: str = Field(default="marketing", min_length=1, max_length=100)
    min_visits: int = Field(alias="minVisits", ge=0)
    frequency_cap: int = Field(alias="frequencyCap", ge=1)


class CampaignBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")
    segment_id: UUID = Field(alias="segmentId")
    name: str = Field(min_length=1, max_length=300)
    template_id: str = Field(alias="templateId", min_length=1, max_length=300)
    message: str = Field(min_length=1, max_length=4_000)
    frequency_cap: int = Field(alias="frequencyCap", ge=1)
    template_approved: bool = Field(default=False, alias="templateApproved")
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=200)


class LocationFactBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    address: str = Field(min_length=1, max_length=500)
    competitor_count: int = Field(alias="competitorCount", ge=0)
    footfall_per_day: int = Field(alias="footfallPerDay", ge=0)
    households: int = Field(ge=0)
    avg_rent_krw: int = Field(alias="avgRentKrw", ge=0)
    source: str = Field(min_length=1, max_length=300)


class LocationBriefBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")
    facts: list[LocationFactBody] = Field(min_length=1, max_length=100)


class LocationScenarioBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    conversion_rate: float = Field(alias="conversionRate", ge=0, le=1)
    average_ticket_krw: int = Field(alias="averageTicketKrw", gt=0)
    open_days: int = Field(alias="openDays", gt=0)
    variable_cost_rate: float = Field(alias="variableCostRate", ge=0, le=1)


class PostgresGrowthService:
    """RLS-backed persistence for local-only PLAN_12~14/17 workflows."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    @staticmethod
    def _require_role(identity: ProductIdentity, roles: frozenset[str]) -> None:
        if identity.role not in roles:
            raise PermissionDenied(f"role={identity.role!r} is not permitted")

    @staticmethod
    def _store_access(
        cur: Any, identity: ProductIdentity, requested_store_id: str | None = None
    ) -> tuple[str, ...]:
        cur.execute(
            "SELECT store_id FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
            "AND role=%s AND status='active' FOR SHARE",
            (identity.tenant_id, identity.actor_id, identity.role),
        )
        rows = cur.fetchall()
        if not rows:
            raise PermissionDenied("active tenant membership is required")
        tenant_wide = identity.role == "hq_admin"
        allowed = tuple(
            sorted({str(row["store_id"]) for row in rows if row["store_id"] is not None})
        )
        if not tenant_wide and not allowed:
            raise PermissionDenied("active store membership is required")
        if requested_store_id is not None:
            if not tenant_wide and requested_store_id not in allowed:
                raise PermissionDenied("store is outside the active membership scope")
            cur.execute(
                "SELECT 1 FROM stores WHERE tenant_id=%s AND id=%s FOR SHARE",
                (identity.tenant_id, requested_store_id),
            )
            if cur.fetchone() is None:
                raise PermissionDenied("store is outside the tenant scope")
            return (requested_store_id,)
        if tenant_wide:
            cur.execute(
                "SELECT id::text AS id FROM stores WHERE tenant_id=%s ORDER BY id",
                (identity.tenant_id,),
            )
            return tuple(row["id"] for row in cur.fetchall())
        return allowed

    @staticmethod
    def _review_from_row(row: dict[str, Any]) -> Review:
        return Review(
            str(row["tenant_id"]),
            str(row["store_id"]),
            str(row["source_row_id"] or row["id"]),
            cast(ReviewPlatform, str(row["platform"])),
            int(row["rating"]),
            str(row["body"]),
        )

    @staticmethod
    def _active_customer_rows(
        cur: Any,
        identity: ProductIdentity,
        store_id: str,
        *,
        profile_ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        if profile_ids == []:
            return []
        where = "profile.tenant_id=%s AND profile.store_id=%s"
        params: list[Any] = [identity.tenant_id, store_id]
        if profile_ids is not None:
            where += " AND profile.id=ANY(%s::uuid[])"
            params.append(profile_ids)
        cur.execute(
            "SELECT profile.id::text AS profile_id, profile.customer_ref, profile.visits, "
            "profile.opted_out, profile.sends_in_period, "
            "CASE WHEN profile.consent_record_id IS NOT NULL AND EXISTS ("
            "SELECT 1 FROM consent_records consent "
            "WHERE consent.tenant_id=profile.tenant_id "
            "AND consent.id=profile.consent_record_id "
            "AND consent.subject_id=profile.customer_ref "
            "AND consent.purpose='marketing' "
            "AND consent.channel='kakao_friendtalk' "
            "AND consent.status='granted') "
            "THEN profile.consent_record_id::text ELSE '' END AS consent_ref "
            "FROM customer_profiles profile WHERE " + where + " ORDER BY profile.customer_ref",
            params,
        )
        return [dict(row) for row in cur.fetchall()]

    @staticmethod
    def _customer_from_row(tenant_id: str, row: dict[str, Any]) -> Customer:
        return Customer(
            tenant_id,
            str(row["customer_ref"]),
            int(row["visits"]),
            str(row["consent_ref"]),
            bool(row["opted_out"]),
            int(row["sends_in_period"]),
        )

    def ingest_review_batch(
        self, identity: ProductIdentity, *, reviews: list[ReviewInputBody]
    ) -> list[dict[str, Any]]:
        self._require_role(identity, _WRITE_ROLES)
        parsed = tuple(
            Review(
                identity.tenant_id,
                str(item.store_id),
                item.source_review_id,
                item.platform,
                item.rating,
                item.text,
            )
            for item in reviews
        )
        unique = ingest_reviews(identity.tenant_id, parsed)
        body_by_key = {(item.platform, item.source_review_id): item for item in reviews}
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                persisted: list[dict[str, Any]] = []
                for review in unique:
                    item = body_by_key[(review.platform, review.review_id)]
                    self._store_access(cur, identity, review.store_id)
                    cur.execute(
                        "INSERT INTO reviews("
                        "id, tenant_id, store_id, platform, body, rating, source_row_id, "
                        "captured_at, metadata) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                        "ON CONFLICT ON CONSTRAINT reviews_platform_source_row_id_key "
                        "DO UPDATE SET body=EXCLUDED.body, rating=EXCLUDED.rating, "
                        "captured_at=EXCLUDED.captured_at, metadata=EXCLUDED.metadata "
                        "RETURNING *",
                        (
                            str(uuid4()),
                            identity.tenant_id,
                            review.store_id,
                            review.platform,
                            review.text,
                            review.rating,
                            review.review_id,
                            item.captured_at,
                            Jsonb(item.metadata),
                        ),
                    )
                    row = cur.fetchone()
                    assert row is not None
                    persisted.append(_review_item(dict(row)))
                return persisted

    def list_reviews(self, identity: ProductIdentity, *, store_id: str) -> list[dict[str, Any]]:
        self._require_role(identity, _READ_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                cur.execute(
                    "SELECT * FROM reviews WHERE tenant_id=%s AND store_id=%s "
                    "ORDER BY captured_at DESC NULLS LAST, id DESC LIMIT 100",
                    (identity.tenant_id, store_id),
                )
                return [_review_item(dict(row)) for row in cur.fetchall()]

    def create_review_reply(
        self, identity: ProductIdentity, *, review_id: str, voice: BrandVoice
    ) -> dict[str, Any]:
        self._require_role(identity, _WRITE_ROLES)
        if voice.tenant_id != identity.tenant_id:
            raise CrossTenantAccess("brand voice tenant mismatch")
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM reviews WHERE tenant_id=%s AND id=%s FOR SHARE",
                    (identity.tenant_id, review_id),
                )
                review_row = cur.fetchone()
                if review_row is None:
                    raise GrowthNotFound("review does not exist")
                raw_review = dict(review_row)
                self._store_access(cur, identity, str(raw_review["store_id"]))
                reply = draft_review_reply(
                    identity.tenant_id, self._review_from_row(raw_review), voice
                )
                cur.execute(
                    "INSERT INTO review_replies("
                    "id, tenant_id, store_id, review_id, draft, status, published_at) "
                    "VALUES (%s,%s,%s,%s,%s,'draft',NULL) RETURNING *",
                    (
                        str(uuid4()),
                        identity.tenant_id,
                        raw_review["store_id"],
                        review_id,
                        reply.draft,
                    ),
                )
                row = cur.fetchone()
                assert row is not None
                return _review_reply_item(dict(row))

    def list_review_replies(
        self, identity: ProductIdentity, *, store_id: str
    ) -> list[dict[str, Any]]:
        self._require_role(identity, _READ_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                cur.execute(
                    "SELECT * FROM review_replies WHERE tenant_id=%s AND store_id=%s "
                    "ORDER BY id DESC LIMIT 100",
                    (identity.tenant_id, store_id),
                )
                return [_review_reply_item(dict(row)) for row in cur.fetchall()]

    def create_social_draft(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        voice: BrandVoice,
        subject: str,
        hashtags: list[str],
        suggested_hour: int,
        idempotency_key: str,
    ) -> dict[str, Any]:
        self._require_role(identity, _WRITE_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        try:
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    self._store_access(cur, identity, store_id)
                    draft = draft_sns_content(
                        identity.tenant_id,
                        voice,
                        subject=subject,
                        hashtags=tuple(hashtags),
                        suggested_hour=suggested_hour,
                    )
                    cur.execute(
                        "INSERT INTO social_posts("
                        "id, tenant_id, store_id, channel, body, status, idempotency_key, "
                        "content_metadata) VALUES (%s,%s,%s,'instagram',%s,'draft',%s,%s) "
                        "RETURNING *",
                        (
                            str(uuid4()),
                            identity.tenant_id,
                            store_id,
                            draft.caption,
                            idempotency_key,
                            Jsonb(
                                {
                                    "hashtags": list(draft.hashtags),
                                    "suggested_hour": draft.suggested_hour,
                                }
                            ),
                        ),
                    )
                    row = cur.fetchone()
                    assert row is not None
                    return _social_item(dict(row))
        except UniqueViolation as exc:
            raise GrowthConflict("social draft idempotency key already exists") from exc

    def schedule_social_draft(
        self,
        identity: ProductIdentity,
        *,
        post_id: str,
        account_id: str,
        consent_ref: str,
        scheduled_at: datetime,
    ) -> dict[str, Any]:
        self._require_role(identity, _WRITE_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM social_posts WHERE tenant_id=%s AND id=%s FOR UPDATE",
                    (identity.tenant_id, post_id),
                )
                row = cur.fetchone()
                if row is None:
                    raise GrowthNotFound("social draft does not exist")
                post = dict(row)
                if post["channel"] != "instagram" or post["status"] not in {
                    "draft",
                    "scheduled",
                }:
                    raise InvalidValue("only an Instagram draft can be scheduled")
                if post["store_id"] is None:
                    raise InvalidValue("social draft requires store scope")
                self._store_access(cur, identity, str(post["store_id"]))
                metadata = post["content_metadata"]
                metadata = dict(metadata) if isinstance(metadata, dict) else {}
                draft = SnsDraft(
                    identity.tenant_id,
                    str(post["body"]),
                    tuple(str(tag) for tag in metadata.get("hashtags", [])),
                    int(metadata.get("suggested_hour", 18)),
                )
                schedule_instagram(
                    identity.tenant_id,
                    draft,
                    account_id=account_id,
                    scheduled_at=scheduled_at,
                    consent_ref=consent_ref,
                    idempotency_key=str(post["idempotency_key"]),
                )
                metadata.update({"account_ref": account_id, "consent_ref": consent_ref})
                cur.execute(
                    "UPDATE social_posts SET status='scheduled', scheduled_at=%s, "
                    "content_metadata=%s WHERE tenant_id=%s AND id=%s RETURNING *",
                    (scheduled_at, Jsonb(metadata), identity.tenant_id, post_id),
                )
                updated = cur.fetchone()
                assert updated is not None
                return _social_item(dict(updated))

    def list_social_posts(
        self, identity: ProductIdentity, *, store_id: str
    ) -> list[dict[str, Any]]:
        self._require_role(identity, _READ_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                cur.execute(
                    "SELECT * FROM social_posts WHERE tenant_id=%s AND store_id=%s "
                    "ORDER BY id DESC LIMIT 100",
                    (identity.tenant_id, store_id),
                )
                return [_social_item(dict(row)) for row in cur.fetchall()]

    def save_customer(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        customer_ref: str,
        visits: int,
        consent_id: str | None,
        opted_out: bool,
        sends_in_period: int,
    ) -> dict[str, Any]:
        self._require_role(identity, _WRITE_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                valid_consent = self._verify_marketing_consent(
                    cur, identity, customer_ref, consent_id
                )
                customer = Customer(
                    identity.tenant_id,
                    customer_ref,
                    visits,
                    valid_consent or "",
                    opted_out,
                    sends_in_period,
                )
                cur.execute(
                    "INSERT INTO customer_profiles("
                    "id, tenant_id, store_id, customer_ref, visits, consent_record_id, "
                    "opted_out, sends_in_period) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) "
                    "ON CONFLICT (tenant_id, store_id, customer_ref) DO UPDATE SET "
                    "visits=EXCLUDED.visits, consent_record_id=EXCLUDED.consent_record_id, "
                    "opted_out=EXCLUDED.opted_out, sends_in_period=EXCLUDED.sends_in_period, "
                    "updated_at=now() RETURNING *",
                    (
                        str(uuid4()),
                        identity.tenant_id,
                        store_id,
                        customer.customer_id,
                        customer.visits,
                        valid_consent,
                        customer.opted_out,
                        customer.sends_in_period,
                    ),
                )
                row = cur.fetchone()
                assert row is not None
                return _customer_item(dict(row))

    @staticmethod
    def _verify_marketing_consent(
        cur: Any,
        identity: ProductIdentity,
        customer_ref: str,
        consent_id: str | None,
    ) -> str | None:
        if consent_id is None:
            return None
        cur.execute(
            "SELECT id FROM consent_records WHERE tenant_id=%s AND id=%s "
            "AND subject_id=%s AND purpose='marketing' AND channel='kakao_friendtalk' "
            "AND status='granted' FOR SHARE",
            (identity.tenant_id, consent_id, customer_ref),
        )
        if cur.fetchone() is None:
            raise InvalidValue("customer marketing consent is not currently granted")
        return consent_id

    def create_customer_segment(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        name: str,
        purpose: str,
        min_visits: int,
        frequency_cap: int,
    ) -> dict[str, Any]:
        self._require_role(identity, _WRITE_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                customer_rows = self._active_customer_rows(cur, identity, store_id)
                customers = tuple(
                    self._customer_from_row(identity.tenant_id, row) for row in customer_rows
                )
                segment = build_customer_segment(
                    identity.tenant_id,
                    customers,
                    min_visits=min_visits,
                    frequency_cap=frequency_cap,
                )
                member_profile_by_ref = {
                    str(row["customer_ref"]): str(row["profile_id"]) for row in customer_rows
                }
                cur.execute(
                    "INSERT INTO customer_segments("
                    "id, tenant_id, store_id, name, purpose, rule, member_count) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *",
                    (
                        str(uuid4()),
                        identity.tenant_id,
                        store_id,
                        name,
                        purpose,
                        Jsonb(
                            {
                                "min_visits": min_visits,
                                "frequency_cap": frequency_cap,
                            }
                        ),
                        len(segment.customer_ids),
                    ),
                )
                row = cur.fetchone()
                assert row is not None
                persisted = dict(row)
                for customer_ref in segment.customer_ids:
                    cur.execute(
                        "INSERT INTO customer_segment_members(tenant_id, segment_id, customer_id) "
                        "VALUES (%s,%s,%s)",
                        (
                            identity.tenant_id,
                            persisted["id"],
                            member_profile_by_ref[customer_ref],
                        ),
                    )
                return _segment_item(persisted)

    def list_customer_segments(
        self, identity: ProductIdentity, *, store_id: str
    ) -> list[dict[str, Any]]:
        self._require_role(identity, _READ_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                cur.execute(
                    "SELECT * FROM customer_segments WHERE tenant_id=%s AND store_id=%s "
                    "ORDER BY created_at DESC, id DESC LIMIT 100",
                    (identity.tenant_id, store_id),
                )
                return [_segment_item(dict(row)) for row in cur.fetchall()]

    def create_campaign(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        segment_id: str,
        name: str,
        template_id: str,
        message: str,
        frequency_cap: int,
        template_approved: bool,
        idempotency_key: str,
    ) -> dict[str, Any]:
        self._require_role(identity, _WRITE_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        campaign_id = str(uuid4())
        try:
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    self._store_access(cur, identity, store_id)
                    cur.execute(
                        "SELECT id FROM customer_segments WHERE tenant_id=%s AND id=%s "
                        "AND store_id=%s FOR SHARE",
                        (identity.tenant_id, segment_id, store_id),
                    )
                    if cur.fetchone() is None:
                        raise GrowthNotFound("customer segment does not exist")
                    campaign = Campaign(
                        identity.tenant_id,
                        campaign_id,
                        template_id,
                        message,
                        frequency_cap,
                        template_approved,
                    )
                    cur.execute(
                        "INSERT INTO campaigns("
                        "id, tenant_id, store_id, name, kind, status, channel, segment_ref, "
                        "segment_id, template_id, message, frequency_cap, template_approved, "
                        "idempotency_key) VALUES ("
                        "%s,%s,%s,%s,'kakao_friendtalk','draft','kakao_friendtalk',%s,%s,"
                        "%s,%s,%s,%s,%s) RETURNING *",
                        (
                            campaign.campaign_id,
                            identity.tenant_id,
                            store_id,
                            name,
                            f"segment:{segment_id}",
                            segment_id,
                            campaign.template_id,
                            campaign.message,
                            campaign.frequency_cap,
                            campaign.template_approved,
                            idempotency_key,
                        ),
                    )
                    row = cur.fetchone()
                    assert row is not None
                    return _campaign_item(dict(row))
        except UniqueViolation as exc:
            raise GrowthConflict("campaign idempotency key already exists") from exc

    def list_campaigns(self, identity: ProductIdentity, *, store_id: str) -> list[dict[str, Any]]:
        self._require_role(identity, _READ_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                cur.execute(
                    "SELECT * FROM campaigns WHERE tenant_id=%s AND store_id=%s "
                    "AND kind='kakao_friendtalk' ORDER BY id DESC LIMIT 100",
                    (identity.tenant_id, store_id),
                )
                return [_campaign_item(dict(row)) for row in cur.fetchall()]

    def campaign_dispatch_preview(
        self, identity: ProductIdentity, *, campaign_id: str
    ) -> dict[str, Any]:
        self._require_role(identity, _READ_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM campaigns WHERE tenant_id=%s AND id=%s FOR SHARE",
                    (identity.tenant_id, campaign_id),
                )
                campaign_row = cur.fetchone()
                if campaign_row is None:
                    raise GrowthNotFound("campaign does not exist")
                campaign_data = dict(campaign_row)
                self._store_access(cur, identity, str(campaign_data["store_id"]))
                segment_id = campaign_data["segment_id"]
                if segment_id is None:
                    raise InvalidValue("campaign has no customer segment")
                cur.execute(
                    "SELECT * FROM customer_segments WHERE tenant_id=%s AND id=%s FOR SHARE",
                    (identity.tenant_id, segment_id),
                )
                segment_row = cur.fetchone()
                if segment_row is None:
                    raise GrowthNotFound("customer segment does not exist")
                segment_data = dict(segment_row)
                rule = segment_data["rule"]
                rule = dict(rule) if isinstance(rule, dict) else {}
                try:
                    min_visits = int(rule["min_visits"])
                    frequency_cap = int(campaign_data["frequency_cap"])
                except (KeyError, TypeError, ValueError) as exc:
                    raise InvalidValue("campaign or segment rule is invalid") from exc
                cur.execute(
                    "SELECT customer_id::text AS customer_id FROM customer_segment_members "
                    "WHERE tenant_id=%s AND segment_id=%s",
                    (identity.tenant_id, segment_id),
                )
                member_ids = [str(row["customer_id"]) for row in cur.fetchall()]
                customer_rows = self._active_customer_rows(
                    cur,
                    identity,
                    str(campaign_data["store_id"]),
                    profile_ids=member_ids,
                )
                eligible = build_customer_segment(
                    identity.tenant_id,
                    tuple(
                        self._customer_from_row(identity.tenant_id, row) for row in customer_rows
                    ),
                    min_visits=min_visits,
                    frequency_cap=frequency_cap,
                )
                Campaign(
                    identity.tenant_id,
                    str(campaign_data["id"]),
                    str(campaign_data["template_id"]),
                    str(campaign_data["message"]),
                    frequency_cap,
                    bool(campaign_data["template_approved"]),
                )
                return {
                    "campaign_id": str(campaign_data["id"]),
                    "candidate_count": len(eligible.customer_ids),
                    "template_approved": bool(campaign_data["template_approved"]),
                    "dispatch_available": False,
                    "dispatch_performed": False,
                    "external_effect": False,
                    "detail": "동의·철회·빈도 cap을 반영한 미발송 미리보기입니다.",
                }

    def create_location_brief(
        self, identity: ProductIdentity, *, store_id: str, facts: list[LocationFact]
    ) -> dict[str, Any]:
        self._require_role(identity, _WRITE_ROLES)
        brief = make_location_brief(identity.tenant_id, tuple(facts))
        payload = _location_brief_payload(brief, source_mode="supplied_facts")
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                cur.execute(
                    "INSERT INTO locations("
                    "id, tenant_id, store_id, address, brief, source_ref, payload) "
                    "VALUES (%s,%s,%s,%s,%s,'supplied_facts',%s) RETURNING *",
                    (
                        str(uuid4()),
                        identity.tenant_id,
                        store_id,
                        brief.address,
                        brief.limitation,
                        Jsonb(payload),
                    ),
                )
                row = cur.fetchone()
                assert row is not None
                return _location_item(dict(row))

    def list_location_briefs(
        self, identity: ProductIdentity, *, store_id: str
    ) -> list[dict[str, Any]]:
        self._require_role(identity, _READ_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                cur.execute(
                    "SELECT * FROM locations WHERE tenant_id=%s AND store_id=%s "
                    "ORDER BY created_at DESC, id DESC LIMIT 100",
                    (identity.tenant_id, store_id),
                )
                return [_location_item(dict(row)) for row in cur.fetchall()]

    def create_location_scenario(
        self,
        identity: ProductIdentity,
        *,
        location_id: str,
        conversion_rate: float,
        average_ticket_krw: int,
        open_days: int,
        variable_cost_rate: float,
    ) -> dict[str, Any]:
        self._require_role(identity, _WRITE_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM locations WHERE tenant_id=%s AND id=%s FOR SHARE",
                    (identity.tenant_id, location_id),
                )
                location_row = cur.fetchone()
                if location_row is None:
                    raise GrowthNotFound("location brief does not exist")
                location = dict(location_row)
                if location["store_id"] is None:
                    raise InvalidValue("location brief requires store scope")
                self._store_access(cur, identity, str(location["store_id"]))
                payload = location["payload"]
                payload = dict(payload) if isinstance(payload, dict) else {}
                try:
                    brief = LocationBrief(
                        identity.tenant_id,
                        str(location["address"]),
                        int(payload["competitor_count"]),
                        int(payload["footfall_per_day"]),
                        int(payload["households"]),
                        int(payload["avg_rent_krw"]),
                        int(payload["source_count"]),
                        str(payload["limitation"]),
                    )
                except (KeyError, TypeError, ValueError) as exc:
                    raise InvalidValue("location brief payload is invalid") from exc
                scenario = simulate_location_scenario(
                    identity.tenant_id,
                    brief,
                    conversion_rate=conversion_rate,
                    average_ticket_krw=average_ticket_krw,
                    open_days=open_days,
                    variable_cost_rate=variable_cost_rate,
                )
                cur.execute(
                    "INSERT INTO location_scenarios("
                    "id, tenant_id, store_id, location_id, payload) "
                    "VALUES (%s,%s,%s,%s,%s) RETURNING *",
                    (
                        str(uuid4()),
                        identity.tenant_id,
                        location["store_id"],
                        location_id,
                        Jsonb(_location_scenario_payload(scenario)),
                    ),
                )
                row = cur.fetchone()
                assert row is not None
                return _location_scenario_item(dict(row))

    def list_location_scenarios(
        self, identity: ProductIdentity, *, store_id: str, location_id: str | None
    ) -> list[dict[str, Any]]:
        self._require_role(identity, _READ_ROLES)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._store_access(cur, identity, store_id)
                if location_id is None:
                    cur.execute(
                        "SELECT * FROM location_scenarios WHERE tenant_id=%s AND store_id=%s "
                        "ORDER BY created_at DESC, id DESC LIMIT 100",
                        (identity.tenant_id, store_id),
                    )
                else:
                    cur.execute(
                        "SELECT * FROM location_scenarios WHERE tenant_id=%s AND store_id=%s "
                        "AND location_id=%s ORDER BY created_at DESC, id DESC LIMIT 100",
                        (identity.tenant_id, store_id, location_id),
                    )
                return [_location_scenario_item(dict(row)) for row in cur.fetchall()]


def _review_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "store_id": str(row["store_id"]),
        "source_review_id": row["source_row_id"],
        "platform": row["platform"],
        "rating": row["rating"],
        "text": row["body"],
        "metadata": row["metadata"],
        "captured_at": row["captured_at"],
        "external_effect": False,
    }


def _review_reply_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "store_id": str(row["store_id"]),
        "review_id": str(row["review_id"]),
        "draft": row["draft"],
        "status": row["status"],
        "published_at": row["published_at"],
        "external_effect": False,
        "execution_performed": False,
    }


def _social_item(row: dict[str, Any]) -> dict[str, Any]:
    metadata = row["content_metadata"]
    metadata = dict(metadata) if isinstance(metadata, dict) else {}
    hashtags = metadata.get("hashtags", [])
    return {
        "id": str(row["id"]),
        "store_id": str(row["store_id"]) if row["store_id"] else None,
        "channel": row["channel"],
        "caption": row["body"],
        "hashtags": hashtags if isinstance(hashtags, list) else [],
        "suggested_hour": metadata.get("suggested_hour"),
        "status": row["status"],
        "scheduled_at": row["scheduled_at"],
        "published_at": row["published_at"],
        "external_effect": False,
        "execution_performed": False,
    }


def _customer_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "store_id": str(row["store_id"]),
        "customer_ref": row["customer_ref"],
        "visits": row["visits"],
        "opted_out": row["opted_out"],
        "sends_in_period": row["sends_in_period"],
    }


def _segment_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "store_id": str(row["store_id"]),
        "name": row["name"],
        "purpose": row["purpose"],
        "rule": row["rule"],
        "member_count": row["member_count"],
        "created_at": row["created_at"],
    }


def _campaign_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "store_id": str(row["store_id"]),
        "segment_id": str(row["segment_id"]) if row["segment_id"] else None,
        "name": row["name"],
        "template_id": row["template_id"],
        "message": row["message"],
        "frequency_cap": row["frequency_cap"],
        "template_approved": row["template_approved"],
        "status": row["status"],
        "external_effect": False,
        "execution_performed": False,
    }


def _location_brief_payload(brief: LocationBrief, *, source_mode: str) -> dict[str, Any]:
    return {
        "competitor_count": brief.competitor_count,
        "footfall_per_day": brief.footfall_per_day,
        "households": brief.households,
        "avg_rent_krw": brief.avg_rent_krw,
        "source_count": brief.source_count,
        "limitation": brief.limitation,
        "source_mode": source_mode,
    }


def _location_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "store_id": str(row["store_id"]) if row["store_id"] else None,
        "address": row["address"],
        "payload": row["payload"],
        "created_at": row["created_at"],
        "external_effect": False,
    }


def _location_scenario_payload(scenario: Any) -> dict[str, Any]:
    return {
        "address": scenario.address,
        "monthly_sales_krw": scenario.monthly_sales_krw,
        "monthly_rent_krw": scenario.monthly_rent_krw,
        "operating_margin_krw": scenario.operating_margin_krw,
        "assumptions": list(scenario.assumptions),
    }


def _location_scenario_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "store_id": str(row["store_id"]),
        "location_id": str(row["location_id"]),
        "payload": row["payload"],
        "created_at": row["created_at"],
        "external_effect": False,
        "execution_performed": False,
    }


def create_growth_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: PostgresGrowthService | None,
) -> APIRouter:
    router = APIRouter(prefix="/v1/growth")

    def _identity(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        authorization = request.headers.get("Authorization", "")
        token = authorization[7:] if authorization.startswith("Bearer ") else ""
        if not token:
            raise HTTPException(status_code=401, detail="unauthorized")
        try:
            identity = identity_resolver(token)
        except jwt.InvalidTokenError as exc:
            raise HTTPException(status_code=401, detail="unauthorized") from exc
        except Exception as exc:
            _log.exception("growth identity verification unavailable")
            raise HTTPException(
                status_code=503, detail="identity_verification_unavailable"
            ) from exc
        if not isinstance(identity, ProductIdentity):
            raise HTTPException(status_code=401, detail="unauthorized")
        return identity

    def _configured() -> PostgresGrowthService:
        if service is None:
            raise HTTPException(status_code=503, detail="growth_not_configured")
        return service

    def _translate(exc: Exception) -> NoReturn:
        if isinstance(exc, PermissionDenied | CrossTenantAccess):
            raise HTTPException(status_code=403, detail="forbidden") from exc
        if isinstance(exc, GrowthNotFound):
            raise HTTPException(status_code=404, detail="growth_record_not_found") from exc
        if isinstance(exc, GrowthConflict):
            raise HTTPException(status_code=409, detail="record_conflict") from exc
        if isinstance(exc, InvalidValue):
            raise HTTPException(status_code=422, detail="invalid_growth_input") from exc
        raise exc

    @router.post("/reviews", status_code=201)
    def ingest_review(body: ReviewIngestBody, request: Request) -> dict[str, Any]:
        try:
            items = _configured().ingest_review_batch(_identity(request), reviews=body.reviews)
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "items": items}

    @router.get("/reviews")
    def list_reviews(
        request: Request, store_id: Annotated[UUID, Query(alias="storeId")]
    ) -> dict[str, Any]:
        try:
            items = _configured().list_reviews(_identity(request), store_id=str(store_id))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.post("/reviews/{review_id}/draft-reply", status_code=201)
    def create_review_reply(
        review_id: UUID, body: BrandVoiceBody, request: Request
    ) -> dict[str, Any]:
        identity = _identity(request)
        try:
            item = _configured().create_review_reply(
                identity,
                review_id=str(review_id),
                voice=BrandVoice(identity.tenant_id, body.tone, body.signature),
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": item}

    @router.get("/review-replies")
    def list_review_replies(
        request: Request, store_id: Annotated[UUID, Query(alias="storeId")]
    ) -> dict[str, Any]:
        try:
            items = _configured().list_review_replies(_identity(request), store_id=str(store_id))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.post("/social-posts/drafts", status_code=201)
    def create_social_draft(body: SocialDraftBody, request: Request) -> dict[str, Any]:
        identity = _identity(request)
        try:
            item = _configured().create_social_draft(
                identity,
                store_id=str(body.store_id),
                voice=BrandVoice(identity.tenant_id, body.tone, body.signature),
                subject=body.subject,
                hashtags=body.hashtags,
                suggested_hour=body.suggested_hour,
                idempotency_key=body.idempotency_key,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": item}

    @router.post("/social-posts/{post_id}/schedule")
    def schedule_social_draft(
        post_id: UUID, body: SocialScheduleBody, request: Request
    ) -> dict[str, Any]:
        try:
            item = _configured().schedule_social_draft(
                _identity(request),
                post_id=str(post_id),
                account_id=body.account_id,
                consent_ref=body.consent_ref,
                scheduled_at=body.scheduled_at,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "item": item}

    @router.get("/social-posts")
    def list_social_posts(
        request: Request, store_id: Annotated[UUID, Query(alias="storeId")]
    ) -> dict[str, Any]:
        try:
            items = _configured().list_social_posts(_identity(request), store_id=str(store_id))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.put("/customers")
    def save_customer(body: CustomerBody, request: Request) -> dict[str, Any]:
        try:
            item = _configured().save_customer(
                _identity(request),
                store_id=str(body.store_id),
                customer_ref=body.customer_ref,
                visits=body.visits,
                consent_id=str(body.consent_id) if body.consent_id else None,
                opted_out=body.opted_out,
                sends_in_period=body.sends_in_period,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "item": item}

    @router.post("/customer-segments", status_code=201)
    def create_customer_segment(body: CustomerSegmentBody, request: Request) -> dict[str, Any]:
        try:
            item = _configured().create_customer_segment(
                _identity(request),
                store_id=str(body.store_id),
                name=body.name,
                purpose=body.purpose,
                min_visits=body.min_visits,
                frequency_cap=body.frequency_cap,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": item}

    @router.get("/customer-segments")
    def list_customer_segments(
        request: Request, store_id: Annotated[UUID, Query(alias="storeId")]
    ) -> dict[str, Any]:
        try:
            items = _configured().list_customer_segments(_identity(request), store_id=str(store_id))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.post("/campaigns", status_code=201)
    def create_campaign(body: CampaignBody, request: Request) -> dict[str, Any]:
        try:
            item = _configured().create_campaign(
                _identity(request),
                store_id=str(body.store_id),
                segment_id=str(body.segment_id),
                name=body.name,
                template_id=body.template_id,
                message=body.message,
                frequency_cap=body.frequency_cap,
                template_approved=body.template_approved,
                idempotency_key=body.idempotency_key,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": item}

    @router.get("/campaigns")
    def list_campaigns(
        request: Request, store_id: Annotated[UUID, Query(alias="storeId")]
    ) -> dict[str, Any]:
        try:
            items = _configured().list_campaigns(_identity(request), store_id=str(store_id))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.get("/campaigns/{campaign_id}/dispatch-preview")
    def campaign_dispatch_preview(campaign_id: UUID, request: Request) -> dict[str, Any]:
        try:
            item = _configured().campaign_dispatch_preview(
                _identity(request), campaign_id=str(campaign_id)
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", **item}

    @router.post("/location-briefs", status_code=201)
    def create_location_brief(body: LocationBriefBody, request: Request) -> dict[str, Any]:
        identity = _identity(request)
        try:
            item = _configured().create_location_brief(
                identity,
                store_id=str(body.store_id),
                facts=[
                    LocationFact(
                        identity.tenant_id,
                        fact.address,
                        fact.competitor_count,
                        fact.footfall_per_day,
                        fact.households,
                        fact.avg_rent_krw,
                        fact.source,
                    )
                    for fact in body.facts
                ],
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": item}

    @router.get("/location-briefs")
    def list_location_briefs(
        request: Request, store_id: Annotated[UUID, Query(alias="storeId")]
    ) -> dict[str, Any]:
        try:
            items = _configured().list_location_briefs(_identity(request), store_id=str(store_id))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.post("/location-briefs/{location_id}/scenarios", status_code=201)
    def create_location_scenario(
        location_id: UUID, body: LocationScenarioBody, request: Request
    ) -> dict[str, Any]:
        try:
            item = _configured().create_location_scenario(
                _identity(request),
                location_id=str(location_id),
                conversion_rate=body.conversion_rate,
                average_ticket_krw=body.average_ticket_krw,
                open_days=body.open_days,
                variable_cost_rate=body.variable_cost_rate,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": item}

    @router.get("/location-scenarios")
    def list_location_scenarios(
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
        location_id: Annotated[UUID | None, Query(alias="locationId")] = None,
    ) -> dict[str, Any]:
        try:
            items = _configured().list_location_scenarios(
                _identity(request),
                store_id=str(store_id),
                location_id=str(location_id) if location_id else None,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    return router
