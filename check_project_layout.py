from pathlib import Path

ROOT = Path(__file__).resolve().parent
REQUIRED = {
    "Django API": ROOT / "backend" / "manage.py",
    "End-to-end API pipeline": ROOT / "backend" / "integration" / "pipeline.py",
    "RFI integration service": ROOT / "backend" / "integration" / "service.py",
    "OCR processor": ROOT / "OCR_reader" / "ocr_pipeline.py",
    "OCR Supabase runner": ROOT / "OCR_reader" / "supabase_runner.py",
    "PII engine": ROOT / "squad2_pii" / "squad2_pii" / "pii_shield.py",
    "PII database runner": ROOT / "squad2_pii" / "squad2_pii" / "db_runner.py",
    "Clinical extractor": ROOT / "squad3_extractor" / "extractor.py",
    "Clinical extraction runner": ROOT / "squad3_extractor" / "db_runner.py",
    "Team 1 NHA catalogue": ROOT / "sprint-2-team1" / "data" / "final" / "nha_packages.sqlite3",
    "Team 2 matching engine": ROOT / "sprint-2-team2" / "pkg_engine" / "engine.py",
    "Team 3 RFI generator": ROOT / "Team-3_M2,M3,M4" / "services" / "rfi_generator.py",
    "Single environment template": ROOT / ".env.example",
    "Consolidated dependencies": ROOT / "requirements.txt",
    "Supabase base migration": ROOT / "supabase" / "migrations" / "20261030104628_remote_schema.sql",
    "RFI records migration": ROOT / "supabase" / "migrations" / "20261203000001_create_rfi_records.sql",
    "Team 2 records migration": ROOT / "supabase" / "migrations" / "20261203000003_create_package_matching_records.sql",
    "Medical data access migration": ROOT / "supabase" / "migrations" / "20261203000004_lock_down_medical_data.sql",
}

missing = []
for label, path in REQUIRED.items():
    exists = path.is_file()
    print(f"[{'OK' if exists else 'MISSING'}] {label}: {path.relative_to(ROOT)}")
    if not exists:
        missing.append(label)

if missing:
    raise SystemExit("Missing required project files: " + ", ".join(missing))

print("All required runtime files are present.")
