import io
import re
from datetime import date, datetime
from typing import Optional
import pandas as pd
from app.modules.planner.schemas import (
    BestArrivalWindow,
    PlannerAssessRequest,
    PlannerAssessResponse,
    SlotAssessment,
    TokenArrivalAdvice,
)


def _to_mins(hhmm: str) -> int:
    parts = hhmm.strip().split(":")
    if len(parts) != 2:
        raise ValueError(f"Invalid time format '{hhmm}'. Expected HH:MM.")
    h, m = int(parts[0]), int(parts[1])
    if not (0 <= h <= 23 and 0 <= m <= 59):
        raise ValueError(f"Time out of range: '{hhmm}'.")
    return h * 60 + m


def _to_hhmm(mins: int) -> str:
    mins = max(0, min(mins, 24 * 60 - 1))
    h, m = divmod(int(round(mins)), 60)
    return f"{h:02d}:{m:02d}"


def _to_12h(mins: int) -> str:
    mins = max(0, min(mins, 24 * 60 - 1))
    h, m = divmod(int(round(mins)), 60)
    suffix = "AM" if h < 12 else "PM"
    h12 = h % 12 or 12
    return f"{h12:02d}:{m:02d} {suffix}"


def _merge_breaks(breaks: list, in_mins: int, out_mins: int) -> list[tuple[int, int, str]]:
    intervals = []
    for b in breaks:
        bs = max(in_mins, _to_mins(b.start))
        be = min(out_mins, _to_mins(b.end))
        if be > bs:
            intervals.append((bs, be, b.label or "Break"))
    if not intervals:
        return []
    intervals.sort(key=lambda x: x[0])
    merged = [intervals[0]]
    for bs, be, label in intervals[1:]:
        prev_s, prev_e, prev_l = merged[-1]
        if bs <= prev_e:
            merged[-1] = (prev_s, max(prev_e, be), f"{prev_l} / {label}" if label != prev_l else prev_l)
        else:
            merged.append((bs, be, label))
    return merged


def _overlap(a_start: int, a_end: int, b_start: int, b_end: int) -> int:
    return max(0, min(a_end, b_end) - max(a_start, b_start))


def _allocate_counts(total: int, weights: list[float]) -> list[int]:
    if total <= 0 or not weights:
        return [0] * len(weights)
    w_sum = sum(weights)
    if w_sum <= 0:
        return [0] * len(weights)
    raw = [(total * w) / w_sum for w in weights]
    floors = [int(x) for x in raw]
    remainder = total - sum(floors)
    order = sorted(range(len(weights)), key=lambda i: raw[i] - floors[i], reverse=True)
    for idx in order[:remainder]:
        floors[idx] += 1
    return floors


def _skip_breaks(t: float, merged_breaks: list[tuple[int, int, str]]) -> float:
    for bs, be, _ in merged_breaks:
        if bs <= t < be:
            t = float(be)
    return t


def _parse_flexible_time_to_mins(val) -> Optional[int]:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return None
    if isinstance(val, (datetime, pd.Timestamp)):
        return val.hour * 60 + val.minute
    s = str(val).strip()
    if not s or s.lower() in ("nan", "none", "nat"):
        return None
    # Match HH:MM AM/PM or HH:MM(:SS)
    m_ampm = re.search(r"(\d{1,2}):(\d{2})(?::\d{2})?\s*(AM|PM)", s, re.IGNORECASE)
    if m_ampm:
        h, m, ap = int(m_ampm.group(1)), int(m_ampm.group(2)), m_ampm.group(3).upper()
        if ap == "PM" and h != 12:
            h += 12
        elif ap == "AM" and h == 12:
            h = 0
        if 0 <= h <= 23 and 0 <= m <= 59:
            return h * 60 + m
    m_24 = re.search(r"(?:^|\s|T)(\d{1,2}):(\d{2})(?::\d{2})?", s)
    if m_24:
        h, m = int(m_24.group(1)), int(m_24.group(2))
        if 0 <= h <= 23 and 0 <= m <= 59:
            return h * 60 + m
    return None


def _normalize_category(val) -> str:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return "pre_booked"
    s = str(val).strip().lower().replace("-", "_").replace(" ", "_")
    if any(k in s for k in ("emerg", "urgent", "crit")):
        return "emergency"
    if any(k in s for k in ("walk", "unsched", "spot")):
        return "walk_in"
    return "pre_booked"


def parse_appointments_file(file_bytes: bytes, filename: str) -> list[dict]:
    """Parse uploaded CSV/XLSX appointment list into normalized appointment dicts."""
    lower = (filename or "").lower()
    if lower.endswith((".xlsx", ".xls")):
        df = pd.read_excel(io.BytesIO(file_bytes))
    else:
        df = pd.read_csv(io.BytesIO(file_bytes))

    if df.empty:
        raise ValueError("Uploaded file contains no rows.")

    col_map = {str(c).strip().lower().replace(" ", "_"): c for c in df.columns}

    def find_col(candidates: list[str]) -> Optional[str]:
        for cand in candidates:
            if cand in col_map:
                return col_map[cand]
        for norm, orig in col_map.items():
            if any(cand in norm for cand in candidates):
                return orig
        return None

    time_col = find_col(["appointment_time", "scheduled_time", "slot_time", "arrival_time", "time"])
    if not time_col:
        raise ValueError(
            "Could not find a time column. Expected a column like 'appointment_time', 'slot_time', or 'arrival_time'."
        )

    token_col = find_col(["patient_token", "token", "appointment_id", "patient_name", "name", "patient_id", "id"])
    type_col = find_col(["visit_type", "category", "booking_type", "type"])
    dur_col = find_col(["consult_minutes", "duration", "service_minutes"])

    parsed = []
    for idx, row in df.iterrows():
        mins = _parse_flexible_time_to_mins(row[time_col])
        if mins is None:
            continue
        label = str(row[token_col]).strip() if token_col and pd.notna(row[token_col]) else f"APT-{idx + 1:03d}"
        cat = _normalize_category(row[type_col]) if type_col else "pre_booked"
        dur = None
        if dur_col and pd.notna(row[dur_col]):
            try:
                dur = float(row[dur_col])
            except Exception:
                dur = None
        parsed.append({
            "label": label,
            "arrival_mins": mins,
            "category": cat,
            "consult_minutes": dur,
        })

    if not parsed:
        raise ValueError("No valid appointment times found in the uploaded file.")

    parsed.sort(key=lambda r: r["arrival_mins"])
    return parsed


def run_planner_assessment(
    req: PlannerAssessRequest,
    historical_hourly_weights: Optional[dict[int, float]] = None,
    custom_appointments: Optional[list[dict]] = None,
    uploaded_filename: Optional[str] = None,
) -> PlannerAssessResponse:
    in_mins = _to_mins(req.in_time)
    out_mins = _to_mins(req.out_time)
    if out_mins <= in_mins:
        raise ValueError("Doctor Out-Time must be after In-Time.")

    merged_breaks = _merge_breaks(req.breaks, in_mins, out_mins)
    total_shift_minutes = out_mins - in_mins
    total_break_minutes = sum(be - bs for bs, be, _ in merged_breaks)
    effective_working_minutes = max(0, total_shift_minutes - total_break_minutes)

    if effective_working_minutes <= 0:
        raise ValueError("Effective working time is 0 minutes after subtracting breaks.")

    # Calculate max patient capacity accounting for emergency buffer duration
    csv_mode = custom_appointments is not None
    csv_pre_booked = 0
    csv_walkin = 0
    csv_emerg = 0
    if csv_mode:
        for appt in custom_appointments:
            if appt["category"] == "emergency":
                csv_emerg += 1
            elif appt["category"] == "walk_in":
                csv_walkin += 1
            else:
                csv_pre_booked += 1

    eff_pre_booked = csv_pre_booked if csv_mode else req.pre_booked_count
    eff_walkins = (csv_walkin + req.expected_walkins) if csv_mode else req.expected_walkins
    eff_emergency = (csv_emerg + req.emergency_buffer_slots) if csv_mode else req.emergency_buffer_slots

    emergency_time_total = eff_emergency * req.emergency_consult_minutes
    available_for_regular = max(0.0, effective_working_minutes - emergency_time_total)
    max_patient_capacity = int(available_for_regular // req.avg_consult_minutes) + eff_emergency
    total_demand = eff_pre_booked + eff_walkins + eff_emergency

    # Build time slots
    slot_step = req.slot_minutes
    raw_slots = []
    cur = in_mins
    while cur < out_mins:
        nxt = min(out_mins, cur + slot_step)
        break_mins = 0
        break_label = None
        for bs, be, lbl in merged_breaks:
            ov = _overlap(cur, nxt, bs, be)
            if ov > 0:
                break_mins += ov
                break_label = lbl
        active_mins = max(0, (nxt - cur) - break_mins)
        raw_slots.append({
            "start": cur,
            "end": nxt,
            "active_mins": active_mins,
            "is_break": active_mins == 0,
            "break_label": break_label if active_mins == 0 else None,
        })
        cur = nxt

    midpoint = in_mins + total_shift_minutes * 0.52

    # Compute weights for pre-booked, walk-ins, and emergency slots
    prebook_weights = []
    walkin_weights = []
    emergency_weights = []

    for s in raw_slots:
        if s["is_break"]:
            prebook_weights.append(0.0)
            walkin_weights.append(0.0)
            emergency_weights.append(0.0)
            continue

        act = float(s["active_mins"])
        mid_s = (s["start"] + s["end"]) / 2.0
        hour = int(mid_s // 60)

        # Pre-booking distribution
        if req.pre_booking_distribution == "morning_heavy":
            pb_factor = 1.45 if mid_s < midpoint else 0.75
        else:
            pb_factor = 1.0
        prebook_weights.append(act * pb_factor)

        # Walk-in distribution (use historical hourly arrival curve if available)
        if historical_hourly_weights and sum(historical_hourly_weights.values()) > 0:
            hist_w = historical_hourly_weights.get(hour, 0.25)
            walkin_weights.append(act * max(0.2, hist_w))
        else:
            # Typical OPD walk-in curve: peak 09:30-11:30 & 15:00-16:30
            if 9 <= hour <= 11:
                w_factor = 1.6
            elif 15 <= hour <= 16:
                w_factor = 1.25
            else:
                w_factor = 0.7
            walkin_weights.append(act * w_factor)

        # Emergency buffer spreads slightly more toward busy mid-shift hours
        em_factor = 1.3 if (10 <= hour <= 12 or 15 <= hour <= 17) else 0.8
        emergency_weights.append(act * em_factor)

    # Allocate demand across slots (exact CSV slot placement + optional extra buffers)
    csv_slot_items: list[list[dict]] = [[] for _ in raw_slots]
    break_conflict_count = 0

    if csv_mode:
        active_indices = [i for i, s in enumerate(raw_slots) if not s["is_break"]]
        for appt in custom_appointments:
            arr_m = appt["arrival_mins"]
            # Find matching slot
            target_idx = None
            for i, s in enumerate(raw_slots):
                if s["start"] <= arr_m < s["end"]:
                    target_idx = i
                    break
            if target_idx is None:
                target_idx = active_indices[0] if arr_m < in_mins else active_indices[-1]
            if raw_slots[target_idx]["is_break"]:
                break_conflict_count += 1
                # Shift to next active slot after break, or previous if none
                nxt_active = [i for i in active_indices if i > target_idx]
                target_idx = nxt_active[0] if nxt_active else active_indices[-1]
            csv_slot_items[target_idx].append(appt)

        prebook_alloc = [sum(1 for a in items if a["category"] == "pre_booked") for items in csv_slot_items]
        csv_walkin_alloc = [sum(1 for a in items if a["category"] == "walk_in") for items in csv_slot_items]
        csv_emerg_alloc = [sum(1 for a in items if a["category"] == "emergency") for items in csv_slot_items]
        extra_walkin_alloc = _allocate_counts(req.expected_walkins, walkin_weights)
        extra_emerg_alloc = _allocate_counts(req.emergency_buffer_slots, emergency_weights)
        walkin_alloc = [csv_walkin_alloc[i] + extra_walkin_alloc[i] for i in range(len(raw_slots))]
        emerg_alloc = [csv_emerg_alloc[i] + extra_emerg_alloc[i] for i in range(len(raw_slots))]
    else:
        prebook_alloc = _allocate_counts(req.pre_booked_count, prebook_weights)
        walkin_alloc = _allocate_counts(req.expected_walkins, walkin_weights)
        emerg_alloc = _allocate_counts(req.emergency_buffer_slots, emergency_weights)

    # Simulate slot-by-slot queue carryover and wait times
    slot_assessments: list[SlotAssessment] = []
    queue_mins = 0.0
    wait_samples = []
    peak_wait = 0.0
    peak_window = None

    for idx, s in enumerate(raw_slots):
        pb = prebook_alloc[idx]
        wk = walkin_alloc[idx]
        em = emerg_alloc[idx]
        arrivals = pb + wk + em
        act = s["active_mins"]

        if s["is_break"]:
            # Queue pauses during break; patients waiting carry over
            break_wait = round(queue_mins + (s["end"] - s["start"]) / 2.0, 1) if queue_mins > 0 else 0.0
            slot_assessments.append(SlotAssessment(
                time_window=f"{_to_12h(s['start'])} - {_to_12h(s['end'])}",
                start_time=_to_hhmm(s["start"]),
                end_time=_to_hhmm(s["end"]),
                is_break=True,
                break_label=s["break_label"] or "Break",
                active_minutes=0,
                slot_capacity=0.0,
                pre_booked=0,
                walkins=0,
                emergency_reserve=0,
                total_arrivals=0,
                carryover_queue_patients=round(queue_mins / req.avg_consult_minutes, 1),
                predicted_wait_minutes=break_wait,
                utilization_pct=0.0,
                status="break",
            ))
            continue

        workload_mins = (pb + wk) * req.avg_consult_minutes + em * req.emergency_consult_minutes
        start_wait = queue_mins
        end_queue = max(0.0, queue_mins + workload_mins - act)

        # Realistic expected wait inside the slot
        util_pct = round(min(150.0, (workload_mins / max(act, 1)) * 100.0), 1)
        congestion_cushion = 3.5 if util_pct >= 90.0 else (1.5 if util_pct >= 70.0 else 0.0)
        avg_wait = round(((start_wait + end_queue) / 2.0) + (congestion_cushion if arrivals > 0 else 0.0), 1)

        if arrivals > 0:
            wait_samples.append((avg_wait, arrivals))
        if avg_wait > peak_wait and arrivals > 0:
            peak_wait = avg_wait
            peak_window = f"{_to_12h(s['start'])} - {_to_12h(s['end'])}"

        if avg_wait <= 10.0:
            status = "optimal"
        elif avg_wait <= 25.0:
            status = "moderate"
        else:
            status = "congested"

        slot_assessments.append(SlotAssessment(
            time_window=f"{_to_12h(s['start'])} - {_to_12h(s['end'])}",
            start_time=_to_hhmm(s["start"]),
            end_time=_to_hhmm(s["end"]),
            is_break=False,
            active_minutes=act,
            slot_capacity=round(act / req.avg_consult_minutes, 1),
            pre_booked=pb,
            walkins=wk,
            emergency_reserve=em,
            total_arrivals=arrivals,
            carryover_queue_patients=round(end_queue / req.avg_consult_minutes, 1),
            predicted_wait_minutes=avg_wait,
            utilization_pct=util_pct,
            status=status,
        ))
        queue_mins = end_queue

    # Generate Token-by-Token Arrival Schedule
    token_schedule: list[TokenArrivalAdvice] = []
    token_num = 1
    doctor_free_at = float(in_mins)

    for idx, s in enumerate(raw_slots):
        if s["is_break"]:
            continue

        if csv_mode:
            slot_tokens = []
            for a in csv_slot_items[idx]:
                serv_m = a["consult_minutes"] or (
                    req.emergency_consult_minutes if a["category"] == "emergency" else req.avg_consult_minutes
                )
                slot_tokens.append((a["category"], serv_m, a["label"], float(a["arrival_mins"])))
            # Append any extra walk-in / emergency buffers configured on top of CSV
            extra_wk = max(0, walkin_alloc[idx] - sum(1 for a in csv_slot_items[idx] if a["category"] == "walk_in"))
            extra_em = max(0, emerg_alloc[idx] - sum(1 for a in csv_slot_items[idx] if a["category"] == "emergency"))
            for _ in range(extra_em):
                slot_tokens.append(("emergency", req.emergency_consult_minutes, None, None))
            for _ in range(extra_wk):
                slot_tokens.append(("walk_in", req.avg_consult_minutes, None, None))
        else:
            pb = prebook_alloc[idx]
            wk = walkin_alloc[idx]
            em = emerg_alloc[idx]
            slot_tokens = (
                [("emergency", req.emergency_consult_minutes, None, None)] * em
                + [("pre_booked", req.avg_consult_minutes, None, None)] * pb
                + [("walk_in", req.avg_consult_minutes, None, None)] * wk
            )

        n_tok = len(slot_tokens)
        if n_tok == 0:
            continue

        for t_i, (cat, serv_mins, p_label, exact_arr) in enumerate(slot_tokens):
            # Nominal slot arrival time (exact from CSV if present, otherwise spread across slot)
            nominal_arr = (
                exact_arr
                if exact_arr is not None
                else s["start"] + ((t_i + 0.5) / n_tok) * (s["end"] - s["start"])
            )
            nominal_arr = _skip_breaks(nominal_arr, merged_breaks)

            doctor_free_at = _skip_breaks(doctor_free_at, merged_breaks)
            est_consult = max(doctor_free_at, nominal_arr)
            est_consult = _skip_breaks(est_consult, merged_breaks)

            # Recommended arrival = 10 mins before estimated turn (or at in_time)
            rec_arrival = max(float(in_mins), est_consult - 10.0)
            # If recommended arrival lands inside a break, shift to end of break or 10m before
            for bs, be, _ in merged_breaks:
                if bs <= rec_arrival < be:
                    rec_arrival = float(bs - 5) if bs - 5 >= in_mins else float(be)

            predicted_wait = round(max(0.0, est_consult - nominal_arr), 1)
            recommended_wait = round(max(0.0, est_consult - rec_arrival), 1)
            is_overflow = est_consult >= out_mins

            if is_overflow:
                t_status = "overflow"
            elif predicted_wait <= 10.0:
                t_status = "optimal"
            elif predicted_wait <= 25.0:
                t_status = "moderate"
            else:
                t_status = "congested"

            token_schedule.append(TokenArrivalAdvice(
                token_number=token_num,
                patient_label=p_label,
                category=cat,
                slot_window=f"{_to_12h(s['start'])} - {_to_12h(s['end'])}",
                recommended_arrival_time=_to_12h(int(round(rec_arrival))),
                estimated_consult_time=_to_12h(int(round(est_consult))),
                predicted_wait_minutes=predicted_wait,
                recommended_wait_minutes=recommended_wait,
                status=t_status,
                overflow=is_overflow,
            ))
            token_num += 1
            doctor_free_at = est_consult + serv_mins

    # Best arrival windows (top 3 active slots with lowest predicted wait & headroom)
    active_slots = [sa for sa in slot_assessments if not sa.is_break]
    ranked = sorted(
        active_slots,
        key=lambda x: (x.predicted_wait_minutes, -(x.slot_capacity - x.total_arrivals)),
    )
    best_windows: list[BestArrivalWindow] = []
    for sa in ranked[:3]:
        headroom = max(0, int(round(sa.slot_capacity - sa.total_arrivals)))
        rec_time = _to_12h(_to_mins(sa.start_time) + 5)
        reason = (
            f"Low queue buildup (~{sa.predicted_wait_minutes}m wait)"
            if sa.predicted_wait_minutes <= 10
            else f"Lowest available wait window (~{sa.predicted_wait_minutes}m wait)"
        )
        best_windows.append(BestArrivalWindow(
            time_window=sa.time_window,
            recommended_arrival=rec_time,
            predicted_wait_minutes=sa.predicted_wait_minutes,
            available_headroom=headroom,
            reason=reason,
        ))

    # Weighted average predicted wait
    total_w_pts = sum(cnt for _, cnt in wait_samples)
    avg_wait = round(sum(w * cnt for w, cnt in wait_samples) / total_w_pts, 1) if total_w_pts > 0 else 0.0

    surplus_or_deficit = max_patient_capacity - total_demand
    needed_mins = (eff_pre_booked + eff_walkins) * req.avg_consult_minutes + emergency_time_total
    deficit_minutes = round(max(0.0, needed_mins - effective_working_minutes), 1)

    # Actionable recommendations
    recommendations: list[str] = []
    if csv_mode and break_conflict_count > 0:
        recommendations.append(
            f"Break Conflict Detected: {break_conflict_count} appointment(s) in '{uploaded_filename}' fall inside a scheduled break and were automatically shifted to post-break hours."
        )
    if surplus_or_deficit < 0:
        recommendations.append(
            f"Capacity Deficit: Demand ({total_demand} patients) exceeds effective shift capacity ({max_patient_capacity} patients) by {abs(surplus_or_deficit)} patients (~{deficit_minutes:.0f} mins). Extend shift or cap walk-ins."
        )
    else:
        recommendations.append(
            f"Balanced Capacity: Effective shift ({effective_working_minutes} mins after breaks) can accommodate {max_patient_capacity} patients with {surplus_or_deficit} buffer slot(s)."
        )

    if peak_window and peak_wait > 15:
        best_win_str = best_windows[0].time_window if best_windows else "late afternoon"
        recommendations.append(
            f"Peak Congestion Alert: Highest delay (~{peak_wait}m) expected during {peak_window}. Guide sudden walk-ins to {best_win_str} to cut waiting time."
        )

    if req.emergency_buffer_slots > 0:
        recommendations.append(
            f"Emergency Cushion Active: {req.emergency_buffer_slots} emergency slot(s) ({emergency_time_total:.0f} mins) reserved so urgent cases do not collapse the pre-booked queue."
        )

    if total_break_minutes > 0:
        recommendations.append(
            f"Break-Aware Scheduling: {total_break_minutes} mins of break time excluded from active capacity; patients are advised to arrive 10 mins before their adjusted turn."
        )

    return PlannerAssessResponse(
        doctor_id=req.doctor_id,
        doctor_name=req.doctor_name or "Consulting Physician",
        target_date=(req.target_date or date.today()).isoformat(),
        in_time=req.in_time,
        out_time=req.out_time,
        total_shift_minutes=total_shift_minutes,
        total_break_minutes=total_break_minutes,
        effective_working_minutes=effective_working_minutes,
        max_patient_capacity=max_patient_capacity,
        total_demand=total_demand,
        pre_booked_count=eff_pre_booked,
        expected_walkins=eff_walkins,
        emergency_buffer_slots=eff_emergency,
        capacity_surplus_or_deficit=surplus_or_deficit,
        deficit_minutes=deficit_minutes,
        avg_predicted_wait_minutes=avg_wait,
        peak_wait_minutes=peak_wait,
        peak_window=peak_window,
        best_arrival_windows=best_windows,
        slots=slot_assessments,
        token_schedule=token_schedule,
        recommendations=recommendations,
        used_historical_walkin_pattern=bool(historical_hourly_weights),
        source_mode="csv" if csv_mode else "manual",
        uploaded_filename=uploaded_filename,
        csv_rows_parsed=len(custom_appointments) if csv_mode else 0,
    )
