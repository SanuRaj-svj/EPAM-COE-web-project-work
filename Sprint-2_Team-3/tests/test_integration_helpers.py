import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from integration.service import _team2_output_from_case, _existing_response, IntegrationError, api_result_for_exception


def test_reads_team2_output_from_claims_audit():
    expected = {"case_number": "SP-02-001", "package_match": {"status": "MATCHED"}}
    row = {"case_audit_summary": {"sprint2_team2": {"output": expected}}}
    assert _team2_output_from_case(row) == expected


def test_missing_audit_output_falls_through():
    assert _team2_output_from_case({"case_audit_summary": None}) is None


def test_existing_final_rfi_response_is_idempotent():
    record = {"case_id": "abc", "case_number": "SP-02-001", "rfi_status": "missing_documents"}
    response = _existing_response(record)
    assert response["status"] == "ALREADY_EXISTS"
    assert response["_http_status"] == 200
    assert response["rfi_record"] == record


def test_processing_marker_returns_accepted():
    record = {"case_id": "abc", "rfi_status": "processing"}
    response = _existing_response(record)
    assert response["status"] == "PROCESSING"
    assert response["_http_status"] == 202


def test_integration_error_maps_to_api_payload():
    payload = api_result_for_exception(IntegrationError(409, "TEAM2_EXECUTION_NO_RESULT", "Team 2 did not process the case"))
    assert payload["status"] == "TEAM2_EXECUTION_NO_RESULT"
    assert payload["_http_status"] == 409


class _Response:
    def __init__(self, data):
        self.data = data


class _Query:
    def __init__(self, table_name, tables):
        self.table_name = table_name
        self.tables = tables
        self.filters = {}
        self.pending_upsert = None
        self.conflict_column = None

    def select(self, *_args):
        return self

    def eq(self, key, value):
        self.filters[key] = value
        return self

    def upsert(self, record, on_conflict=None):
        self.pending_upsert = dict(record)
        self.conflict_column = on_conflict
        return self

    def execute(self):
        rows = self.tables.setdefault(self.table_name, [])
        if self.pending_upsert is not None:
            for index, row in enumerate(rows):
                if self.conflict_column and row.get(self.conflict_column) == self.pending_upsert.get(self.conflict_column):
                    rows[index] = {**row, **self.pending_upsert}
                    return _Response([rows[index]])
            rows.append(self.pending_upsert)
            return _Response([self.pending_upsert])
        return _Response([
            row for row in rows
            if all(str(row.get(k)) == str(v) for k, v in self.filters.items())
        ])


class _FakeSupabase:
    def __init__(self, tables):
        self.tables = tables

    def table(self, name):
        return _Query(name, self.tables)


def test_existing_rfi_short_circuits_before_team2_or_rfi_generation(monkeypatch):
    import integration.service as service

    case_id = "6a095560-7a9c-40ed-8282-bf34f09d4dd2"
    primary = _FakeSupabase({
        "claims_cases": [{
            "case_id": case_id,
            "case_number": "SP-02-001",
            "pipeline_stage": "COMPLETED",
            "case_audit_summary": None,
        }],
        "rfi_records": [{
            "case_id": case_id,
            "case_number": "SP-02-001",
            "rfi_status": "missing_documents",
            "rfi_payload": {"overall_status": "RFI_REQUIRED"},
        }],
    })
    monkeypatch.setattr(service, "get_primary_client", lambda: primary)

    def should_not_be_called(_primary):
        raise AssertionError("Team 2 lookup should not run for an existing RFI")

    monkeypatch.setattr(service, "get_team2_client", should_not_be_called)
    result = service.generate_or_get_rfi(case_id=case_id)
    assert result["status"] == "ALREADY_EXISTS"
    assert result["rfi_record"]["rfi_payload"]["overall_status"] == "RFI_REQUIRED"




def test_persist_team2_output_upserts_fresh_result_and_metadata():
    from integration.service import _persist_team2_output

    case_id = "49a4ae32-6338-4bd4-8a6b-80f074e5a74"
    case_number = "SP-02-003"
    output = {
        "case_id": case_id,
        "case_number": case_number,
        "diagnosis": "Acute Appendicitis",
        "procedure": "Laparoscopic Appendicectomy",
        "package_match": {"status": "MATCHED", "selected_package_code": "SG017"},
        "completeness": {"status": "INCOMPLETE", "requirements": []},
    }
    audit = {
        "selected_package": {"procedure_code": "SG017B", "package_name": "Appendicectomy", "confidence": 0.75},
        "patient": {"age": 42, "sex": "Female"},
        "preauthorization": {"status": "allowed"},
        "missing_mandatory_docs": ["Patient photograph"],
        "rfi_draft": "Please submit patient photograph",
        "engine_version": "1.4",
        "treatment_date": "2026-11-28",
    }
    client = _FakeSupabase({"package_matching_records": [{
        "case_id": case_id,
        "case_number": case_number,
        "matching_output": {"old": True},
        "source_file": "old-file.json",
    }]})

    _persist_team2_output(
        client,
        case_id=case_id,
        case_number=case_number,
        team2_audit=audit,
        output=output,
    )

    assert len(client.tables["package_matching_records"]) == 1
    saved = client.tables["package_matching_records"][0]
    assert saved["case_id"] == case_id
    assert saved["case_number"] == case_number
    assert saved["matching_output"] == output
    assert saved["source_file"] == "api-generated:SP-02-003"
    assert saved["confidence_score"] == 0.75
    assert saved["missing_count"] == 1


def test_new_rfi_request_runs_team2_even_if_old_team2_output_exists(monkeypatch):
    import integration.service as service

    case_id = "49a4ae32-6338-4bd4-8a6b-80f074e5a74"
    case_number = "SP-02-003"
    stale_output = {"case_id": case_id, "case_number": case_number, "version": "old"}
    case_row = {
        "case_id": case_id,
        "case_number": case_number,
        "pipeline_stage": "COMPLETED",
        "case_audit_summary": {"sprint2_team2": {"output": stale_output}},
    }
    primary = _FakeSupabase({"claims_cases": [case_row], "rfi_records": []})
    team2_client = object()
    fresh_output = {
        "case_id": case_id,
        "case_number": case_number,
        "package_match": {"status": "NO_MATCH", "selected_package_code": None},
        "completeness": {"status": "NOT_CHECKED", "requirements": []},
    }
    calls = []

    monkeypatch.setattr(service, "get_primary_client", lambda: primary)
    monkeypatch.setattr(service, "get_team2_client", lambda _primary: team2_client)
    monkeypatch.setattr(service, "_claim_processing_slot", lambda _primary, _case_id: (True, {"rfi_status": "processing"}))
    monkeypatch.setattr(service, "_run_team2_for_case", lambda p, t, cid, cn: calls.append((p, t, cid, cn)) or fresh_output)
    monkeypatch.setattr(service, "adapt_team2_output", lambda output, **kwargs: {"case_id": kwargs["database_case_id"], "case_number": kwargs["database_case_number"], "package_match": {"status": "NO_MATCH"}})
    monkeypatch.setattr(service, "build_case_result", lambda _adapted: {"overall_status": "PACKAGE_NOT_MATCHED"})
    monkeypatch.setattr(service, "is_rfi_required", lambda _result: False)
    monkeypatch.setattr(service, "save_rfi_record", lambda *args, **kwargs: {"case_id": case_id, "rfi_status": "uncertain"})

    result = service.generate_or_get_rfi(case_id=case_id)

    assert result["status"] == "CREATED"
    assert calls == [(primary, team2_client, case_id, case_number)]


def test_run_team2_for_case_executes_fresh_engine_and_persists_result(monkeypatch):
    import integration.service as service

    case_id = "49a4ae32-6338-4bd4-8a6b-80f074e5a74"
    case_number = "SP-02-003"
    base_output = {
        "case_id": case_id,
        "case_number": case_number,
        "diagnosis": "Acute Appendicitis",
        "procedure": "Laparoscopic Appendicectomy",
        "package_match": {"status": "MATCHED", "selected_package_code": "SG017"},
        "completeness": {"status": "INCOMPLETE", "requirements": []},
    }
    audit = {
        "output": base_output,
        "selected_package": {"package_code": "SG017", "package_name": "Appendicectomy", "procedure_code": "SG017B", "confidence": 0.75},
        "patient": {"age": 42, "sex": "Female"},
        "preauthorization": {"status": "unknown"},
        "missing_mandatory_docs": ["Patient photograph"],
        "rfi_draft": "Please submit Patient photograph",
        "engine_version": "1.4",
        "treatment_date": "2026-11-28",
    }
    refreshed_case = {
        "case_id": case_id,
        "case_number": case_number,
        "pipeline_stage": "COMPLETED",
        "case_audit_summary": {"sprint2_team2": audit},
    }
    engine_calls = []
    persisted = []

    # Import the included Team 2 runner and replace only its database work.
    import db_runner

    def fake_run(primary, catalogue, *, case_numbers, dry, force):
        engine_calls.append((case_numbers, dry, force, catalogue.__class__.__name__))
        return 1

    monkeypatch.setattr(db_runner, "run", fake_run)
    monkeypatch.setattr(service, "_fetch_case", lambda *_args: refreshed_case)
    monkeypatch.setattr(
        service,
        "_persist_team2_output",
        lambda client, **kwargs: persisted.append((client, kwargs)),
    )
    team2_client = object()
    result = service._run_team2_for_case(object(), team2_client, case_id, case_number)

    assert engine_calls == [([case_number], False, True, "Catalog")]
    assert result["case_id"] == case_id
    assert result["package_match"]["confidence_score"] == 0.75
    assert persisted[0][0] is team2_client
    assert persisted[0][1]["case_id"] == case_id
    assert persisted[0][1]["case_number"] == case_number
