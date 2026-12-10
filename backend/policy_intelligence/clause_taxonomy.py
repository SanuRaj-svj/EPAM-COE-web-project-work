from typing import Literal


ClauseCategory = Literal[
    "COVERAGE",
    "EXCLUSION",
    "WAITING_PERIOD",
    "PRE_EXISTING_DISEASE",
    "SUB_LIMIT",
    "CO_PAYMENT",
    "DEDUCTIBLE",
    "ELIGIBILITY",
    "PREAUTHORIZATION",
    "DOCUMENT_REQUIREMENT",
    "CLAIM_PROCESS",
    "RENEWAL",
    "DEFINITION",
    "EXCEPTION",
    "OTHER",
    "NEEDS_REVIEW",
]

CATEGORIES: tuple[ClauseCategory, ...] = (
    "COVERAGE",
    "EXCLUSION",
    "WAITING_PERIOD",
    "PRE_EXISTING_DISEASE",
    "SUB_LIMIT",
    "CO_PAYMENT",
    "DEDUCTIBLE",
    "ELIGIBILITY",
    "PREAUTHORIZATION",
    "CLAIM_PROCESS",
    "RENEWAL",
    "DOCUMENT_REQUIREMENT",
    "DEFINITION",
    "EXCEPTION",
    "OTHER",
    "NEEDS_REVIEW",
)

CATEGORY_DESCRIPTIONS: dict[str, str] = {
    "COVERAGE": "States a benefit or circumstance that may be covered.",
    "EXCLUSION": "Removes or restricts coverage for an event or circumstance.",
    "WAITING_PERIOD": "Restricts a benefit for a stated period.",
    "PRE_EXISTING_DISEASE": "Defines or restricts a pre-existing disease or condition.",
    "SUB_LIMIT": "Caps a benefit below the broader policy limit.",
    "CO_PAYMENT": "Requires the insured to bear a stated share.",
    "DEDUCTIBLE": "Requires an amount or threshold to be borne before payment.",
    "ELIGIBILITY": "States who or what may qualify for a benefit.",
    "PREAUTHORIZATION": "Requires prior approval or notification.",
    "DOCUMENT_REQUIREMENT": "Requires evidence or documents to support a claim.",
    "CLAIM_PROCESS": "Describes claim notification, filing, timelines or settlement.",
    "RENEWAL": "Describes renewal or continuation of a policy.",
    "DEFINITION": "Defines a policy term.",
    "EXCEPTION": "Narrows or overrides a rule or exclusion.",
    "OTHER": "Meaningful policy wording that does not fit another category.",
    "NEEDS_REVIEW": "Insufficient evidence or ambiguous wording.",
}
