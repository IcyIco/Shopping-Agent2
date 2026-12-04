import json
import logging
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import pytest
from pydantic import ValidationError

from app.factory import create_app
from app.schemas.sessions import MessageInput
from test_health import config


def test_request_ids_log_route_templates_and_omit_sensitive_inputs(caplog):
    app = create_app(config())
    marker = "private-probe"
    with TestClient(app) as client, caplog.at_level(logging.INFO, logger="shopping.events"):
        ok = client.get("/health", params={"secret": marker}, headers={"X-Request-ID": marker})
        foreign = client.get(f"/sessions/{uuid4()}", headers={"Authorization": "Bearer " + marker})
        missing = client.get(f"/missing-{marker}")
        invalid = client.post("/auth/register", json={"username": "test", "password": "x7Q!"})
        assert [r.status_code for r in (ok, foreign, missing, invalid)] == [200, 401, 404, 422]
        assert "x7Q!" not in invalid.text
        assert set(invalid.json()["detail"][0]) == {"type", "msg", "loc"}
        spec = client.get("/openapi.json")
        paths = spec.json()["paths"]
    assert set(paths["/sessions/{session_id}/messages"]) == {"get"}
    assert paths["/sessions/{session_id}/messages"]["get"]["security"]
    ids = [str(UUID(r.headers["x-request-id"])) for r in (ok, foreign, missing, invalid)]
    assert len(set(ids)) == len(ids)
    logs = [r.getMessage() for r in caplog.records if r.name == "shopping.events"]
    http = {r["request_id"]: r for r in map(json.loads, logs) if r["event"] == "http"}
    for request_id, status, route in zip(ids, [200, 401, 404, 422],
                                          ["/health", "/sessions/{session_id}", "<unmatched>", "/auth/register"], strict=True):
        record = http[request_id]
        assert (record["trace_id"], record["route"], record["status"]) == (request_id, route, status)
        assert record["duration_ms"] >= 0
    assert http[spec.headers["x-request-id"]]["route"] == "/openapi.json"
    assert all(marker not in line and "x7Q!" not in line for line in logs)


def test_invalid_role_and_tool_metadata_are_rejected_before_persistence():
    for entry in [{"role": "admin", "content": "x"}, {"role": "tool", "content": "x"},
                  {"role": "user", "payload": {"tool_calls": [{"id": "x"}]}},
                  {"role": "system", "payload": {"tool_call_id": "x"}},
                  {"role": "assistant", "payload": {"tool_calls": [{"id": "x"}, {"id": "x"}]}}]:
        with pytest.raises(ValidationError):
            MessageInput(**entry)
