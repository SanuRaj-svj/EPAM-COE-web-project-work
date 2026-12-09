# Clinical Fact Extractor

Extracts diagnoses, procedures, and admission/discharge dates from PII-masked document text using Gemini. Extracted names are normalized through reviewed aliases and validated before they are returned to the pipeline.

The consolidated API imports `extract_clinical_facts()` after the PII stage. It reads `GEMINI_API_KEY` and optional `GEMINI_MODEL` from the one `.env` file in the parent `Sprint-2_Team-3` folder. The default model is `gemini-3.8-flash`.

The module can also be run independently for a local sample using `main.py`, or against the Supabase queue using `db_runner.py`. Install dependencies only from the parent folder using its single `requirements.txt` file. Do not create a separate `.env` or install a module-specific requirements file.

Only PII-masked text is sent to Gemini. The extractor preserves source text with each diagnosis and procedure, validates the structured output, and does not invent missing facts. A live extraction requires a valid Gemini API key and network access.
