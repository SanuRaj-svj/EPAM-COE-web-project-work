# Policy Clause Taxonomy

**Status:** Draft for stakeholder review; labels and definitions require approval.  
This taxonomy is insurer-independent. Classification describes what a clause does; it does not determine coverage or claim eligibility.

## Categories

| Canonical category | Definition | Classification guidance |
|---|---|---|
| **Coverage** | States a benefit, insured event, service, expense, or circumstance that may be covered, subject to the wording's conditions and limits. | Record the source clause's covered subject and conditions. Do not interpret it as a final claim decision. |
| **Exclusion** | Removes or restricts coverage for a stated event, condition, expense, person, or circumstance. | Preserve exceptions and references that narrow or modify the exclusion. |
| **Waiting period** | States a period during which a benefit, condition, or event is not covered or is subject to a restriction. | Capture the duration and what it applies to only when explicit. Do not infer the start date or effect of continuity unless stated. |
| **Pre-existing disease** | Defines, excludes, limits, or sets conditions for a disease/condition treated as pre-existing. | Distinguish the definition of a pre-existing disease from its waiting period or other restrictions; link related clauses. |
| **Sub-limit** | Caps a benefit or expense below a broader sum insured or policy limit. | Capture the limit amount/percentage, unit/currency, subject, and basis when stated. |
| **Co-payment** | Requires the insured/member to bear a stated share of an eligible expense. | Capture percentage or amount, applicability, and any stated exceptions. |
| **Deductible** | Requires an amount or threshold to be borne before the relevant benefit is payable. | Do not merge this with a co-payment; retain the trigger, period, and applicability if explicit. |
| **Eligibility** | States who or what can qualify for the policy, benefit, or service, including entry, age, relationship, or membership conditions. | Record the eligibility subject and stated condition; do not infer eligibility for an individual. |
| **Preauthorization** | Describes prior approval, notification, or authorization requirements and related consequences. | Distinguish a process obligation from a guaranteed coverage decision. |
| **Claim process** | Describes claim notification, filing, documentation, timelines, settlement, or other claim-handling steps. | Preserve stated actor, action, required evidence, and time limit when present. |
| **Renewal** | Describes renewal, continuation, renewal conditions, or consequences of renewal/non-renewal. | Capture stated deadlines or conditions without inferring automatic renewal. |
| **Definition** | Defines a term used in the policy wording. | Link the defined term to clauses that use it when the relationship is supported by document structure or explicit reference. |
| **Exception** | Explicitly narrows, overrides, or creates an exception to another rule, condition, or exclusion. | Link to the affected clause when the relationship is explicit; do not treat this as a standalone permission without context. |
| **Other** | A clause with policy meaning that does not fit another approved category. | Include a short review note explaining why no existing category fits. |

## Classification rules

1. Classify from the original wording and its immediate section context, not from assumptions about common insurance practice.
2. Preserve exact wording separately from labels, summaries, normalized terms, and extracted values.
3. Keep unambiguous explicit attributes (amount, percentage, duration, trigger, subject) separate from interpretation.
4. A clause may overlap categories (for example, a pre-existing condition restriction may also state a waiting period). The final decision on single-label versus multi-label classification is unresolved. Proposed default: one primary category plus zero or more secondary tags, subject to stakeholder approval.
5. Do not force a category when evidence is insufficient. Use `Other` only for a meaningful policy clause outside the taxonomy; mark uncertain classifications for review.
6. Keep exceptions and cross-references linked to their source clauses. Do not sever context in a way that changes meaning.
7. A classification or extracted value is not an approval or a coverage decision.
8. Every classified clause must cite the source document and one or more source pages.

## Proposed category-specific attribute groups

These are candidates for later schema design, not a final contract:

| Category group | Candidate structured attributes |
|---|---|
| Coverage, exclusion, exception | Subject/event, condition, scope, exception link |
| Waiting period, pre-existing disease | Duration, unit, start/trigger, condition, applicable benefit |
| Sub-limit, co-payment, deductible | Amount/percentage, currency or basis, subject, trigger, application |
| Eligibility | Eligible subject, stated criterion, age/relationship limits if explicit |
| Preauthorization, claim process | Required action, responsible party, timing, documents, consequence if stated |
| Renewal | Renewal condition, deadline, continuity or lapse effect if explicit |
| Definition | Defined term, definition text, links to use sites |
| Other | Source wording, reviewer-required explanation |

Only source-supported values may be populated. Currency, units, timing basis, and nullability conventions still require agreement.

## Review considerations

Human review is required when the category is uncertain, wording is split across pages/tables, a cross-reference cannot be resolved, OCR is low-confidence, multiple clauses appear merged, or extracted attributes are not directly supported by evidence. AI confidence alone does not establish correctness.

