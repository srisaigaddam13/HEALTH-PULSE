"""
HealthPulse - Personal Symptom & Vitals Tracking System
Author: HealthPulse Educational Team
Description: Pure Python 3 standard-library web server & CLI application to log,
             track, and analyze symptoms, triggers, medications, and vitals
             with persistent JSON storage and a live browser dashboard.
Dependencies: Python standard library only (http.server, urllib, json, os, datetime, socket, sys, webbrowser).
"""

import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
import socket
import sys
import urllib.parse
import webbrowser

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(BASE_DIR, "symptoms.json")
REPORT_FILE = os.path.join(BASE_DIR, "health_report.txt")
CSV_FILE = os.path.join(BASE_DIR, "symptoms.csv")
DASHBOARD_FILE = os.path.join(BASE_DIR, "dashboard.html")
DISCLAIMER = "For personal tracking only; not a substitute for professional medical advice."


# ============================================================================
# DATA PERSISTENCE & VALIDATION
# ============================================================================

def load_data(filepath=DATA_FILE):
    """Load symptom records from JSON file. Returns [] on missing/corrupted file."""
    if not os.path.exists(filepath):
        return []
    try:
        with open(filepath, "r", encoding="utf-8") as file:
            data = json.load(file)
            return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError) as error:
        print(f"Warning: Could not read '{filepath}' ({error}). Starting empty.")
        return []


def save_data(records, filepath=DATA_FILE):
    """Save records list to JSON file with indentation."""
    try:
        with open(filepath, "w", encoding="utf-8") as file:
            json.dump(records, file, indent=4)
        return True
    except OSError as error:
        print(f"Error saving data to '{filepath}': {error}")
        return False


def get_next_id(records):
    """Generate next auto-increment integer ID."""
    return max((r.get("id", 0) for r in records if isinstance(r.get("id"), int)), default=0) + 1


def validate_record_payload(payload, is_update=False, existing=None):
    """
    Validate and normalize symptom payload fields.
    Returns (cleaned_dict, error_message_or_None).
    """
    if not isinstance(payload, dict):
        return None, "Payload must be a JSON object."

    base = dict(existing) if existing else {}

    # Symptom name
    if not is_update or "symptom" in payload:
        raw_sym = payload.get("symptom")
        if not isinstance(raw_sym, str) or not raw_sym.strip():
            return None, "Symptom name is required and must be non-empty."
        base["symptom"] = raw_sym.strip().lower()

    # Severity (1-10)
    if not is_update or "severity" in payload:
        try:
            sev = int(payload.get("severity"))
        except (TypeError, ValueError):
            return None, "Severity must be an integer between 1 and 10."
        if not (1 <= sev <= 10):
            return None, "Severity must be between 1 and 10."
        base["severity"] = sev

    # Date (YYYY-MM-DD)
    if not is_update or "date" in payload:
        raw_date = payload.get("date")
        if raw_date is None or (isinstance(raw_date, str) and not raw_date.strip()):
            base["date"] = datetime.date.today().strftime("%Y-%m-%d")
        elif isinstance(raw_date, str):
            date_str = raw_date.strip()
            try:
                datetime.datetime.strptime(date_str, "%Y-%m-%d")
                base["date"] = date_str
            except ValueError:
                return None, "Invalid date format. Use YYYY-MM-DD."
        else:
            return None, "Date must be a string in YYYY-MM-DD format."

    # Optional BPM
    if "bpm" in payload:
        raw_bpm = payload.get("bpm")
        if raw_bpm in (None, ""):
            base["bpm"] = None
        else:
            try:
                bpm = int(raw_bpm)
                if not (30 <= bpm <= 220):
                    return None, "Heart rate (BPM) must be between 30 and 220."
                base["bpm"] = bpm
            except (TypeError, ValueError):
                return None, "Heart rate (BPM) must be a valid integer."

    # Optional string fields
    for field, default in [
        ("time_of_day", "Evening"),
        ("triggers", ""),
        ("medication", ""),
        ("relief", "N/A"),
        ("temp", ""),
        ("notes", ""),
    ]:
        if field in payload:
            val = payload.get(field)
            base[field] = val.strip() if isinstance(val, str) else ""
        elif field not in base:
            base[field] = default

    return base, None


# ============================================================================
# ANALYTICS & REPORT GENERATION
# ============================================================================

def build_summary(records):
    """Compute summary statistics, triggers, vitals, and unbiased 7-day trend."""
    if not records:
        return {
            "total_entries": 0,
            "unique_symptoms": 0,
            "overall_avg": 0.0,
            "vitality_score": 100,
            "most_frequent": "None",
            "most_frequent_count": 0,
            "most_severe": None,
            "top_trigger": "--",
            "peak_time": "--",
            "last_bpm": None,
            "last_temp": None,
            "breakdown": {},
            "recent_count": 0,
            "recent_avg": 0.0,
            "trend_message": "No symptom data logged yet.",
            "trend_status": "none",
            "report_text": "No symptom records found. Add symptoms to generate a summary.",
            "disclaimer": DISCLAIMER,
        }

    total_entries = len(records)
    unique_symptoms = len({r["symptom"].lower() for r in records})
    overall_avg = sum(r["severity"] for r in records) / total_entries
    vitality_score = max(10, min(100, int(100 - (overall_avg * 7.5))))

    symptom_stats = {}
    trigger_counts = {}
    time_counts = {}
    med_relief = {"Yes": 0, "Partial": 0, "No": 0}

    for r in records:
        name = r["symptom"].lower()
        symptom_stats.setdefault(name, {"count": 0, "total_sev": 0})
        symptom_stats[name]["count"] += 1
        symptom_stats[name]["total_sev"] += r["severity"]

        for trig in (r.get("triggers") or "").split(","):
            t = trig.strip().lower()
            if t:
                trigger_counts[t] = trigger_counts.get(t, 0) + 1

        tod = r.get("time_of_day") or "Unknown"
        time_counts[tod] = time_counts.get(tod, 0) + 1

        rel = r.get("relief")
        if rel in med_relief:
            med_relief[rel] += 1

    most_freq_name, most_freq_data = max(symptom_stats.items(), key=lambda x: x[1]["count"])
    most_severe_entry = max(records, key=lambda r: r["severity"])
    top_trigger = max(trigger_counts.items(), key=lambda x: x[1])[0] if trigger_counts else "--"
    peak_time = max(time_counts.items(), key=lambda x: x[1])[0] if time_counts else "--"

    sorted_by_date = sorted(records, key=lambda r: (r.get("date", ""), r.get("id", 0)))
    last_bpm = next((r["bpm"] for r in reversed(sorted_by_date) if r.get("bpm")), None)
    last_temp = next((r["temp"] for r in reversed(sorted_by_date) if r.get("temp")), None)

    # Unbiased 7-day trend: compare last 7 days vs older baseline (or 3d vs prior 4d)
    today = datetime.date.today()
    seven_days_ago = today - datetime.timedelta(days=7)
    recent_records, older_records = [], []
    for r in records:
        try:
            d = datetime.datetime.strptime(r["date"], "%Y-%m-%d").date()
            if d > today:
                continue
            if d >= seven_days_ago:
                recent_records.append(r)
            else:
                older_records.append(r)
        except (ValueError, KeyError):
            continue

    recent_count = len(recent_records)
    recent_avg = (sum(r["severity"] for r in recent_records) / recent_count) if recent_count else 0.0

    if recent_count > 0:
        if older_records:
            baseline_avg = sum(r["severity"] for r in older_records) / len(older_records)
            diff = recent_avg - baseline_avg
            baseline_label = "prior baseline"
        elif recent_count >= 2:
            three_days_ago = today - datetime.timedelta(days=3)
            last_3 = [r for r in recent_records if datetime.datetime.strptime(r["date"], "%Y-%m-%d").date() >= three_days_ago]
            prev_4 = [r for r in recent_records if datetime.datetime.strptime(r["date"], "%Y-%m-%d").date() < three_days_ago]
            if last_3 and prev_4:
                diff = (sum(r["severity"] for r in last_3) / len(last_3)) - (sum(r["severity"] for r in prev_4) / len(prev_4))
                baseline_label = "earlier this week"
            else:
                diff = 0.0
                baseline_label = "this week"
        else:
            diff = 0.0
            baseline_label = "initial baseline"

        if diff > 0.5:
            trend_msg = f"WORSE than {baseline_label} (+{diff:.2f}). Consider resting or consulting a doctor."
            trend_status = "worse"
        elif diff < -0.5:
            trend_msg = f"BETTER than {baseline_label} ({diff:.2f}). Symptoms are improving!"
            trend_status = "improving"
        else:
            trend_msg = f"STABLE (consistent with {baseline_label})."
            trend_status = "stable"
    else:
        trend_msg = "No symptoms logged in the past 7 days."
        trend_status = "none"

    lines = [
        "=" * 68,
        "           HEALTHPULSE - CLINICAL SUMMARY & INSIGHTS REPORT",
        f"           Generated: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "=" * 68,
        f"* Total Logged Entries    : {total_entries}",
        f"* Unique Symptoms Tracked : {unique_symptoms}",
        f"* Overall Average Severity: {overall_avg:.2f} / 10 (Vitality Index: {vitality_score}%)",
        f"* Most Frequent Symptom   : '{most_freq_name}' ({most_freq_data['count']} occurrence(s))",
        f"* Peak Severity Incident  : '{most_severe_entry['symptom']}' ({most_severe_entry['severity']}/10 on {most_severe_entry['date']})",
        f"* Top Identified Trigger  : {top_trigger}",
        f"* Most Common Time of Day : {peak_time}",
        f"* Remedy Relief Summary   : Yes={med_relief['Yes']}, Partial={med_relief['Partial']}, No={med_relief['No']}",
    ]
    if last_bpm or last_temp:
        lines.append(f"* Latest Recorded Vitals  : BPM={last_bpm or '--'}, Temp={last_temp or '--'}")

    lines.extend(["\n" + "-" * 68, f"{'Symptom':<26} {'Occurrences':<15} {'Avg Severity':<15}", "-" * 68])
    breakdown_dict = {}
    for sym_name, stats in sorted(symptom_stats.items()):
        avg_sev = stats["total_sev"] / stats["count"]
        breakdown_dict[sym_name] = {"count": stats["count"], "avg_severity": round(avg_sev, 2)}
        lines.append(f"{sym_name.capitalize():<26} {stats['count']:<15} {avg_sev:.2f}/10")
    lines.append("-" * 68)

    lines.extend([
        "\n--- 7-Day Activity & Trend ---",
        f"* Entries in last 7 days  : {recent_count}",
        f"* 7-day average severity  : {recent_avg:.2f} / 10" if recent_count else "* 7-day average severity  : N/A",
        f"* Trend Evaluation        : {trend_msg}",
        "\n" + "=" * 68,
        f"DISCLAIMER: {DISCLAIMER}",
        "=" * 68,
    ])

    return {
        "total_entries": total_entries,
        "unique_symptoms": unique_symptoms,
        "overall_avg": round(overall_avg, 2),
        "vitality_score": vitality_score,
        "most_frequent": most_freq_name,
        "most_frequent_count": most_freq_data["count"],
        "most_severe": most_severe_entry,
        "top_trigger": top_trigger,
        "peak_time": peak_time,
        "last_bpm": last_bpm,
        "last_temp": last_temp,
        "breakdown": breakdown_dict,
        "recent_count": recent_count,
        "recent_avg": round(recent_avg, 2),
        "trend_message": trend_msg,
        "trend_status": trend_status,
        "report_text": "\n".join(lines),
        "disclaimer": DISCLAIMER,
    }


def generate_csv(records):
    """Generate RFC 4180 CSV string including context and vitals columns."""
    headers = ["id", "date", "time_of_day", "symptom", "severity", "triggers", "medication", "relief", "bpm", "temp", "notes"]
    lines = [",".join(headers)]
    for r in sorted(records, key=lambda x: (x.get("date", ""), x.get("id", 0))):
        row = []
        for h in headers:
            val = "" if r.get(h) is None else str(r.get(h, ""))
            val = val.replace('"', '""')
            row.append(f'"{val}"')
        lines.append(",".join(row))
    return "\n".join(lines)


# ============================================================================
# HTTP REQUEST HANDLER
# ============================================================================

class HealthPulseRequestHandler(BaseHTTPRequestHandler):
    """Standard-library HTTP Handler serving dashboard.html and JSON REST APIs."""

    def log_message(self, format_str, *args):
        pass

    def send_json(self, status_code, payload):
        data = json.dumps(payload).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def read_json_body(self):
        try:
            content_len = int(self.headers.get("Content-Length", 0))
        except ValueError:
            return None, "Invalid Content-Length header."
        raw_body = self.rfile.read(content_len).decode("utf-8", errors="replace")
        try:
            return json.loads(raw_body), None
        except json.JSONDecodeError:
            return None, "Invalid JSON body."

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path

        if path in ("/", "/index.html"):
            if os.path.exists(DASHBOARD_FILE):
                with open(DASHBOARD_FILE, "rb") as f:
                    content = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)
            else:
                msg = b"<h1>dashboard.html not found</h1>"
                self.send_response(404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(msg)))
                self.end_headers()
                self.wfile.write(msg)

        elif path == "/api/symptoms":
            self.send_json(200, load_data())

        elif path == "/api/summary":
            self.send_json(200, build_summary(load_data()))

        elif path == "/api/export/csv":
            csv_content = generate_csv(load_data())
            try:
                with open(CSV_FILE, "w", encoding="utf-8") as f:
                    f.write(csv_content)
            except OSError:
                pass
            data = csv_content.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", "attachment; filename=symptoms.csv")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path

        if path == "/api/symptoms":
            payload, err = self.read_json_body()
            if err:
                self.send_json(400, {"error": err})
                return

            cleaned, val_err = validate_record_payload(payload)
            if val_err:
                self.send_json(400, {"error": val_err})
                return

            records = load_data()
            cleaned["id"] = get_next_id(records)
            records.append(cleaned)
            save_data(records)
            print(f"[OK] Added ID #{cleaned['id']}: {cleaned['symptom']} ({cleaned['severity']}/10)")
            self.send_json(201, cleaned)

        elif path == "/api/import":
            payload, err = self.read_json_body()
            if err or not isinstance(payload, list):
                self.send_json(400, {"error": err or "Backup must be a JSON list."})
                return
            validated = []
            for idx, item in enumerate(payload, start=1):
                cleaned, val_err = validate_record_payload(item)
                if val_err:
                    self.send_json(400, {"error": f"Item {idx}: {val_err}"})
                    return
                cleaned["id"] = idx
                validated.append(cleaned)
            save_data(validated)
            print(f"[OK] Restored {len(validated)} record(s) from backup.")
            self.send_json(200, {"restored": len(validated)})

        elif path == "/api/export":
            report_text = build_summary(load_data())["report_text"]
            try:
                with open(REPORT_FILE, "w", encoding="utf-8") as file:
                    file.write(report_text)
                msg = f"Report exported to '{REPORT_FILE}'."
                print(f"[OK] {msg}")
                self.send_json(200, {"message": msg, "report_text": report_text})
            except OSError as error:
                self.send_json(500, {"error": str(error)})

        else:
            self.send_response(404)
            self.end_headers()

    def do_PUT(self):
        path = urllib.parse.urlparse(self.path).path
        if path != "/api/symptoms":
            self.send_response(404)
            self.end_headers()
            return

        payload, err = self.read_json_body()
        if err:
            self.send_json(400, {"error": err})
            return

        target_id = payload.get("id")
        records = load_data()
        idx = next((i for i, r in enumerate(records) if r.get("id") == target_id), -1)
        if idx == -1:
            self.send_json(404, {"error": f"Record ID {target_id} not found."})
            return

        cleaned, val_err = validate_record_payload(payload, is_update=True, existing=records[idx])
        if val_err:
            self.send_json(400, {"error": val_err})
            return

        records[idx] = cleaned
        save_data(records)
        print(f"[OK] Updated ID #{target_id}")
        self.send_json(200, cleaned)

    def do_DELETE(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/api/symptoms":
            self.send_response(404)
            self.end_headers()
            return

        id_list = urllib.parse.parse_qs(parsed.query).get("id", [])
        if not id_list:
            self.send_json(400, {"error": "Missing 'id' query parameter."})
            return
        try:
            target_id = int(id_list[0])
        except ValueError:
            self.send_json(400, {"error": "Invalid ID format."})
            return

        records = load_data()
        new_records = [r for r in records if r.get("id") != target_id]
        if len(new_records) == len(records):
            self.send_json(404, {"error": f"Record ID {target_id} not found."})
            return

        save_data(new_records)
        print(f"[OK] Deleted ID #{target_id}")
        self.send_json(200, {"success": True, "id": target_id})


# ============================================================================
# SERVER LAUNCHER & CLI FALLBACK
# ============================================================================

def find_free_port(start_port=8000):
    """Find the first available local port starting from start_port."""
    for port in range(start_port, start_port + 20):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind(("127.0.0.1", port))
                return port
        except OSError:
            continue
    return start_port


def run_server():
    """Start HealthPulse HTTP server and open browser."""
    port = find_free_port(8000)
    httpd = HTTPServer(("127.0.0.1", port), HealthPulseRequestHandler)
    url = f"http://127.0.0.1:{port}"

    print("\n" + "=" * 68, flush=True)
    print("   [+] HEALTHPULSE v2.5 - PERSONAL SYMPTOM & VITALS TRACKER", flush=True)
    print("=" * 68, flush=True)
    print(f"  * Web Server URL        : {url}", flush=True)
    print(f"  * Persistent Database   : {DATA_FILE}", flush=True)
    print(f"  * Report Export Target  : {REPORT_FILE}", flush=True)
    print("  * Opening your default browser now...", flush=True)
    print("=" * 68, flush=True)
    print("  >> Press Ctrl+C in this terminal to stop the server.\n", flush=True)

    try:
        webbrowser.open(url)
    except Exception as e:
        print(f"Could not open browser automatically ({e}). Visit {url}")

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[+] HealthPulse server stopped cleanly.")
        httpd.server_close()


def run_cli():
    """Full console menu fallback (run with: python healthpulse.py --cli)."""
    records = load_data()
    print(f"\nHealthPulse CLI Mode — Loaded {len(records)} record(s).")

    while True:
        print("\n1. Add  2. View  3. Update  4. Delete  5. Search  6. Summary  7. Export  8. Browser  9. Exit")
        choice = input("Select (1-9): ").strip()
        if choice == "9":
            break
        elif choice == "8":
            run_server()
            break
        elif choice == "1":
            payload = {
                "symptom": input("Symptom: "),
                "severity": input("Severity (1-10): "),
                "date": input("Date (YYYY-MM-DD) [Today]: "),
                "triggers": input("Triggers (optional): "),
                "medication": input("Medication (optional): "),
                "notes": input("Notes (optional): "),
            }
            cleaned, err = validate_record_payload(payload)
            if err:
                print(f"Error: {err}")
            else:
                cleaned["id"] = get_next_id(records)
                records.append(cleaned)
                save_data(records)
                print(f"[OK] Added ID #{cleaned['id']}")
        elif choice == "2":
            for r in sorted(records, key=lambda x: (x.get("date", ""), x.get("id", 0))):
                print(f"#{r['id']} | {r['date']} | {r['symptom']} ({r['severity']}/10) | Triggers: {r.get('triggers') or '-'} | Med: {r.get('medication') or '-'}")
        elif choice == "3":
            try:
                tid = int(input("ID to update: "))
            except ValueError:
                print("Invalid ID.")
                continue
            idx = next((i for i, r in enumerate(records) if r.get("id") == tid), -1)
            if idx == -1:
                print("Not found.")
                continue
            upd = {}
            for k in ("symptom", "severity", "date", "triggers", "medication", "notes"):
                v = input(f"{k.capitalize()} [{records[idx].get(k, '')}]: ").strip()
                if v:
                    upd[k] = v
            cleaned, err = validate_record_payload(upd, is_update=True, existing=records[idx])
            if err:
                print(f"Error: {err}")
            else:
                records[idx] = cleaned
                save_data(records)
                print("[OK] Updated.")
        elif choice == "4":
            try:
                tid = int(input("ID to delete: "))
            except ValueError:
                continue
            if input(f"Delete #{tid}? (y/n): ").strip().lower() == "y":
                records = [r for r in records if r.get("id") != tid]
                save_data(records)
                print("[OK] Deleted.")
        elif choice == "5":
            q = input("Search: ").strip().lower()
            for r in records:
                if q in r.get("symptom", "").lower():
                    print(f"#{r['id']} | {r['date']} | {r['symptom']} ({r['severity']}/10)")
        elif choice == "6":
            print("\n" + build_summary(records)["report_text"])
        elif choice == "7":
            with open(REPORT_FILE, "w", encoding="utf-8") as f:
                f.write(build_summary(records)["report_text"])
            print(f"[OK] Exported to '{REPORT_FILE}'.")


if __name__ == "__main__":
    if "--cli" in sys.argv:
        run_cli()
    else:
        run_server()
