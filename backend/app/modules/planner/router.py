import json
from datetime import date
from typing import Optional
from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import Response
from app.core.dependencies import require_clinic_access
from app.modules.planner.schemas import (
    BreakWindow,
    PlannerAssessRequest,
    PlannerAssessResponse,
    PlannerSaveRequest,
    SavedPlanOut,
)
from app.modules.planner.service import PlannerService

router = APIRouter(prefix="/api/v1/clinics/{clinic_id}/planner", tags=["Appointment & Arrival Advisor"])


@router.get("/doctor-defaults/{doctor_id}")
async def get_doctor_defaults(clinic_id: str, doctor_id: str, _=Depends(require_clinic_access)):
    return await PlannerService().get_doctor_defaults(clinic_id, doctor_id)


@router.post("/assess", response_model=PlannerAssessResponse)
async def assess_schedule(clinic_id: str, body: PlannerAssessRequest, _=Depends(require_clinic_access)):
    return await PlannerService().assess(clinic_id, body)


@router.post("/assess-csv", response_model=PlannerAssessResponse)
async def assess_schedule_from_csv(
    clinic_id: str,
    file: UploadFile = File(...),
    doctor_id: Optional[str] = Form(None),
    doctor_name: Optional[str] = Form("Consulting Physician"),
    target_date: Optional[str] = Form(None),
    in_time: str = Form("09:00"),
    out_time: str = Form("17:00"),
    breaks_json: str = Form("[]"),
    avg_consult_minutes: float = Form(10.0),
    expected_walkins: int = Form(0),
    emergency_buffer_slots: int = Form(2),
    emergency_consult_minutes: float = Form(15.0),
    _=Depends(require_clinic_access),
):
    raw_breaks = json.loads(breaks_json or "[]")
    breaks = [BreakWindow(**b) for b in raw_breaks]
    parsed_date = date.fromisoformat(target_date) if target_date else None
    req = PlannerAssessRequest(
        doctor_id=doctor_id or None,
        doctor_name=doctor_name or "Consulting Physician",
        target_date=parsed_date,
        in_time=in_time,
        out_time=out_time,
        breaks=breaks,
        avg_consult_minutes=avg_consult_minutes,
        pre_booked_count=0,
        expected_walkins=expected_walkins,
        emergency_buffer_slots=emergency_buffer_slots,
        emergency_consult_minutes=emergency_consult_minutes,
    )
    file_bytes = await file.read()
    return await PlannerService().assess_csv(clinic_id, file_bytes, file.filename or "appointments.csv", req)


@router.get("/sample-csv")
async def download_sample_appointments_csv(clinic_id: str, _=Depends(require_clinic_access)):
    rows = [
        "patient_token,appointment_time,visit_type,consult_minutes",
        "APT-001,09:00,pre_booked,10",
        "APT-002,09:10,pre_booked,10",
        "APT-003,09:20,pre_booked,10",
        "APT-004,09:30,pre_booked,10",
        "APT-005,09:40,pre_booked,10",
        "APT-006,09:45,pre_booked,10",
        "APT-007,09:50,walk_in,10",
        "APT-008,10:00,pre_booked,10",
        "APT-009,10:05,pre_booked,10",
        "APT-010,10:15,pre_booked,10",
        "APT-011,10:20,pre_booked,10",
        "APT-012,10:25,emergency,15",
        "APT-013,10:30,pre_booked,10",
        "APT-014,10:35,pre_booked,10",
        "APT-015,10:45,pre_booked,10",
        "APT-016,10:50,walk_in,10",
        "APT-017,11:00,pre_booked,10",
        "APT-018,11:10,pre_booked,10",
        "APT-019,11:20,pre_booked,10",
        "APT-020,11:30,pre_booked,10",
        "APT-021,11:45,pre_booked,10",
        "APT-022,12:00,pre_booked,10",
        "APT-023,12:15,pre_booked,10",
        "APT-024,12:30,pre_booked,10",
        "APT-025,12:45,pre_booked,10",
        "APT-026,14:00,pre_booked,10",
        "APT-027,14:15,pre_booked,10",
        "APT-028,14:30,pre_booked,10",
        "APT-029,14:45,pre_booked,10",
        "APT-030,15:00,pre_booked,10",
        "APT-031,15:20,pre_booked,10",
        "APT-032,15:40,pre_booked,10",
        "APT-033,16:00,pre_booked,10",
        "APT-034,16:15,pre_booked,10",
        "APT-035,16:30,pre_booked,10",
    ]
    return Response(
        content="\n".join(rows) + "\n",
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=tomorrow_appointments_sample.csv"},
    )


@router.post("/save", response_model=SavedPlanOut, status_code=201)
async def save_plan(clinic_id: str, body: PlannerSaveRequest, _=Depends(require_clinic_access)):
    return await PlannerService().save_plan(clinic_id, body)


@router.get("/saved")
async def list_saved_plans(clinic_id: str, _=Depends(require_clinic_access)):
    return await PlannerService().list_saved_plans(clinic_id)


@router.delete("/saved/{plan_id}")
async def delete_saved_plan(clinic_id: str, plan_id: str, _=Depends(require_clinic_access)):
    return await PlannerService().delete_saved_plan(clinic_id, plan_id)
