from dataclasses import dataclass, field
from typing import Literal


ReviewStatus = Literal["PENDING", "APPROVED", "REJECTED", "NEEDS_REVIEW"]


@dataclass
class ReviewAction:
    candidate_id: str
    reviewer: str
    status: ReviewStatus
    reason: str = ""


@dataclass
class AuditRecord:
    candidate_id: str
    reviewer: str
    previous_status: ReviewStatus
    new_status: ReviewStatus
    reason: str = ""


@dataclass
class ReviewService:
    statuses: dict[str, ReviewStatus] = field(default_factory=dict)
    audit_records: list[AuditRecord] = field(default_factory=list)

    def apply(self, action: ReviewAction) -> AuditRecord:
        if action.status not in {
            "PENDING",
            "APPROVED",
            "REJECTED",
            "NEEDS_REVIEW",
        }:
            raise ValueError("Unsupported review status.")
        previous = self.statuses.get(action.candidate_id, "PENDING")
        self.statuses[action.candidate_id] = action.status
        record = AuditRecord(
            candidate_id=action.candidate_id,
            reviewer=action.reviewer,
            previous_status=previous,
            new_status=action.status,
            reason=action.reason,
        )
        self.audit_records.append(record)
        return record
