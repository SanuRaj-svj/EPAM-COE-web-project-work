import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np

try:
    import cv2  # type: ignore
except ModuleNotFoundError:  # pragma: no cover - fallback when opencv-python is absent
    cv2 = types.ModuleType("cv2")
    cv2.IMREAD_GRAYSCALE = 0
    cv2.IMREAD_COLOR = 1
    cv2.CV_64F = 6
    _MEM_IMAGES = {}

    def _stub_imwrite(path, img):
        _MEM_IMAGES[str(path)] = np.asarray(img).copy()
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_bytes(b"PNG")
        return True

    def _stub_imread(path, flags=0):
        return _MEM_IMAGES.get(str(path))

    cv2.imwrite = _stub_imwrite
    cv2.imread = _stub_imread
    cv2.GaussianBlur = lambda img, k, s: img
    cv2.Laplacian = lambda img, d: np.zeros_like(img, dtype=np.float64)
    sys.modules["cv2"] = cv2

from OCR_reader.ocr_pipeline import (
    COORDINATE_SYSTEM,
    SCHEMA_VERSION,
    _normalize_geometry,
    process_document_to_json,
)
from OCR_reader.supabase_runner import (
    DOC_PENDING_PII,
    _has_valid_geometry_contract,
    _is_cache_candidate,
    _process_one_document,
)


class _FakeOCREngine:
    def __init__(self, page_results):
        self._page_results = list(page_results)
        self._idx = 0

    def predict(self, _image_path):
        res = self._page_results[self._idx]
        self._idx += 1
        return [res]


class TestNormalizeGeometry(unittest.TestCase):
    def test_pixel_to_normalized_rect_and_polygon(self):
        bbox = [[149, 596], [955, 596], [955, 657], [149, 657]]
        geom = _normalize_geometry(bbox, image_width_px=1240, image_height_px=1754)

        expected_poly = [
            [round(149 / 1240, 6), round(596 / 1754, 6)],
            [round(955 / 1240, 6), round(596 / 1754, 6)],
            [round(955 / 1240, 6), round(657 / 1754, 6)],
            [round(149 / 1240, 6), round(657 / 1754, 6)],
        ]
        self.assertEqual(geom["polygon"], expected_poly)
        self.assertEqual(geom["x"], expected_poly[0][0])
        self.assertEqual(geom["y"], expected_poly[0][1])
        self.assertEqual(geom["width"], round(expected_poly[1][0] - expected_poly[0][0], 6))
        self.assertEqual(geom["height"], round(expected_poly[2][1] - expected_poly[0][1], 6))

    def test_polygon_preserves_point_order_and_clamps_bounds(self):
        # Skewed quadrilateral with out-of-bounds points
        bbox = [[-10, 250], [500, 200], [1050, 420], [50, 520]]
        geom = _normalize_geometry(bbox, image_width_px=1000, image_height_px=500)

        self.assertEqual(
            geom["polygon"],
            [
                [0.0, 0.5],
                [0.5, 0.4],
                [1.0, 0.84],
                [0.05, 1.0],
            ],
        )
        self.assertEqual(geom["x"], 0.0)
        self.assertEqual(geom["y"], 0.4)
        self.assertEqual(geom["width"], 1.0)
        self.assertEqual(geom["height"], 0.6)


class TestProcessDocumentGeometry(unittest.TestCase):
    def test_multi_page_geometry_and_evidence_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            p1 = tmp_path / "page1.png"
            p2 = tmp_path / "page2.png"
            cv2.imwrite(str(p1), np.full((500, 1000), 255, dtype=np.uint8))
            cv2.imwrite(str(p2), np.full((800, 600), 255, dtype=np.uint8))

            fake_engine = _FakeOCREngine([
                {
                    "rec_texts": ["Patient Name", "Diagnosis: Fracture"],
                    "rec_scores": [0.98, 0.95],
                    "dt_polys": [
                        [[100, 50], [400, 50], [400, 100], [100, 100]],
                        [[100, 150], [700, 150], [700, 200], [100, 200]],
                    ],
                },
                {
                    "rec_texts": ["L4-L5 disc herniation"],
                    "rec_scores": [0.96],
                    "dt_polys": [
                        [[150, 200], [450, 200], [450, 400], [150, 400]],
                    ],
                },
            ])

            def fake_preprocess(image_path, output_path, verbose=True):
                img = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
                Path(output_path).parent.mkdir(parents=True, exist_ok=True)
                cv2.imwrite(str(output_path), img)
                return str(output_path)

            claim_uuid = "11111111-2222-3333-4444-555555555555"
            with patch("OCR_reader.ocr_pipeline.load_document_pages", return_value=[str(p1), str(p2)]), \
                 patch("OCR_reader.ocr_pipeline.remove_red_stamp_and_preprocess", side_effect=fake_preprocess):
                result = process_document_to_json(
                    str(tmp_path / "discharge_summary.pdf"),
                    output_dir=str(tmp_path / "out"),
                    ocr_engine=fake_engine,
                    claim_document_id=claim_uuid,
                )

            self.assertEqual(result["schema_version"], SCHEMA_VERSION)
            self.assertEqual(result["coordinate_system"], COORDINATE_SYSTEM)
            self.assertEqual(result["claim_document_id"], claim_uuid)
            self.assertEqual(result["document_id"], "discharge_summary")

            page1, page2 = result["pages"]
            self.assertEqual(page1["image_width_px"], 1000)
            self.assertEqual(page1["image_height_px"], 500)
            self.assertEqual(page2["image_width_px"], 600)
            self.assertEqual(page2["image_height_px"], 800)

            b11, b12 = page1["text_blocks"]
            self.assertEqual(b11["evidence_id"], f"{claim_uuid}:p1:b1")
            self.assertEqual(b11["bounding_box"], [[100, 50], [400, 50], [400, 100], [100, 100]])
            self.assertEqual(b11["x"], 0.1)
            self.assertEqual(b11["y"], 0.1)
            self.assertEqual(b11["width"], 0.3)
            self.assertEqual(b11["height"], 0.1)
            self.assertEqual(b11["polygon"], [[0.1, 0.1], [0.4, 0.1], [0.4, 0.2], [0.1, 0.2]])

            self.assertEqual(b12["evidence_id"], f"{claim_uuid}:p1:b2")
            self.assertEqual(b12["x"], 0.1)
            self.assertEqual(b12["y"], 0.3)
            self.assertEqual(b12["width"], 0.6)
            self.assertEqual(b12["height"], 0.1)

            b21 = page2["text_blocks"][0]
            self.assertEqual(b21["evidence_id"], f"{claim_uuid}:p2:b1")
            self.assertEqual(b21["bounding_box"], [[150, 200], [450, 200], [450, 400], [150, 400]])
            self.assertEqual(b21["x"], 0.25)
            self.assertEqual(b21["y"], 0.25)
            self.assertEqual(b21["width"], 0.5)
            self.assertEqual(b21["height"], 0.25)
            self.assertEqual(b21["polygon"], [[0.25, 0.25], [0.75, 0.25], [0.75, 0.5], [0.25, 0.5]])


class TestCacheValidation(unittest.TestCase):
    def _valid_cached_doc(self, doc_uuid="doc-uuid-123"):
        return {
            "schema_version": SCHEMA_VERSION,
            "coordinate_system": dict(COORDINATE_SYSTEM),
            "claim_document_id": doc_uuid,
            "document_id": "scan",
            "pages": [
                {
                    "page_number": 1,
                    "image_width_px": 1000,
                    "image_height_px": 500,
                    "text_blocks": [
                        {
                            "block_id": 1,
                            "evidence_id": f"{doc_uuid}:p1:b1",
                            "bounding_box": [[100, 50], [400, 50], [400, 100], [100, 100]],
                            "x": 0.1,
                            "y": 0.1,
                            "width": 0.3,
                            "height": 0.1,
                            "polygon": [[0.1, 0.1], [0.4, 0.1], [0.4, 0.2], [0.1, 0.2]],
                        }
                    ],
                }
            ],
        }

    def test_outdated_cached_json_is_rejected(self):
        legacy_doc = {
            "document_id": "scan",
            "pages": [
                {
                    "page_number": 1,
                    "text_blocks": [
                        {
                            "block_id": 1,
                            "bounding_box": [[100, 50], [400, 50], [400, 100], [100, 100]],
                        }
                    ],
                }
            ],
        }
        row = {
            "doc_id": "doc-uuid-123",
            "processing_status": DOC_PENDING_PII,
            "source_size_bytes": 1024,
            "raw_ocr_json": legacy_doc,
        }
        self.assertFalse(_has_valid_geometry_contract(legacy_doc, "doc-uuid-123"))
        self.assertFalse(_is_cache_candidate(row))

    def test_valid_v1_cached_json_is_accepted_and_mismatch_rejected(self):
        valid_doc = self._valid_cached_doc("doc-uuid-123")
        row = {
            "doc_id": "doc-uuid-123",
            "processing_status": DOC_PENDING_PII,
            "source_size_bytes": 1024,
            "raw_ocr_json": valid_doc,
        }
        self.assertTrue(_is_cache_candidate(row))

        mismatched_row = {**row, "doc_id": "different-uuid"}
        self.assertFalse(_is_cache_candidate(mismatched_row))

    def test_runner_reprocesses_outdated_cache_and_passes_doc_id(self):
        row = {
            "doc_id": "db-uuid-999",
            "file_name": "scan.png",
            "raw_storage_path": "case-1/scan.png",
            "processing_status": DOC_PENDING_PII,
            "source_size_bytes": 4,
            "raw_ocr_json": {"document_id": "scan", "pages": [{"page_number": 1, "text_blocks": []}]},
        }
        reprocessed = {
            "schema_version": SCHEMA_VERSION,
            "coordinate_system": dict(COORDINATE_SYSTEM),
            "claim_document_id": "db-uuid-999",
            "document_id": "scan",
            "source_file": "scan.png",
            "total_pages": 1,
            "document_status": "AUTO_COMPLETE",
            "safe_downstream_text": "hello",
            "full_raw_audit_text": "hello",
            "audit_summary": {"AUTO": 1, "SUGGEST_CONFIRM": 0, "HUMAN_REVIEW": 0, "auto_blocks_held_by_page_rfi": 0},
            "pages": [],
        }

        with patch("OCR_reader.supabase_runner.supabase", MagicMock()), \
             patch("OCR_reader.supabase_runner._download_raw", return_value=b"1234"), \
             patch("OCR_reader.supabase_runner.get_ocr_engine", return_value=object()), \
             patch("OCR_reader.supabase_runner.process_document_to_json", return_value=reprocessed) as mock_ocr, \
             patch("OCR_reader.supabase_runner._save_document_row"):
            out = _process_one_document(row, "CASE-1", size_index={}, force=False)

        self.assertEqual(out["status"], "SUCCESS")
        mock_ocr.assert_called_once()
        self.assertEqual(mock_ocr.call_args.kwargs["claim_document_id"], "db-uuid-999")


if __name__ == "__main__":
    unittest.main()
