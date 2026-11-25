import csv
import io
from datetime import datetime, date

def format_csv_value(val):
    if val is None:
        return ""
    if isinstance(val, datetime):
        return val.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(val, date):
        return val.strftime("%Y-%m-%d")
    if isinstance(val, float):
        return round(val, 1)
    return str(val)

def analytics_to_csv(result: dict) -> str:
    output = io.StringIO()
    writer = csv.writer(output)

    source = result.get("source", "historical").upper()
    writer.writerow([f"SOURCE: {source} DATA"])
    writer.writerow(["Generated at", result.get("generated_at", "")])
    writer.writerow([])

    summary = result.get("summary", {})
    writer.writerow(["SUMMARY STATISTICS"])
    writer.writerow(["Metric", "Value"])
    for k, v in summary.items():
        writer.writerow([k, format_csv_value(v)])
    writer.writerow([])

    breakdown = result.get("breakdown", [])
    if breakdown:
        writer.writerow(["BREAKDOWN"])
        keys = ["group_label", "count"] + list(breakdown[0].get("stats", {}).keys())
        writer.writerow(keys)
        for b in breakdown:
            row = [b.get("group_label", ""), b.get("count", "")]
            for k in list(breakdown[0].get("stats", {}).keys()):
                row.append(format_csv_value(b.get("stats", {}).get(k, "")))
            writer.writerow(row)

    return output.getvalue()

def visits_to_csv(visits: list) -> str:
    if not visits:
        return "No data\n"
    output = io.StringIO()
    keys = [
        "patient_token",
        "visit_date",
        "department_id",
        "visit_type",
        "arrival_time",
        "registration_time",
        "called_time",
        "service_start_time",
        "service_end_time",
        "departure_time",
        "queue_wait_minutes",
        "service_time_minutes",
        "total_visit_minutes",
    ]
    writer = csv.writer(output)
    writer.writerow(keys)
    for v in visits:
        row = [format_csv_value(v.get(k)) for k in keys]
        writer.writerow(row)
    return output.getvalue()
