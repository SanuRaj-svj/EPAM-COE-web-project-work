from dataclasses import dataclass
from typing import Any


@dataclass
class ReviewerPrincipal:
    reviewer_id: str
    official_email: str
    full_name: str
    contact_number: str
    organization_name: str
    department: str
    employee_id: str | None
    role: str
    account_status: str

    @property
    def pk(self) -> str:
        return self.reviewer_id

    @property
    def id(self) -> str:
        return self.reviewer_id

    @property
    def is_authenticated(self) -> bool:
        return True

    @property
    def is_anonymous(self) -> bool:
        return False

    @property
    def is_active(self) -> bool:
        return self.account_status == "ACTIVE"

    @property
    def is_admin(self) -> bool:
        return self.role == "ADMIN"

    @property
    def is_uploader(self) -> bool:
        return self.role == "UPLOADER"

    @property
    def is_reviewer(self) -> bool:
        return self.role == "REVIEWER"

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "ReviewerPrincipal":
        return cls(
            reviewer_id=str(row.get("reviewer_id") or ""),
            official_email=str(row.get("official_email") or ""),
            full_name=str(row.get("full_name") or ""),
            contact_number=str(row.get("contact_number") or ""),
            organization_name=str(row.get("organization_name") or ""),
            department=str(row.get("department") or ""),
            employee_id=row.get("employee_id") or None,
            role=str(row.get("role") or "REVIEWER"),
            account_status=str(row.get("account_status") or "ACTIVE"),
        )

    @property
    def role_display(self) -> str:
        return {
            "ADMIN": "Administrator",
            "UPLOADER": "Medical Coordinator",
            "REVIEWER": "Reviewer",
        }.get(self.role, self.role)

    def to_dict(self) -> dict[str, Any]:
        return {
            "reviewer_id": self.reviewer_id,
            "official_email": self.official_email,
            "full_name": self.full_name,
            "contact_number": self.contact_number,
            "organization_name": self.organization_name,
            "department": self.department,
            "employee_id": self.employee_id,
            "role": self.role,
            "role_display": self.role_display,
            "account_status": self.account_status,
        }
