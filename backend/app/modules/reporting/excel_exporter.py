import io
from datetime import datetime, date
import openpyxl
from openpyxl.utils import get_column_letter
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

HEADER_FONT = Font(name="Segoe UI", size=10, bold=True, color="FFFFFF")
HEADER_FILL = PatternFill(start_color="0284C7", end_color="0284C7", fill_type="solid")
REGULAR_FONT = Font(name="Segoe UI", size=10)
BORDER_THIN = Border(
    left=Side(style="thin", color="E2E8F0"),
    right=Side(style="thin", color="E2E8F0"),
    top=Side(style="thin", color="E2E8F0"),
    bottom=Side(style="thin", color="E2E8F0"),
)

def format_cell_value(val):
    if val is None:
        return ""
    if isinstance(val, datetime):
        return val.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(val, date):
        return val.strftime("%Y-%m-%d")
    if isinstance(val, float):
        return round(val, 1)
    return val

def visits_to_excel(visits: list) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Patient Visit Flow"

    keys = [
        ("patient_token", "Patient Token"),
        ("visit_date", "Visit Date"),
        ("department_id", "Department"),
        ("visit_type", "Visit Type"),
        ("arrival_time", "Arrival Time"),
        ("registration_time", "Registration Time"),
        ("called_time", "Called Time"),
        ("service_start_time", "Service Start"),
        ("service_end_time", "Service End"),
        ("departure_time", "Departure Time"),
        ("queue_wait_minutes", "Queue Wait (min)"),
        ("service_time_minutes", "Service Time (min)"),
        ("total_visit_minutes", "Total Stay (min)"),
    ]

    # Write Header Row
    ws.append([label for _, label in keys])
    for cell in ws[1]:
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = BORDER_THIN
    ws.row_dimensions[1].height = 26

    # Write Visit Rows
    for row_idx, v in enumerate(visits, start=2):
        row_vals = []
        for key, _ in keys:
            row_vals.append(format_cell_value(v.get(key)))
        ws.append(row_vals)

        for cell in ws[row_idx]:
            cell.font = REGULAR_FONT
            cell.border = BORDER_THIN
            cell.alignment = Alignment(vertical="center")

    # Freeze Header Row & Enable AutoFilter
    ws.freeze_panes = "A2"
    if visits:
        last_col = get_column_letter(len(keys))
        ws.auto_filter.ref = f"A1:{last_col}{len(visits)+1}"

    # Auto-fit Column Widths so Excel NEVER displays ###
    for col in ws.columns:
        max_len = 0
        for cell in col:
            val_str = str(cell.value or "")
            if len(val_str) > max_len:
                max_len = len(val_str)
        col_letter = get_column_letter(col[0].column)
        ws.column_dimensions[col_letter].width = max(max_len + 5, 16)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()

def analytics_to_excel(result: dict) -> bytes:
    wb = openpyxl.Workbook()

    # Sheet 1: Summary Statistics
    ws_sum = wb.active
    ws_sum.title = "Executive Summary"

    ws_sum.append(["CareQueue Executive Summary", ""])
    ws_sum.append(["Generated At", str(result.get("generated_at", ""))])
    ws_sum.append(["Source Data", str(result.get("source", "historical")).upper()])
    ws_sum.append([])
    ws_sum.append(["Metric", "Value"])

    for cell in ws_sum[5]:
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center")

    summary = result.get("summary", {}) or {}
    for k, v in summary.items():
        if v is None:
            val = "N/A"
        elif isinstance(v, float):
            val = round(v, 2)
        else:
            val = v
        ws_sum.append([k.replace("_", " ").title(), val])

    for col in ws_sum.columns:
        max_len = 0
        for cell in col:
            s = str(cell.value or "")
            if len(s) > max_len:
                max_len = len(s)
        col_letter = get_column_letter(col[0].column)
        ws_sum.column_dimensions[col_letter].width = max(max_len + 5, 20)

    # Sheet 2: Breakdown by Group
    breakdown = result.get("breakdown", []) or []
    if breakdown and len(breakdown) > 0:
        ws_bd = wb.create_sheet(title="Breakdown")
        stat_dict = breakdown[0].get("stats") or {}
        stat_keys = list(stat_dict.keys())
        headers = ["Group / Category", "Patient Count"] + [k.replace("_", " ").title() for k in stat_keys]
        ws_bd.append(headers)
        for cell in ws_bd[1]:
            cell.font = HEADER_FONT
            cell.fill = HEADER_FILL
            cell.alignment = Alignment(horizontal="center", vertical="center")

        for b in breakdown:
            row = [b.get("group_label", ""), b.get("count", 0)]
            b_stats = b.get("stats") or {}
            for k in stat_keys:
                val = b_stats.get(k, "")
                row.append(round(val, 2) if isinstance(val, float) else val)
            ws_bd.append(row)

        for col in ws_bd.columns:
            max_len = 0
            for cell in col:
                s = str(cell.value or "")
                if len(s) > max_len:
                    max_len = len(s)
            col_letter = get_column_letter(col[0].column)
            ws_bd.column_dimensions[col_letter].width = max(max_len + 5, 18)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
