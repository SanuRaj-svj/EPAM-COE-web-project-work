# OCR Reader

The OCR stage preprocesses scanned medical document pages, runs PaddleOCR, calculates confidence and quality checks, routes uncertain text for human review, and stores OCR JSON plus page previews in Supabase.

The runtime entry point is `supabase_runner.py`. The reusable OCR functions are in `ocr_pipeline.py`. The original Colab-only notebook execution path is not required by the Django API.

The OCR runner reads cases at `PENDING_OCR`, downloads source documents from the private `raw-medical-docs` bucket, preprocesses pages, runs OCR, uploads processed previews, writes `claim_documents.raw_ocr_json`, builds `claims_cases.master_ocr_bundle_json`, and advances the case to the appropriate next stage.

Set `OCR_DEVICE` in the single Team 3 `.env` file. Use `gpu:0` for a matching CUDA/PaddlePaddle GPU environment or `cpu` with the CPU PaddlePaddle build. `POPPLER_PATH` can point to the Poppler `Library\bin` directory on Windows.
