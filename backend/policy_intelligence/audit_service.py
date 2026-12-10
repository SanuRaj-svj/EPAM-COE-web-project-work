from dataclasses import dataclass, field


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
