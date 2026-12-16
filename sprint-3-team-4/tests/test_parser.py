import json
import tempfile
import unittest
from pathlib import Path

from admissibility_engine.parser import (
    InputValidationError,
    load_team2_json,
    validate_team2_data,
)


class ParserTests(unittest.TestCase):
    def setUp(self):
        self.valid = {
            "case_number": "TEST-001",
            "clinical_facts": [
                {"fact_id": "F-001", "policy_match": {"status": "SUPPORTED"}}
            ],
            "policy_verification": {
                "overall_status": "EVIDENCE_INCOMPLETE",
                "missing_evidence": [],
            },
        }

    def test_valid_data_is_preserved(self):
        validate_team2_data(self.valid)
        self.assertEqual(self.valid["case_number"], "TEST-001")

    def test_missing_case_number_is_rejected(self):
        data = dict(self.valid)
        data.pop("case_number")
        with self.assertRaises(InputValidationError):
            validate_team2_data(data)

    def test_missing_policy_match_is_rejected(self):
        data = dict(self.valid)
        data["clinical_facts"] = [{"fact_id": "F-001"}]
        with self.assertRaises(InputValidationError):
            validate_team2_data(data)

    def test_loads_json_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "case.json"
            path.write_text(json.dumps(self.valid), encoding="utf-8")
            loaded = load_team2_json(path)
            self.assertEqual(loaded, self.valid)


if __name__ == "__main__":
    unittest.main()
