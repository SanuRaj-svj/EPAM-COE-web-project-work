
# Team 4 – Admissibility Confidence Engine

## 1. Project Overview

Team 4 implements an Admissibility Confidence Engine for the EPAM Project Development Program.

The engine evaluates Team 2 JSON outputs and calculates an explainable admissibility confidence score between 0 and 100.

The score is a decision-support indicator. It is NOT an automatic claim approval/rejection decision or a probability of approval.

## 2. Scoring Components

The engine uses three components:

| Component | Maximum Points |
|---|---:|
| Policy Compliance | 40 |
| Evidence Availability | 35 |
| Clinical Finding Matches | 25 |
| Total | 100 |

### A. Policy Compliance (40 points)

| Team 2 Overall Status | Points |
|---|---:|
| SUPPORTS_COVERAGE | 40 |
| EVIDENCE_INCOMPLETE | 40 |
| NEEDS_REVIEW | 20 |
| INSUFFICIENT_PATIENT_EVIDENCE | 15 |
| CONFLICT_FOUND | 0 |
| NO_APPROVED_POLICY_CLAUSES | 0 |

### B. Evidence Availability (35 points)

Starting score: 35 points.

Deductions:
- Missing policy-required documents: 8 points each.
- Missing patient information or dates: 6 points each.
- Missing Sprint 2 package requirements: 4 points each.

Rules:
- Duplicate missing-evidence items are counted once.
- Missing admission/discharge dates are checked independently, without double-counting items already listed as missing evidence.
- Maximum deduction is 30 points.
- Minimum component score is 5 points.
- Warnings do not automatically reduce the score.

### C. Clinical Finding Matches (25 points)

Evidence strength (maximum 15):

| Evidence Strength | Points |
|---|---:|
| CORROBORATED | 15 |
| SINGLE_SOURCE | 9 |
| NO_SOURCE_DOCUMENT | 3 |
| NO_EVIDENCE | 0 |

Policy clause match (maximum 10):

| Match | Points |
|---|---:|
| strong | 10 |
| general | 6 |
| weak | 5 |
| No match | 0 |

The engine averages evidence-strength points and the best clause-match points across eligible clinical findings.

Findings marked INVESTIGATION_SKIPPED are excluded.

Citation verification:
- verified = true: no deduction.
- verified = false: manual-review flag.
- verified = null: verification-unavailable flag.

Citation flags do not automatically deduct points.

If no eligible clinical findings exist, the clinical component is marked unavailable.

## 3. Final Confidence Calculation

When all three components are available:

Final Score = Policy Points + Evidence Points + Clinical Points

When the clinical component is unavailable:

Final Score = ((Policy Points + Evidence Points) / 75) × 100

The result includes a flag indicating that the clinical component was unavailable.

## 4. Explainability

Each output contains:
- Overall admissibility confidence score.
- Individual component scores.
- Maximum points for each component.
- Clinical evidence-strength breakdown.
- Clinical clause-match breakdown.
- Calculation method.
- Review flags.
- Case number and source filename.

## 5. Project Structure

sprint-3-team-4/
|
|-- admissibility_engine/
|   |-- __init__.py
|   |-- parser.py
|   |-- scoring.py
|
|-- sample_input/
|   |-- Team 2 JSON files
|
|-- sample_output/
|   |-- Generated scored JSON files
|
|-- tests/
|   |-- test_parser.py
|   |-- test_scoring.py
|
|-- run_engine.py
|-- README.md

## 6. How to Run

Run these commands from the sprint-3-team-4 directory.

Run all tests:

python -m unittest discover -s tests -v

Run the scoring engine on all input JSON files:

python run_engine.py

Generated JSON results are saved automatically in sample_output/.

## 7. Validation Results

The engine was tested using six Team 2 sample JSON files.

- 32 automated tests passed.
- 6 input files processed successfully.
- 0 processing failures.

## 8. Sample Results

| Case | Confidence Score |
|---|---:|
| P01-DEMO-001 | 43.33 |
| SP-02-001 | 33.00 |
| SP-02-002 | 88.00 |
| SP-02-003 | 66.00 |
| SP-02-004 | 86.00 |
| SP-02-005 | 83.33 |

## 9. Important Notes

- Team 2 JSON input structure is consumed without modifying the original input files.
- Scoring weights and deductions are rule-based assumptions for this project implementation and have not been clinically or operationally validated.
- The confidence score supports human review and should not independently determine claim approval or rejection.
