#!/bin/sh
# Use ONLY with isolated test credentials, disposable storage and a test database.
set -eu
cd "$(dirname "$0")/.."
if [ "${DISPOSABLE_SPRINT_TESTS:-}" != "yes" ]; then
    echo "Configure an isolated test environment, then set DISPOSABLE_SPRINT_TESTS=yes." >&2
    exit 2
fi
python check_project_layout.py
python backend/manage.py check
python backend/manage.py process_uploader_jobs --check-readiness
python -m pytest -q
python -m unittest discover -s OCR_reader/tests
(cd squad2_pii && python -m unittest discover -s tests)
(cd sprint-3-team-2 && python -m pytest -q -c /dev/null tests)
(cd sprint-3-team-4 && python -m unittest discover -s tests)
(cd frontend && node --test src/features/evidence-citations/tests/*.js tests/*.mjs && npm run lint && npm run build)
