# Policy OCR pipeline

**Status:** Implemented in Phase 7 as an optional stage of registered-document extraction.

## Processing flow

1. The native PyMuPDF extractor processes every page first.
2. Pages with no text or fewer than the configured extraction threshold
   (40 characters by default) are selected for OCR. Pages with reliable
   selectable text are not rendered or sent to an OCR provider.
3. Selected pages are rendered with PyMuPDF at the configured scale.
4. The configured provider recognizes each rendered page. The default PaddleOCR
   adapter enables document-orientation and text-line-orientation support.
5. Empty or low-confidence results are retried at a higher render resolution.
6. OCR evidence is stored alongside, but separately from, native page text.
   The original native `text`, blocks, and extraction status are not replaced.

The internal `process_pdf_ocr` service can also be called directly with PDF
bytes and a `PDFExtractionResult`. The registered-document service invokes it
after native extraction. There is no public OCR endpoint or background worker.

## Provider contract

Implementations satisfy `OCRProvider.recognize(image, page_number=...)` and
return an `OCRRecognitionResult` containing text and an optional confidence in
the range 0–1. Provider-specific exceptions are translated into page-level
statuses and safe error codes by the OCR service.

The built-in `PaddleOCRProvider` lazily loads PaddleOCR, writes each temporary
rendered image into an automatically cleaned temporary directory, and returns
recognized lines in order. When PaddleOCR supplies `rec_scores`, confidence is
the mean of the available line scores; otherwise confidence is `null`. This
score is not calibrated and is not an approval or correctness decision.

Providers can be replaced or injected for tests without changing PDF
extraction or document persistence. The `disabled` provider setting is useful
when OCR is intentionally unavailable; sparse pages are retained and explicitly
marked rather than silently treated as successfully recognized.

## Stored page evidence

Each extracted page keeps its native fields:

```json
{
  "page_number": 2,
  "extraction_method": "PDF_TEXT",
  "text": "",
  "blocks": [],
  "status": "EMPTY",
  "ocr_text": "Recognized source wording",
  "ocr_confidence": 0.91,
  "ocr_provider": "paddle",
  "ocr_status": "SUCCESS",
  "ocr_error_code": null
}
```

`ocr_status` is one of `SUCCESS`, `EMPTY`, `LOW_CONFIDENCE`, `FAILED`, or
`NOT_CONFIGURED`. OCR failures preserve native text and set the document
processing status to `PARTIAL`; they do not erase successful pages. A retry
failure is recorded separately as `OCR_RETRY_FAILED`.

The rendered PDF page respects its page rotation. PaddleOCR's orientation
classifiers handle rotated page content, and the higher-resolution retry gives
low-quality scans another recognition attempt. The original source PDF remains
the authoritative evidence; OCR output is unverified.

## Configuration

Set these variables in the runtime environment or local `.env`:

| Variable | Default | Purpose |
|---|---:|---|
| `POLICY_OCR_PROVIDER` | `paddle` | `paddle` or `disabled`. |
| `POLICY_OCR_LANG` | `OCR_LANG`, then `en` | PaddleOCR language. |
| `POLICY_OCR_DEVICE` | `OCR_DEVICE`, then `cpu` | PaddleOCR execution device. |
| `POLICY_OCR_MIN_TEXT_CHARACTERS` | `40` | Native text threshold below which a page is selected for OCR. |
| `POLICY_OCR_RENDER_SCALE` | `3.0` | Initial PyMuPDF render scale. |
| `POLICY_OCR_RETRY_SCALE` | `1.5` | Multiplier for the higher-resolution retry; must exceed 1. |
| `POLICY_OCR_MIN_CONFIDENCE` | `0.35` | Retry and low-confidence threshold in the 0–1 range. |

The root `requirements.txt` declares PaddleOCR. Ensure it is installed in the
runtime that processes scanned documents. If the provider package or runtime
is unavailable, the page is marked `NOT_CONFIGURED` or `FAILED` and the
document is marked `PARTIAL`.

## Run and verify

Run the focused offline tests:

```powershell
python -m pytest -q tests\test_policy_ocr.py tests\test_policy_pdf_extraction.py
```

After registering a document, run the same internal service used for native
extraction:

```powershell
python backend\manage.py shell -c "from policy_intelligence.extraction_service import extract_registered_document; result = extract_registered_document('DOCUMENT_UUID'); print(result.status, len(result.pages))"
```

The command reports only status and page count. It does not print policy text.
OCR configuration, provider availability, and review of recognized wording
remain operational responsibilities.
