from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

INVITATION_FIELDS = "invitation_id, official_email, token_hash, organization_name, department, role, status, invited_by, expires_at, accepted_at, accepted_reviewer_id, revoked_at, created_at, updated_at"
REFRESH_TOKEN_FIELDS = "token_id, reviewer_id, token_hash, family_id, expires_at, revoked_at, replaced_by_token_id, created_at"

SAFE_REVIEWER_FIELDS = (
    "reviewer_id, official_email, full_name, contact_number, "
    "organization_name, department, employee_id, role, account_status, "
    "invited_by, last_login_at, created_at, updated_at"
)

SAFE_INVITATION_FIELDS = (
    "invitation_id, official_email, organization_name, department, role, "
    "status, invited_by, expires_at, accepted_at, accepted_reviewer_id, "
    "revoked_at, created_at, updated_at"
)


def normalize_email(email: str | None) -> str:
    return str(email or "").strip().lower()


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def now_iso() -> str:
    return now_utc().isoformat()


def parse_iso_datetime(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if not value:
        return None
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def compute_invitation_status(row: dict[str, Any]) -> str:
    status = str(row.get("status") or "PENDING").upper()
    if status == "PENDING":
        expires_at = parse_iso_datetime(row.get("expires_at"))
        if expires_at is not None and expires_at <= now_utc():
            return "EXPIRED"
    return status


def sanitize_reviewer_row(row: dict[str, Any]) -> dict[str, Any]:
    role = row.get("role") or "REVIEWER"
    role_display = {
        "ADMIN": "Administrator",
        "UPLOADER": "Medical Coordinator",
        "REVIEWER": "Reviewer",
    }.get(role, role)
    return {
        "reviewer_id": str(row.get("reviewer_id") or ""),
        "official_email": row.get("official_email") or "",
        "full_name": row.get("full_name") or "",
        "contact_number": row.get("contact_number") or "",
        "organization_name": row.get("organization_name") or "",
        "department": row.get("department") or "",
        "employee_id": row.get("employee_id") or None,
        "role": role,
        "role_display": role_display,
        "account_status": row.get("account_status") or "ACTIVE",
        "invited_by": row.get("invited_by") or None,
        "last_login_at": row.get("last_login_at"),
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
    }


def sanitize_invitation_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "invitation_id": str(row.get("invitation_id") or ""),
        "official_email": row.get("official_email") or "",
        "organization_name": row.get("organization_name") or "",
        "department": row.get("department") or "",
        "role": row.get("role") or "REVIEWER",
        "status": compute_invitation_status(row),
        "invited_by": row.get("invited_by") or None,
        "expires_at": row.get("expires_at"),
        "accepted_at": row.get("accepted_at"),
        "accepted_reviewer_id": row.get("accepted_reviewer_id") or None,
        "revoked_at": row.get("revoked_at"),
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
    }


def reviewer_email_exists(sb, email: str) -> bool:
    q = sb.table("reviewers").select("reviewer_id")
    return bool(q.eq("official_email", normalize_email(email)).execute().data)


def get_reviewer_by_email(sb, email: str) -> dict[str, Any] | None:
    rows = (
        sb.table("reviewers")
        .select("*")
        .eq("official_email", normalize_email(email))
        .execute()
        .data
        or []
    )
    return rows[0] if rows else None


def get_reviewer_by_id(sb, reviewer_id: str) -> dict[str, Any] | None:
    rows = (
        sb.table("reviewers")
        .select(SAFE_REVIEWER_FIELDS)
        .eq("reviewer_id", str(reviewer_id))
        .execute()
        .data
        or []
    )
    return rows[0] if rows else None


def list_reviewers(sb) -> list[dict[str, Any]]:
    rows = (
        sb.table("reviewers")
        .select(SAFE_REVIEWER_FIELDS)
        .order("created_at", desc=True)
        .execute()
        .data
        or []
    )
    return [sanitize_reviewer_row(row) for row in rows]


def create_reviewer(sb, payload: dict[str, Any]) -> dict[str, Any]:
    rows = sb.table("reviewers").insert(payload).execute().data or []
    if rows:
        return rows[0]
    fetched = get_reviewer_by_email(sb, payload["official_email"])
    if not fetched:
        raise RuntimeError("Supabase did not return the created reviewer record.")
    return fetched


def update_reviewer(sb, reviewer_id: str, fields: dict[str, Any]) -> dict[str, Any] | None:
    payload = {**fields, "updated_at": now_iso()}
    rows = (
        sb.table("reviewers")
        .update(payload)
        .eq("reviewer_id", str(reviewer_id))
        .execute()
        .data
        or []
    )
    if rows:
        return rows[0]
    return get_reviewer_by_id(sb, reviewer_id)


def get_invitation_by_token_hash(sb, token_hash: str) -> dict[str, Any] | None:
    rows = (
        sb.table("reviewer_invitations")
        .select(INVITATION_FIELDS)
        .eq("token_hash", token_hash)
        .execute()
        .data
        or []
    )
    return rows[0] if rows else None


def get_invitation_by_id(sb, invitation_id: str) -> dict[str, Any] | None:
    rows = (
        sb.table("reviewer_invitations")
        .select(SAFE_INVITATION_FIELDS)
        .eq("invitation_id", str(invitation_id))
        .execute()
        .data
        or []
    )
    return rows[0] if rows else None


def list_invitations(sb) -> list[dict[str, Any]]:
    rows = (
        sb.table("reviewer_invitations")
        .select(SAFE_INVITATION_FIELDS)
        .order("created_at", desc=True)
        .execute()
        .data
        or []
    )
    return [sanitize_invitation_row(row) for row in rows]


def find_pending_invitations_for_email(sb, official_email: str) -> list[dict[str, Any]]:
    rows = (
        sb.table("reviewer_invitations")
        .select(INVITATION_FIELDS)
        .eq("official_email", normalize_email(official_email))
        .eq("status", "PENDING")
        .execute()
        .data
        or []
    )
    return rows


def create_invitation(sb, payload: dict[str, Any]) -> dict[str, Any]:
    rows = sb.table("reviewer_invitations").insert(payload).execute().data or []
    if rows:
        return rows[0]
    fetched = get_invitation_by_token_hash(sb, payload["token_hash"])
    if not fetched:
        raise RuntimeError("Supabase did not return the created invitation record.")
    return fetched


def update_invitation(sb, invitation_id: str, fields: dict[str, Any]) -> dict[str, Any] | None:
    payload = {**fields, "updated_at": now_iso()}
    rows = (
        sb.table("reviewer_invitations")
        .update(payload)
        .eq("invitation_id", str(invitation_id))
        .execute()
        .data
        or []
    )
    if rows:
        return rows[0]
    return get_invitation_by_id(sb, invitation_id)


def mark_invitation_accepted_if_pending(
    sb,
    invitation_id: str,
    reviewer_id: str,
) -> dict[str, Any] | None:
    timestamp = now_iso()
    rows = (
        sb.table("reviewer_invitations")
        .update(
            {
                "status": "ACCEPTED",
                "accepted_at": timestamp,
                "accepted_reviewer_id": str(reviewer_id),
                "updated_at": timestamp,
            }
        )
        .eq("invitation_id", str(invitation_id))
        .eq("status", "PENDING")
        .execute()
        .data
        or []
    )
    return rows[0] if rows else None


def store_refresh_token(sb, payload: dict[str, Any]) -> dict[str, Any]:
    rows = sb.table("reviewer_refresh_tokens").insert(payload).execute().data or []
    if rows:
        return rows[0]
    fetched = get_refresh_token_by_hash(sb, payload["token_hash"])
    if not fetched:
        raise RuntimeError("Supabase did not store the refresh token.")
    return fetched


def get_refresh_token_by_hash(sb, token_hash: str) -> dict[str, Any] | None:
    rows = (
        sb.table("reviewer_refresh_tokens")
        .select(REFRESH_TOKEN_FIELDS)
        .eq("token_hash", token_hash)
        .execute()
        .data
        or []
    )
    return rows[0] if rows else None


def revoke_refresh_token(
    sb,
    token_id: str,
    *,
    replaced_by_token_id: str | None = None,
) -> None:
    fields: dict[str, Any] = {"revoked_at": now_iso()}
    if replaced_by_token_id:
        fields["replaced_by_token_id"] = str(replaced_by_token_id)
    (
        sb.table("reviewer_refresh_tokens")
        .update(fields)
        .eq("token_id", str(token_id))
        .execute()
    )


def revoke_refresh_token_family(sb, family_id: str) -> None:
    (
        sb.table("reviewer_refresh_tokens")
        .update({"revoked_at": now_iso()})
        .eq("family_id", str(family_id))
        .execute()
    )


def revoke_all_reviewer_refresh_tokens(sb, reviewer_id: str) -> None:
    (
        sb.table("reviewer_refresh_tokens")
        .update({"revoked_at": now_iso()})
        .eq("reviewer_id", str(reviewer_id))
        .execute()
    )
