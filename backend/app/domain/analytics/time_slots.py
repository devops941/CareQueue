from collections import defaultdict
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from app.domain.analytics.waiting_times import compute_summary_stats, extract_metric_values


def _to_local_dt(dt, tz_name: str = "Asia/Kolkata"):
    if not dt:
        return None
    if isinstance(dt, str):
        try:
            dt = datetime.fromisoformat(dt.replace("Z", "+00:00"))
        except Exception:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    try:
        return dt.astimezone(ZoneInfo(tz_name))
    except Exception:
        return dt


def get_time_slot(dt, slot_minutes: int = 60, tz_name: str = "Asia/Kolkata") -> str:
    local_dt = _to_local_dt(dt, tz_name)
    if local_dt:
        total_minutes = local_dt.hour * 60 + local_dt.minute
        slot_start = (total_minutes // slot_minutes) * slot_minutes
        h, m = divmod(slot_start, 60)
        return f"{h:02d}:{m:02d}"
    return "00:00"


def bucket_into_slots(visits: list, slot_minutes: int = 60, tz_name: str = "Asia/Kolkata") -> list:
    result = []
    for v in visits:
        dt = v.get("arrival_time")
        result.append({**v, "time_slot": get_time_slot(dt, slot_minutes, tz_name)})
    return result


def aggregate_by_time_slot(visits: list, metric: str, slot_minutes: int = 60, tz_name: str = "Asia/Kolkata") -> list:
    groups = defaultdict(list)
    for v in visits:
        slot = get_time_slot(v.get("arrival_time"), slot_minutes, tz_name)
        groups[slot].append(v)
    result = []
    for slot in sorted(groups.keys()):
        group_visits = groups[slot]
        if metric == "count":
            result.append({"time_slot": slot, "stats": {"mean": len(group_visits), "count": len(group_visits)}, "count": len(group_visits)})
        else:
            values = extract_metric_values(group_visits, metric)
            result.append({"time_slot": slot, "stats": compute_summary_stats(values), "count": len(group_visits)})
    return result


def compute_heatmap_data(visits: list, metric: str = "count", slot_minutes: int = 60, tz_name: str = "Asia/Kolkata") -> list:
    DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    groups = defaultdict(list)
    for v in visits:
        try:
            local_dt = _to_local_dt(v.get("arrival_time"), tz_name)
            if local_dt:
                slot = get_time_slot(local_dt, slot_minutes, tz_name)
                day = DAY_NAMES[local_dt.weekday()]
                groups[(slot, day)].append(v)
        except Exception:
            pass
    result = []
    for (slot, day), group_visits in groups.items():
        if metric == "count":
            value = len(group_visits)
        else:
            from app.domain.analytics.waiting_times import extract_metric_values
            vals = extract_metric_values(group_visits, metric)
            value = round(sum(vals)/len(vals), 2) if vals else 0
        result.append({"x": slot, "y": day, "value": value, "count": len(group_visits)})
    return result

def find_bottleneck_slots(heatmap_data: list, threshold_percentile: int = 75) -> list:
    import numpy as np
    if not heatmap_data: return []
    values = [d["value"] for d in heatmap_data]
    threshold = np.percentile(values, threshold_percentile)
    result = []
    for d in heatmap_data:
        if d["value"] >= threshold:
            severity = "high" if d["value"] >= np.percentile(values, 90) else "medium"
            result.append({**d, "is_bottleneck": True, "severity": severity})
    return sorted(result, key=lambda x: x["value"], reverse=True)
