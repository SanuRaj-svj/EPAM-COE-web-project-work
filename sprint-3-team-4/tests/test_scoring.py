
import unittest
from admissibility_engine.scoring import score_evidence_availability
from admissibility_engine.scoring import (
    ScoringInputError,
    score_policy_compliance,
)
from admissibility_engine.scoring import score_clinical_finding_matches
from admissibility_engine.scoring import calculate_confidence_score
from admissibility_engine.scoring import calculate_admissibility_confidence

class PolicyComplianceScoringTests(unittest.TestCase):

    def score(self, status):
        return score_policy_compliance({
            "policy_verification": {"overall_status": status}
        })

    def test_supports_coverage(self):
        self.assertEqual(self.score("SUPPORTS_COVERAGE"), 40)

    def test_evidence_incomplete(self):
        self.assertEqual(self.score("EVIDENCE_INCOMPLETE"), 40)

    def test_needs_review(self):
        self.assertEqual(self.score("NEEDS_REVIEW"), 20)

    def test_insufficient_patient_evidence(self):
        self.assertEqual(self.score("INSUFFICIENT_PATIENT_EVIDENCE"), 15)

    def test_conflict_found(self):
        self.assertEqual(self.score("CONFLICT_FOUND"), 0)

    def test_no_approved_policy_clauses(self):
        self.assertEqual(self.score("NO_APPROVED_POLICY_CLAUSES"), 0)

    def test_unknown_status_is_rejected(self):
        with self.assertRaises(ScoringInputError):
            self.score("SOME_NEW_STATUS")

    def test_missing_policy_verification_is_rejected(self):
        with self.assertRaises(ScoringInputError):
            score_policy_compliance({})


if __name__ == "__main__":
    unittest.main()

class EvidenceAvailabilityScoringTests(unittest.TestCase):

    def make_input(self, missing_evidence, admission_date="2024-01-01",
                   discharge_date="2024-01-05"):
        return {
            "admission_date": admission_date,
            "discharge_date": discharge_date,
            "policy_verification": {
                "missing_evidence": missing_evidence,
                "warnings": [{"detail": "Example warning"}],
            },
        }

    def test_sp_02_001_expected_score(self):
        missing = [
            {"item": "hospital bill", "source": "policy"},
            {"item": "Patient photograph", "source": "sprint2_package"},
            {"item": "IOL lens barcode / sticker", "source": "sprint2_package"},
            {"item": "Photos before, during and after treatment",
             "source": "sprint2_package"},
            {"item": "Renal function test", "source": "sprint2_package"},
        ]
        self.assertEqual(
            score_evidence_availability(self.make_input(missing)), 11
        )

    def test_sp_02_002_expected_score(self):
        missing = [
            {"item": "hospital bill", "source": "policy"},
            {"item": "Patient photograph", "source": "sprint2_package"},
        ]
        self.assertEqual(
            score_evidence_availability(self.make_input(missing)), 23
        )

    def test_patient_information_deduction(self):
        missing = [
            {"item": "policy start date", "source": "policy"},
            {"item": "pre-existing condition history", "source": "policy"},
        ]
        self.assertEqual(
            score_evidence_availability(self.make_input(missing)), 23
        )

    def test_duplicate_items_count_once(self):
        missing = [
            {"item": "hospital bill", "source": "policy"},
            {"item": "Hospital Bill", "source": "policy"},
        ]
        self.assertEqual(
            score_evidence_availability(self.make_input(missing)), 27
        )

    def test_missing_admission_date(self):
        self.assertEqual(
            score_evidence_availability(
                self.make_input([], admission_date=None)
            ), 29
        )

    def test_maximum_deduction_is_30(self):
        missing = [
            {"item": f"document {i}", "source": "policy"}
            for i in range(5)
        ]
        self.assertEqual(
            score_evidence_availability(self.make_input(missing)), 5
        )

    def test_warnings_do_not_reduce_score(self):
        self.assertEqual(
            score_evidence_availability(self.make_input([])), 35
        )

class ClinicalFindingScoringTests(unittest.TestCase):

    def make_finding(self, strength, matches=None, status="CONFLICT",
                     citations=None):
        return {
            "policy_match": {
                "status": status,
                "evidence_strength": strength,
                "clauses": [
                    {"match": match} for match in (matches or [])
                ],
            },
            "citations": citations or [],
        }

    def test_sp_02_001_expected_score(self):
        data = {
            "clinical_facts": [
                self.make_finding(
                    "CORROBORATED", ["strong"]
                ),
                self.make_finding(
                    "SINGLE_SOURCE", ["strong"]
                ),
                self.make_finding(
                    "SINGLE_SOURCE", [],
                    status="INVESTIGATION_SKIPPED"
                ),
            ]
        }

        result = score_clinical_finding_matches(data)
        self.assertEqual(result["score"], 22)
        self.assertEqual(result["eligible_findings"], 2)

    def test_general_clause_match(self):
        data = {
            "clinical_facts": [
                self.make_finding("CORROBORATED", ["general"])
            ]
        }
        self.assertEqual(
            score_clinical_finding_matches(data)["score"], 21
        )

    def test_weak_clause_match(self):
        data = {
            "clinical_facts": [
                self.make_finding("SINGLE_SOURCE", ["weak"])
            ]
        }
        self.assertEqual(
            score_clinical_finding_matches(data)["score"], 14
        )

    def test_best_clause_match_is_used(self):
        data = {
            "clinical_facts": [
                self.make_finding(
                    "CORROBORATED", ["weak", "strong", "general"]
                )
            ]
        }
        self.assertEqual(
            score_clinical_finding_matches(data)["score"], 25
        )

    def test_investigation_skipped_is_excluded(self):
        data = {
            "clinical_facts": [
                self.make_finding(
                    "CORROBORATED", ["strong"],
                    status="INVESTIGATION_SKIPPED"
                )
            ]
        }
        result = score_clinical_finding_matches(data)
        self.assertIsNone(result["score"])
        self.assertIn(
            "NO_ELIGIBLE_CLINICAL_FINDINGS", result["flags"]
        )

    def test_unverified_citation_adds_flag_not_deduction(self):
        data = {
            "clinical_facts": [
                self.make_finding(
                    "CORROBORATED",
                    ["strong"],
                    citations=[{"verified": False}]
                )
            ]
        }
        result = score_clinical_finding_matches(data)
        self.assertEqual(result["score"], 25)
        self.assertIn(
            "CITATION_REQUIRES_MANUAL_REVIEW", result["flags"]
        )

    def test_null_citation_verification_adds_flag(self):
        data = {
            "clinical_facts": [
                self.make_finding(
                    "CORROBORATED",
                    ["strong"],
                    citations=[{"verified": None}]
                )
            ]
        }
        result = score_clinical_finding_matches(data)
        self.assertEqual(result["score"], 25)
        self.assertIn(
            "CITATION_VERIFICATION_UNAVAILABLE", result["flags"]
        )

class FinalConfidenceScoreTests(unittest.TestCase):

    def test_complete_confidence_score(self):
        data = {
            "case_number": "TEST-001",
            "policy_verification": {
                "overall_status": "CONFLICT_FOUND",
                "missing_evidence": [],
            },
            "admission_date": "2024-01-01",
            "discharge_date": "2024-01-05",
            "clinical_facts": [
                {
                    "policy_match": {
                        "status": "CONFLICT",
                        "evidence_strength": "CORROBORATED",
                        "clauses": [{"match": "strong"}],
                    },
                    "citations": [{"verified": True}],
                }
            ],
        }

        result = calculate_confidence_score(data)

        self.assertEqual(result["confidence_score"], 60)
        self.assertEqual(result["score_status"], "COMPLETE")

    def test_partial_score_when_clinical_findings_unavailable(self):
        data = {
            "case_number": "TEST-002",
            "policy_verification": {
                "overall_status": "NEEDS_REVIEW",
                "missing_evidence": [],
            },
            "admission_date": "2024-01-01",
            "discharge_date": "2024-01-05",
            "clinical_facts": [],
        }

        result = calculate_confidence_score(data)

        self.assertEqual(result["confidence_score"], 73.33)
        self.assertEqual(result["score_status"], "PARTIAL")
        self.assertIsNone(
            result["components"]["clinical_finding_matches"]["score"]
        )
        self.assertIn(
            "CLINICAL_FINDING_SCORE_UNAVAILABLE",
            result["flags"],
        )

class FinalConfidenceScoringTests(unittest.TestCase):

    def make_input(self, clinical_facts):
        return {
            "admission_date": "2024-01-01",
            "discharge_date": "2024-01-05",
            "policy_verification": {
                "overall_status": "SUPPORTS_COVERAGE",
                "missing_evidence": [],
            },
            "clinical_facts": clinical_facts,
        }

    def test_all_components_are_combined(self):
        data = self.make_input([
            {
                "policy_match": {
                    "status": "MATCHED",
                    "evidence_strength": "CORROBORATED",
                    "clauses": [{"match": "strong"}],
                },
                "citations": [],
            }
        ])

        result = calculate_admissibility_confidence(data)

        self.assertEqual(result["admissibility_confidence_score"], 100)
        self.assertEqual(
            result["calculation_method"], "ALL_COMPONENTS_INCLUDED"
        )

    def test_missing_clinical_component_is_normalised(self):
        data = self.make_input([
            {
                "policy_match": {
                    "status": "INVESTIGATION_SKIPPED",
                    "evidence_strength": "CORROBORATED",
                    "clauses": [{"match": "strong"}],
                },
                "citations": [],
            }
        ])

        result = calculate_admissibility_confidence(data)

        self.assertEqual(result["admissibility_confidence_score"], 100)
        self.assertEqual(
            result["calculation_method"],
            "NORMALISED_WITHOUT_CLINICAL_COMPONENT",
        )
        self.assertIn(
            "CLINICAL_COMPONENT_UNAVAILABLE", result["flags"]
        )

    def test_component_breakdown_is_returned(self):
        data = self.make_input([])

        result = calculate_admissibility_confidence(data)

        self.assertIn("policy_compliance", result["component_scores"])
        self.assertIn("evidence_availability", result["component_scores"])
        self.assertIn("clinical_finding_matches", result["component_scores"])

    def test_conflict_status_gives_zero_policy_points(self):
        data = self.make_input([])
        data["policy_verification"]["overall_status"] = "CONFLICT_FOUND"

        result = calculate_admissibility_confidence(data)

        self.assertEqual(
            result["component_scores"]["policy_compliance"]["score"], 0
        )

