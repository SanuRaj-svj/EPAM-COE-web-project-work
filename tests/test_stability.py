import unittest
from backend.integration.review_checks import input_problem, score_blockers


class ReviewContractTests(unittest.TestCase):
    def test_reject_invalid_bundles(self):
        docs = [dict(doc_id="A", case_id="1", file_name="a.pdf")]
        for patch in (dict(case_number="other"), dict(case_id="7"), dict(diagnoses=1),
                      dict(discharge_date="2026-10-10", admission_date="2026-10-11"),
                      dict(documents=[dict(doc_id="B", file_name="a.pdf")])):
            with self.subTest(patch=patch):
                self.assertTrue(input_problem(dict(case_number="C", case_id="1",
                                                   master_fhir_bundle_json=patch), docs, str.lower))

    def test_unverified_citation_cannot_be_scored(self):
        for verified, match in [(False, "not_found"), (None, None), (True, "approximate"), (True, "exact")]:
            case = dict(policy_verification=dict(approved_clauses_used=1),
                        clinical_facts=[dict(citations=[dict(verified=verified, quote_match=match)])])
            self.assertEqual(not score_blockers(case), match == "exact")
        self.assertEqual(len(score_blockers(dict(policy_verification={}, clinical_facts=[]))), 2)

    def test_revision_and_snapshot(self):
        from backend.integration.review_checks import review_revision, consistent_payload, supersede_decision
        row = dict(case_id="1", case_number="C")
        docs = [dict(doc_id="A"), dict(doc_id="B")]
        key = review_revision(row, docs, ["covered"], {})
        self.assertNotEqual(key, review_revision(row, docs, ["excluded"], {}))
        self.assertEqual(key, review_revision(row, docs[::-1], ["covered"], {}))
        match = dict(policy_verification={"overall_status": "CONFLICT_FOUND"})
        snapshot = dict(**row, match_payload=dict(**row, evaluation_id=key, team4_confidence={}, **match))
        audit = dict(sprint3_revision=key, sprint3_team4={}, sprint3_team2=match, reviewer_decision={"id": 3})
        row["case_audit_summary"] = audit
        self.assertTrue(consistent_payload(row, snapshot, key))
        self.assertFalse(consistent_payload(row, snapshot, "old"))
        self.assertFalse(consistent_payload(row, dict(snapshot, case_number="other"), key))
        supersede_decision(audit)
        self.assertNotIn("reviewer_decision", audit)
        self.assertEqual(audit["reviewer_decision_history"], [{"id": 3}])

    def test_independent_source_wording(self):
        import sys
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        sys.path.insert(0, str(root / "sprint-3-team-2"))
        from policy_matching.adapters import normalize_case
        from squad3_extractor.db_runner import build_bundle
        quotes = ["Cataract present", "Diagnosis: Cataract"]
        docs = [(dict(doc_id=str(i), file_name=f"{i}.pdf"),
                 dict(diagnoses=[dict(name="Cataract", source_text=q)])) for i, q in enumerate(quotes)]
        bundle = build_bundle("DEMO", dict(admission_date=None, discharge_date=None), docs)
        for legacy in (False, True):
            if legacy:
                bundle["diagnoses"][0].pop("sources")
            evidence = normalize_case(bundle)["findings"][0]["evidence"]
            self.assertEqual([c["quote"] for c in evidence], quotes)
            self.assertEqual([c["document_id"] for c in evidence], ["0", "1"])

    def test_real_se020a_missing_investigation_then_complete_both_routes(self):
        from pathlib import Path
        import sys
        from unittest.mock import patch
        root = Path(__file__).resolve().parents[1]
        sys.path[:0] = [str(root / "backend"), str(root / "sprint-2-team2")]
        from integration import service
        from pkg_engine.adapters import build_case
        from pkg_engine.catalog import Catalog
        from pkg_engine.engine import evaluate
        from pkg_engine.report import to_output

        cid = "11111111-1111-4111-8111-111111111111"
        row = dict(case_id=cid, case_number="DEMO-01", pipeline_stage="COMPLETED")
        bundle = dict(admission_date="2026-12-08", discharge_date="2026-12-08",
                      diagnoses=[dict(name="Cataract")],
                      procedures=[dict(name="Phaco with foldable hydrophobic acrylic IOL",
                                       event_date="2026-12-08")])
        docs = [(name + ".pdf", name) for name in ("Discharge_Summary", "Operative_Note", "Biometry", "ECG",
                                                    "Hospital_Bill", "Consent", "IOL_Sticker")]
        docs += [(name + "_Photo.jpg", "") for name in ("Patient", "Pre", "Intra", "Post")]
        cat = Catalog()
        for lab in ("", "Haemoglobin 13.2 gm%"):
            result = evaluate(cat, build_case("DEMO-01", docs + [
                ("Lab_Report.pdf", "Sample Collected: 05/12/2026\nCreatinine 0.8\n" + lab)], bundle))
            self.assertEqual(result["selected_package"]["procedure_code"], "SE020A")
            output = to_output(result, cid)
            output["package_match"]["confidence_score"] = result["selected_package"]["confidence"]
            for force in (True, False):
                with (patch.object(service, "get_primary_client"), patch.object(service, "get_team2_client"),
                      patch.object(service, "_fetch_case", return_value=row),
                      patch.object(service, "_fetch_existing_rfi", return_value=None),
                      patch.object(service, "_claim_processing_slot", return_value=(True, {})),
                      patch.object(service, "_run_team2_for_case", return_value=output),
                      patch.object(service, "save_rfi_record", return_value={}) as save):
                    service.generate_or_get_rfi(case_id=cid, force_recheck=force)
                    saved = save.call_args.kwargs
                    self.assertEqual(saved["rfi_result"]["overall_status"], "COMPLETE" if lab else "RFI_REQUIRED")
                    if lab:
                        self.assertIsNone(saved["rfi_html"])
                    else:
                        self.assertIn("Haemoglobin", saved["rfi_html"])

    def test_missing_visual_reference_prevents_approval(self):
        from backend.integration.evidence_service import has_inspectable_sources, _extract_region_from_block
        block = dict(released=True, x=.1, y=.1, width=.4, height=.1)
        ref = dict(doc_id="D", page_number=1, block_index=0, width_px=640, height_px=480)
        self.assertIsNone(_extract_region_from_block(block, **ref))
        self.assertIsNone(_extract_region_from_block(dict(block, block_id=1, evidence_id="other"), **ref))
        citation = dict(page_url="/masked/", verified=True, regions=[])
        payload = dict(clinical_facts=[dict(citations=[citation])])
        self.assertFalse(has_inspectable_sources(payload))
        citation["regions"] = [_extract_region_from_block(dict(block, block_id=1), **ref)]
        self.assertEqual(citation["regions"][0]["evidence_id"], "D:p1:b1")
        self.assertTrue(has_inspectable_sources(payload))

    def test_contiguous_quote_and_ambiguity(self):
        from backend.integration.evidence_service import _match_blocks_for_quote as find
        first, last = [dict(released=True, text=t) for t in ("Left nerve", "root impingement")]
        quote = "Left nerve root impingement"
        self.assertEqual(len(find(quote, [first, last])), 2)
        self.assertFalse(find(quote, [first, dict(released=False, text="hidden"), last]))
        self.assertFalse(find(quote, [first, last, first, last]))
        self.assertFalse(find(quote, [first, last, dict(released=True, text=quote)]))

    def test_page_aliases_and_document_aliases(self):
        from backend.integration.evidence_service import build_policy_match_payload as build
        row = dict(case_id="c", case_number="1")
        doc = dict(doc_id="d", file_name="MRI.pdf")
        item = dict(clinical_facts=[dict(name="test", citations=[dict(file_name="MRI_1_.pdf", quote="text")])])
        data = build(case_row=row, docs=[doc], team2_output=item)
        self.assertEqual(data["clinical_facts"][0]["citations"][0]["document_id"], "d")
        with self.assertRaisesRegex(ValueError, "Duplicate page"):
            build(case_row=row, docs=[dict(doc, redacted_ocr_json=dict(pages=[{"page": 1}, {"page_number": 1}]))],
                  team2_output=item)

    def test_unsupported_verdict_cannot_remain_positive(self):
        from backend.integration.review_checks import blocked_result
        for status in ("SUPPORTS_COVERAGE", "CONFLICT_FOUND"):
            result, score, _ = blocked_result({"policy_verification": {"overall_status": status}},
                                               ["CITATION_REQUIRES_VERIFICATION"])
            self.assertEqual(result["policy_verification"]["overall_status"],
                             "NEEDS_REVIEW" if status == "SUPPORTS_COVERAGE" else status)
            self.assertIsNone(score["admissibility_confidence_score"])
