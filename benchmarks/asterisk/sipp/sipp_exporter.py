from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, "/app/media")
try:
    from waveform_check import compare_waveforms, load_pcm
except ImportError:
    compare_waveforms = None
    load_pcm = None

ASTERISK_HOST = os.environ.get("ASTERISK_HOST", "asterisk")
ASTERISK_PORT = os.environ.get("ASTERISK_PORT", "5060")
METRICS_PORT = int(os.environ.get("SIPP_METRICS_PORT", "9102"))
STATS_FILE = Path("/tmp/sipp_stats.csv")
ESTIMATE_SETUP_MS = float(os.environ.get("SIPP_ESTIMATE_SETUP_MS", "200.0"))

_lock = threading.Lock()
_state = {
    "calls_created_total": 0,
    "calls_successful_total": 0,
    "calls_failed_total": 0,
    "call_rate_cps": 0.0,
    "target_rate_cps": 0.0,
    "active_calls": 0,
    "response_time_ms": 0.0,
    "estimate_breaches_total": 0,
    "scenario": "idle",
    "running": False,
    "media_ncc": 0.0,
    "media_snr_db": 0.0,
    "media_quality_ok": 0,
    "media_checks_total": 0,
}

_last_media_mtime = 0.0
_ref_pcm_cache = None


def _refresh_media_quality() -> None:
    global _last_media_mtime, _ref_pcm_cache
    if not compare_waveforms or not load_pcm:
        return
    cap_path = Path("/tmp/gclu_media/captured_latest.ulaw")
    ref_path = Path("/app/media/caller_speech_ref.wav")
    if not cap_path.exists() or not ref_path.exists():
        return
    try:
        st = cap_path.stat()
        if st.st_size < 1600 or st.st_mtime == _last_media_mtime:
            return
        if _ref_pcm_cache is None:
            _ref_pcm_cache = load_pcm(ref_path)
        cap_pcm = load_pcm(cap_path)
        res = compare_waveforms(_ref_pcm_cache, cap_pcm)
        _last_media_mtime = st.st_mtime
        with _lock:
            _state["media_ncc"] = float(res.get("ncc", 0.0))
            _state["media_snr_db"] = float(res.get("snr_db", 0.0))
            _state["media_quality_ok"] = 1 if res.get("ok") else 0
            _state["media_checks_total"] += 1
    except Exception:
        pass

# Cumulative across runs
_cum = {
    "created": 0,
    "successful": 0,
    "failed": 0,
    "breaches": 0,
}


def _parse_hhmmss_ms(val: str) -> float:
    # SIPp ResponseTime1(P) / CallLength(P) format is HH:MM:SS:uuuuuu (microseconds)
    if not val:
        return 0.0
    parts = val.strip().split(":")
    if len(parts) == 4:
        try:
            h, m, s, us = int(parts[0]), int(parts[1]), int(parts[2]), int(parts[3])
            return (h * 3600 + m * 60 + s) * 1000.0 + (us / 1000.0)
        except ValueError:
            return 0.0
    try:
        return float(val)
    except ValueError:
        return 0.0


def _tail_stats(stop_evt: threading.Event) -> None:
    last_created = 0
    last_succ = 0
    last_fail = 0
    while not stop_evt.is_set():
        if STATS_FILE.exists():
            try:
                with STATS_FILE.open("r", encoding="utf-8", errors="ignore") as f:
                    rows = list(csv.reader(f, delimiter=";"))
                if len(rows) >= 2:
                    hdr = rows[0]
                    row = rows[-1]
                    data = dict(zip(hdr, row))
                    created = int(data.get("TotalCallCreated", "0") or 0)
                    succ = int(data.get("SuccessfulCall(C)", "0") or 0)
                    fail = int(data.get("FailedCall(C)", "0") or 0)
                    rate = float(data.get("CallRate(P)", "0") or 0)
                    active = int(data.get("CurrentCall", "0") or 0)
                    rtd = _parse_hhmmss_ms(data.get("ResponseTime1(P)", "0"))
                    with _lock:
                        _cum["created"] += max(0, created - last_created)
                        _cum["successful"] += max(0, succ - last_succ)
                        _cum["failed"] += max(0, fail - last_fail)
                        if rtd > ESTIMATE_SETUP_MS:
                            _cum["breaches"] += 1
                        last_created, last_succ, last_fail = created, succ, fail
                        _state["calls_created_total"] = _cum["created"]
                        _state["calls_successful_total"] = _cum["successful"]
                        _state["calls_failed_total"] = _cum["failed"]
                        _state["call_rate_cps"] = rate
                        _state["active_calls"] = active
                        _state["response_time_ms"] = rtd
                        _state["estimate_breaches_total"] = _cum["breaches"]
            except Exception:
                pass
        stop_evt.wait(0.5)


def run_sipp(scenario: str, rate: float, total: int, max_concurrent: int = 50) -> dict:
    xml_map = {
        "dtmf": "/sipp/uac_booking_dtmf.xml",
        "jepa": "/sipp/uac_booking_jepa.xml",
        "transfer": "/sipp/uac_transfer_dtmf.xml",
        "media": "/sipp/uac_media_dtmf.xml",
    }
    xml_path = xml_map.get(scenario, "/sipp/uac_booking_dtmf.xml")
    if STATS_FILE.exists():
        STATS_FILE.unlink()

    with _lock:
        _state["scenario"] = scenario
        _state["target_rate_cps"] = rate
        _state["running"] = True

    stop_evt = threading.Event()
    tailer = threading.Thread(target=_tail_stats, args=(stop_evt,), daemon=True)
    tailer.start()

    cmd = [
        "sipp",
        f"{ASTERISK_HOST}:{ASTERISK_PORT}",
        "-sf", xml_path,
        "-p", "5061",
        "-r", str(rate),
        "-m", str(total),
        "-l", str(max_concurrent),
        "-trace_stat",
        "-stf", str(STATS_FILE),
        "-fd", "1",
        "-nd",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    time.sleep(0.6)
    stop_evt.set()
    tailer.join(timeout=2.0)

    with _lock:
        _state["running"] = False
        _state["call_rate_cps"] = 0.0
        _state["active_calls"] = 0
        snap = dict(_state)

    return {
        "returncode": proc.returncode,
        "scenario": scenario,
        "rate": rate,
        "total": total,
        "stats": snap,
    }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        return

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            body = b'{"status":"ok"}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif parsed.path == "/metrics":
            _refresh_media_quality()
            with _lock:
                s = dict(_state)
            lines = [
                "# HELP sipp_calls_created_total Total SIPp calls created",
                "# TYPE sipp_calls_created_total counter",
                f"sipp_calls_created_total {s['calls_created_total']}",
                "# HELP sipp_calls_successful_total Total SIPp calls succeeded",
                "# TYPE sipp_calls_successful_total counter",
                f"sipp_calls_successful_total {s['calls_successful_total']}",
                "# HELP sipp_calls_failed_total Total SIPp calls failed",
                "# TYPE sipp_calls_failed_total counter",
                f"sipp_calls_failed_total {s['calls_failed_total']}",
                "# HELP sipp_call_rate_cps Current SIPp call rate (calls/sec)",
                "# TYPE sipp_call_rate_cps gauge",
                f"sipp_call_rate_cps {s['call_rate_cps']:.2f}",
                "# HELP sipp_target_rate_cps Target SIPp call rate (calls/sec)",
                "# TYPE sipp_target_rate_cps gauge",
                f"sipp_target_rate_cps {s['target_rate_cps']:.2f}",
                "# HELP sipp_active_calls Current SIPp active calls",
                "# TYPE sipp_active_calls gauge",
                f"sipp_active_calls {s['active_calls']}",
                "# HELP sipp_response_time_ms SIPp INVITE->200 OK response time (ms)",
                "# TYPE sipp_response_time_ms gauge",
                f"sipp_response_time_ms {s['response_time_ms']:.2f}",
                "# HELP sipp_estimate_breaches_total SIPp intervals exceeding 200ms setup estimate",
                "# TYPE sipp_estimate_breaches_total counter",
                f"sipp_estimate_breaches_total {s['estimate_breaches_total']}",
                "# HELP gclu_media_ncc Normalized Cross-Correlation of captured RTP vs reference (target >= 0.90)",
                "# TYPE gclu_media_ncc gauge",
                f"gclu_media_ncc {s['media_ncc']:.4f}",
                "# HELP gclu_media_snr_db Signal-to-Noise Ratio (dB) of captured RTP vs reference (target >= 20 dB)",
                "# TYPE gclu_media_snr_db gauge",
                f"gclu_media_snr_db {s['media_snr_db']:.2f}",
                "# HELP gclu_media_quality_ok Whether latest RTP waveform check passed (1=pass, 0=fail)",
                "# TYPE gclu_media_quality_ok gauge",
                f"gclu_media_quality_ok {s['media_quality_ok']}",
                "# HELP gclu_media_checks_total Total RTP waveform quality checks performed",
                "# TYPE gclu_media_checks_total counter",
                f"gclu_media_checks_total {s['media_checks_total']}",
            ]
            body = ("\n".join(lines) + "\n").encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; version=0.0.4")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif parsed.path == "/run":
            qs = parse_qs(parsed.query)
            scenario = qs.get("scenario", ["dtmf"])[0]
            rate = float(qs.get("rate", ["5"])[0])
            total = int(qs.get("total", ["25"])[0])
            max_conc = int(qs.get("l", ["500"])[0])
            res = run_sipp(scenario, rate, total, max_conc)
            body = json.dumps(res).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()


if __name__ == "__main__":
    srv = ThreadingHTTPServer(("0.0.0.0", METRICS_PORT), Handler)
    print(f"SIPp exporter listening on :{METRICS_PORT}", flush=True)
    srv.serve_forever()
