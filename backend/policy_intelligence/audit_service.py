from dataclasses import dataclass, field
from typing import Any


def get_policy_audit_actor(user: Any) -> str:
    """Return a stable policy audit actor for supported authentication identities.

    Reviewer-cookie authentication yields a ``ReviewerPrincipal`` and must be
    attributed by its reviewer UUID. Legacy Django ``User`` instances remain
    supported for direct audit callers, but arbitrary objects exposing
    ``get_username`` are rejected rather than trusted.
    """
    from auth_api.principal import ReviewerPrincipal

    if isinstance(user, ReviewerPrincipal):
        reviewer_id = str(getattr(user, "reviewer_id", "") or "").strip()
        if not reviewer_id:
            raise ValueError("ReviewerPrincipal has no reviewer identifier.")
        return f"reviewer:{reviewer_id}"

    from django.contrib.auth.models import User

    if isinstance(user, User):
        username = user.get_username()
        if isinstance(username, str) and username.strip():
            return username.strip()
        raise ValueError("Django User has no username.")

    raise ValueError("Unsupported audit actor type.")


# Backwards-friendly alias for callers that prefer the resolve_* naming.
resolve_policy_audit_actor = get_policy_audit_actor


@dataclass
class AuditEntry:
    document_id: str
    candidate_id: str
    reviewer: str
    action: str
    reason: str = ""


@dataclass
class AuditService:
    entries: list[AuditEntry] = field(default_factory=list)

    def record(
        self,
        *,
        document_id: str,
        candidate_id: str,
        reviewer: str,
        action: str,
        reason: str = "",
    ) -> AuditEntry:
        entry = AuditEntry(
            document_id=document_id,
            candidate_id=candidate_id,
            reviewer=reviewer,
            action=action,
            reason=reason,
        )
        self.entries.append(entry)
        return entry
