"""Tests for recording API, caller authorization, durable ledger, and booking write flow (C08, C13, W01-W05)."""
import json
import sys
from pathlib import Path
import urllib.request
import urllib.error

COMMON = Path(__file__).resolve().parents[1]
if str(COMMON) not in sys.path:
    sys.path.insert(0, str(COMMON))

from gclu_recording_api import RecordingAPIState, start_recording_server
from gclu_operation_ledger import OperationLedger, format_booking_outcome_prompt


def _post_json(url: str, body: dict, headers: dict | None = None):
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", **(headers or {})},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=2.0) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        return exc.code, json.loads(raw.decode("utf-8")) if raw else {}


def test_recording_api_caller_authorization_c08_c13():
    server, state, url = start_recording_server()
    try:
        # Authorized caller
        code, body = _post_json(f"{url}/orders/lookup", {"order_id": "123456", "caller_id": "+61400111222"})
        assert code == 200 and body["status"] == "dispatched"

        # Wrong caller discloses no order data
        code, body = _post_json(f"{url}/orders/lookup", {"order_id": "123456", "caller_id": "+61400000000"})
        assert code == 403 and "dispatched" not in json.dumps(body)

        # Expired authorization discloses no order data
        code, body = _post_json(f"{url}/orders/lookup", {"order_id": "654321", "caller_id": "+61400999888"})
        assert code == 403 and "expired" not in json.dumps(body)
    finally:
        server.shutdown()
        server.server_close()


def test_durable_ledger_dedup_and_lost_reply_reconciliation_w01_to_w05(tmp_path):
    db_path = tmp_path / "ledger.sqlite"
    server, state, url = start_recording_server()
    try:
        ledger = OperationLedger(db_path)
        op_id = "demo-bistro:restaurant-booking:1:call-1:1"
        payload = {"party_size": "4", "reservation_time": "19:00", "operation_id": op_id}

        # W01: Persist pending before first attempt and survive restart
        assert ledger.record_pending("demo-bistro", op_id, "act_book_table", payload) == "pending"
        ledger.close()

        ledger = OperationLedger(db_path)
        rec = ledger.get_operation("demo-bistro", op_id)
        assert rec is not None and rec["status"] == "pending"

        # W03: Simulate lost reply (backend committed effect, HTTP 502 empty body)
        state.fault_mode = "lost_reply"

        def sender(oid: str, pl: dict):
            code, body = _post_json(f"{url}/bookings", {**pl, "operation_id": oid})
            if code == 200 and body.get("status") == "confirmed":
                return "confirmed", body
            if code == 422:
                return "rejected", body
            return "unknown", body

        status, _ = ledger.execute_with_retry("demo-bistro", op_id, "act_book_table", payload, sender, max_attempts=2)
        assert status == "unknown"
        assert state.effects_by_op[op_id] == 1
        assert op_id in ledger.pending_operator_queue("demo-bistro")
        assert "pending verification" in format_booking_outcome_prompt(status)

        # Reconcile via backend status endpoint without creating a second effect
        state.fault_mode = None

        def querier(oid: str):
            with urllib.request.urlopen(f"{url}/operations/{oid}", timeout=2.0) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return data["status"], data

        resolved = ledger.reconcile_unknown("demo-bistro", querier)
        assert resolved == [op_id]
        assert state.effects_by_op[op_id] == 1
        assert ledger.pending_operator_queue("demo-bistro") == []

        rec_after = ledger.get_operation("demo-bistro", op_id)
        assert rec_after is not None and rec_after["status"] == "confirmed"
        assert "RB-001" in format_booking_outcome_prompt("confirmed", rec_after["result"])

        # W02: Duplicate delivery produces zero additional effects
        status2, _ = ledger.execute_with_retry("demo-bistro", op_id, "act_book_table", payload, sender, max_attempts=2)
        assert status2 == "confirmed"
        assert state.effects_by_op[op_id] == 1
        ledger.close()
    finally:
        server.shutdown()
        server.server_close()
