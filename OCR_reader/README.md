# OCR Reader

The OCR stage preprocesses scanned medical document pages, runs PaddleOCR, calculates confidence and quality checks, routes uncertain text for human review, and stores OCR JSON plus page previews in Supabase.

The runtime entry point is `supabase_runner.py`. The reusable OCR functions are in `ocr_pipeline.py`. The original Colab-only notebook execution path is not required by the Django API.

The OCR runner reads cases at `PENDING_OCR`, downloads source documents from the private `raw-medical-docs` bucket, preprocesses pages, runs OCR, uploads processed previews, writes `claim_documents.raw_ocr_json`, builds `claims_cases.master_ocr_bundle_json`, and advances the case to the appropriate next stage.

Set `OCR_DEVICE` in the single Team 3 `.env` file. Use `gpu:0` for a matching CUDA/PaddlePaddle GPU environment or `cpu` with the CPU PaddlePaddle build. `POPPLER_PATH` can point to the Poppler `Library\bin` directory on Windows.

## OCR Evidence Geometry Contract (v1.0)

`process_document_to_json()` outputs OCR JSON conforming to Geometry Contract `1.0` so downstream PII masking and Team 3 Evidence Viewer & Citations can anchor text blocks reliably.

### New JSON Fields

- **Root level:**
  - `schema_version`: `"1.0"`
  - `coordinate_system`:
    - `type`: `"normalized"`
    - `origin`: `"top_left"`
    - `units`: `"ratio_0_to_1"`
    - `reference_image`: `"preprocessed_page_image"`
    - `geometry`: `"bounding_box_and_polygon"`
  - `claim_document_id`: Supabase `claim_documents.doc_id` UUID when invoked via `supabase_runner.py` (falls back to `document_id` when called standalone without a UUID).
  - `document_id`: Preserved filename-derived identifier for backward compatibility.
- **Page level (`pages[]`):**
  - `image_width_px`: Width in pixels of the preprocessed page image (`clean_gray.shape[1]`).
  - `image_height_px`: Height in pixels of the preprocessed page image (`clean_gray.shape[0]`).
- **Block level (`pages[].text_blocks[]`):**
  - `evidence_id`: Unique citation ID formatted as `<claim_document_id>:p<page_number>:b<block_id>` (e.g., `DOC-UUID:p2:b17`).
  - `bounding_box`: Preserved integer pixel polygon `[[x1, y1], ...]` from PaddleOCR.
  - `x`, `y`, `width`, `height`: Axis-aligned normalized bounding box derived from the minimum and maximum normalized polygon coordinates, clamped to `[0.0, 1.0]` and rounded to 6 decimal places.
  - `polygon`: Normalized polygon points `[[x_norm, y_norm], ...]` preserving original point ordering, computed by dividing pixel `x` by `image_width_px` and pixel `y` by `image_height_px`, clamped to `[0.0, 1.0]` and rounded to 6 decimal places.

### Coordinate System & Pixel vs. Normalized Coordinates

- **Pixel coordinates (`bounding_box`)** are integer pixel positions in the preprocessed page image (`0..image_width_px`, `0..image_height_px`) with top-left origin.
- **Normalized coordinates (`x`, `y`, `width`, `height`, `polygon`)** are resolution-independent ratios in `[0.0, 1.0]` with top-left origin (`ratio_0_to_1`), computed directly against `preprocessed_page_image` dimensions.

### Downstream Consumption (PII & Team 3)

- **PII Masking Team:** Must preserve the exact pixel dimensions (`image_width_px` x `image_height_px`) and spatial alignment when generating `masked_page_image` from `preprocessed_page_image`. After masking, PII updates `coordinate_system.reference_image` to `"masked_page_image"`.
- **Team 3 (Evidence Viewer & Citations):** Uses `evidence_id` for citation linking and `x`, `y`, `width`, `height`, and `polygon` to render overlays on the displayed page image regardless of browser/canvas scaling.
- **Caching:** `supabase_runner.py` validates cached `raw_ocr_json` against Geometry Contract `1.0` and automatically reprocesses legacy cached documents that lack the required geometry fields.
