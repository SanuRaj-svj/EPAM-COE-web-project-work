# Sprint 2, Team 2: Package Matching & Document Verification Engine

```
Sprint 1 (masked text + master_fhir_bundle_json) -> this engine <- Team 1 (nha_packages.sqlite3)
                                                       |
             package code, confidence, checklist, missing documents, RFI draft
```

## Run
```bash
python match_case.py          # offline; prints tables, writes outputs/<case>.json (+ .details.json)
python -m pytest -q           # tests

Install dependencies once from the parent `Sprint-2_Team-3` folder with `pip install -r requirements.txt`.
The consolidated Django API invokes this engine after Sprint 1 reaches `COMPLETED`.
For isolated engine tests, run `pytest -q` from the parent folder.
```
`match_case.py` reads the `Diagnosis:` / `Procedure:` labels instead of calling Gemini, so it does
not test Squad 3's extraction.

## Output format
`case_id`, `case_number`, `medication_number` (MRN), `diagnosis`, `procedure`, `hospital_name`, `package_match`, `completeness.requirements[]` (see `pkg_engine/report.py`).
In Supabase it is stored at `case_audit_summary.sprint2_team2.output`.

`python run_bundles.py <bundle_dir> <patients_dir> out.json` runs on Sprint 1 output files.

## Database
Reads cases at `pipeline_stage = COMPLETED`. Writes `package_code`, `primary_diagnosis`,
`requested_procedure`, `missing_mandatory_docs`, `case_audit_summary.sprint2_team2`.
The shared-project migration creates the Team 3 `package_matching_records` output table. If this engine writes to a separate Supabase project, apply the parent `database/team2_package_matching_records_schema.sql` there. The consolidated API reads and updates case records using the primary service key; values set by someone else are not overwritten.

## How matching works
1. Normalize: abbreviations, OCR slips, anaesthesia wording, laterality (`config/terminology.json`).
2. Tests reported as procedures (X-ray, CBC) are set aside.
3. Score every NHA procedure: rarity-weighted word overlap, diagnosis support; penalties for
   contradictions (lap/open), undocumented qualifiers and child packages for adults.
4. A package code written in the record is accepted only if the description agrees (then `MATCHED`);
   otherwise the case goes to review.
5. `MATCHED` (>= 0.75 and clear lead), `AMBIGUOUS` (top two within 0.10), `NEEDS_REVIEW`, `NO_MATCH`.
   A package is selected only when `MATCHED`.

The score is a hand-tuned text-agreement score, not a probability. Thresholds have not been
calibrated against labelled claims.

## Requirements and their reliability (`config/requirements.json`)
| verification | meaning | counted as missing? |
|---|---|---|
| `NHA` | NHA publication | yes |
| `STATE_ADVISORY` | one state-level advisory (appears to be Haryana) | yes |
| `PROVISIONAL` | team assumption | no, "recommended" only |
| `TEAM1_DB` | mandatory rows Team 1 adds later | shown for manual check |

The package-specific Standard Treatment Guideline for cataract was **not** obtained, and Team 1's
database holds no document or investigation requirements. So the best document status is
`KNOWN_REQUIREMENTS_MET`, never "complete". Confirm `config/requirements.json` against the STGs in
your state's TMS before real use. HBP 2.2 is cited for rules while Team 1's catalogue is HBP 2022.

## Limits
- Package-specific rules exist only for a few packages (mainly SE020); others get the general ones.
- Photos and IOL stickers are recognised by file name only (e.g. `iol_sticker.jpg`, `photo_before.jpg`).
- Evaluated on 5 synthetic cataract patients plus unit tests; no accuracy figure can be claimed.
