"""Durable tenant-scoped operation ledger, bounded retry, and reconciliation (W01-W04)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sqlite3
import time
from typing import Any, Callable, Dict, List, Optional, Tuple


PROMPT_TEMPLATES = {
    "confirmed": "Your booking is confirmed. Reference {booking_ref}.",
    "rejected": "We could not complete your booking request.",
    "unknown": "Your booking status is currently pending verification by an operator.",
}


class OperationLedger:
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS operations (
                tenant_id TEXT NOT NULL,
                operation_id TEXT NOT NULL,
                action_id TEXT NOT NULL,
                payload_hash TEXT NOT NULL,
                status TEXT NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0,
                result_json TEXT,
                needs_operator INTEGER NOT NULL DEFAULT 0,
                updated_at REAL NOT NULL,
                PRIMARY KEY (tenant_id, operation_id)
            )
            """
        )
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def record_pending(self, tenant_id: str, operation_id: str, action_id: str, payload: Dict[str, Any]) -> str:
        payload_hash = hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()
        cur = self.conn.execute(
            "SELECT status, payload_hash FROM operations WHERE tenant_id = ? AND operation_id = ?",
            (tenant_id, operation_id),
        )
        row = cur.fetchone()
        if row:
            if row[1] != payload_hash:
                raise ValueError("operation_id_payload_mismatch")
            return row[0]
        self.conn.execute(
            "INSERT INTO operations (tenant_id, operation_id, action_id, payload_hash, status, attempts, updated_at) "
            "VALUES (?, ?, ?, ?, 'pending', 0, ?)",
            (tenant_id, operation_id, action_id, payload_hash, time.time()),
        )
        self.conn.commit()
        return "pending"

    def get_operation(self, tenant_id: str, operation_id: str) -> Optional[Dict[str, Any]]:
        cur = self.conn.execute(
            "SELECT tenant_id, operation_id, action_id, payload_hash, status, attempts, result_json, needs_operator "
            "FROM operations WHERE tenant_id = ? AND operation_id = ?",
            (tenant_id, operation_id),
        )
        row = cur.fetchone()
        if not row:
            return None
        return {
            "tenant_id": row[0],
            "operation_id": row[1],
            "action_id": row[2],
            "payload_hash": row[3],
            "status": row[4],
            "attempts": row[5],
            "result": json.loads(row[6]) if row[6] else None,
            "needs_operator": bool(row[7]),
        }

    def execute_with_retry(
        self,
        tenant_id: str,
        operation_id: str,
        action_id: str,
        payload: Dict[str, Any],
        sender: Callable[[str, Dict[str, Any]], Tuple[str, Dict[str, Any]]],
        max_attempts: int = 2,
    ) -> Tuple[str, Dict[str, Any]]:
        status = self.record_pending(tenant_id, operation_id, action_id, payload)
        existing = self.get_operation(tenant_id, operation_id)
        if existing and status in ("confirmed", "rejected"):
            return status, existing["result"] or {}

        last_status = "unknown"
        last_body: Dict[str, Any] = {}
        for _ in range(max_attempts):
            self.conn.execute(
                "UPDATE operations SET attempts = attempts + 1, updated_at = ? WHERE tenant_id = ? AND operation_id = ?",
                (time.time(), tenant_id, operation_id),
            )
            self.conn.commit()
            last_status, last_body = sender(operation_id, payload)
            if last_status in ("confirmed", "rejected"):
                self.conn.execute(
                    "UPDATE operations SET status = ?, result_json = ?, needs_operator = 0, updated_at = ? "
                    "WHERE tenant_id = ? AND operation_id = ?",
                    (last_status, json.dumps(last_body), time.time(), tenant_id, operation_id),
                )
                self.conn.commit()
                return last_status, last_body

        self.conn.execute(
            "UPDATE operations SET status = 'unknown', result_json = ?, needs_operator = 1, updated_at = ? "
            "WHERE tenant_id = ? AND operation_id = ?",
            (json.dumps(last_body), time.time(), tenant_id, operation_id),
        )
        self.conn.commit()
        return "unknown", last_body

    def reconcile_unknown(
        self,
        tenant_id: str,
        querier: Callable[[str], Tuple[str, Dict[str, Any]]],
    ) -> List[str]:
        cur = self.conn.execute(
            "SELECT operation_id FROM operations WHERE tenant_id = ? AND status = 'unknown'",
            (tenant_id,),
        )
        resolved: List[str] = []
        for (op_id,) in cur.fetchall():
            status, body = querier(op_id)
            if status in ("confirmed", "rejected"):
                self.conn.execute(
                    "UPDATE operations SET status = ?, result_json = ?, needs_operator = 0, updated_at = ? "
                    "WHERE tenant_id = ? AND operation_id = ?",
                    (status, json.dumps(body), time.time(), tenant_id, op_id),
                )
                resolved.append(op_id)
        self.conn.commit()
        return resolved

    def pending_operator_queue(self, tenant_id: str) -> List[str]:
        cur = self.conn.execute(
            "SELECT operation_id FROM operations WHERE tenant_id = ? AND needs_operator = 1",
            (tenant_id,),
        )
        return [r[0] for r in cur.fetchall()]


def format_booking_outcome_prompt(status: str, result: Optional[Dict[str, Any]] = None) -> str:
    if status == "confirmed" and result and result.get("booking_ref"):
        return PROMPT_TEMPLATES["confirmed"].format(booking_ref=result["booking_ref"])
    if status == "rejected":
        return PROMPT_TEMPLATES["rejected"]
    return PROMPT_TEMPLATES["unknown"]
