from pathlib import Path

ROOT = Path(__file__).resolve().parent

REQUIRED = {
    "Team 1 package catalogue": ROOT / "sprint-2-team1" / "data" / "final" / "nha_packages.sqlite3",
    "Team 2 database runner": ROOT / "sprint-2-team2" / "db_runner.py",
    "Team 2 package engine": ROOT / "sprint-2-team2" / "pkg_engine" / "catalog.py",
    "Team 3 adapter": ROOT / "Team-3_M2,M3,M4" / "services" / "team2_adapter.py",
    "Django API": ROOT / "backend" / "manage.py",
}

missing = []
print("Sprint 2 combined repository layout check")
print("-" * 48)
for label, path in REQUIRED.items():
    ok = path.exists()
    print(f"[{'OK' if ok else 'MISSING'}] {label}: {path.relative_to(ROOT)}")
    if not ok:
        missing.append(label)

if missing:
    print("\nThe backend is not ready to run. Restore the existing Team 1/2 folders")
    print("or correct the folder locations before starting Django.")
    raise SystemExit(1)

print("\nAll required source paths are present.")
