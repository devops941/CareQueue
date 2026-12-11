from datetime import date, datetime
from typing import Literal, Optional
from pydantic import BaseModel, Field


class BreakWindow(BaseModel):
    start: str = Field(..., description="HH:MM 24h format, e.g. 13:00")
    end: str = Field(..., description="HH:MM 24h format, e.g. 14:00")
    label: str = "Break"


class PlannerAssessRequest(BaseModel):
    doctor_id: Optional[str] = None
    doctor_name: Optional[str] = "Consulting Physician"
    target_date: Optional[date] = None
    in_time: str = "09:00"
    out_time: str = "17:00"
    breaks: list[BreakWindow] = Field(
        default_factory=lambda: [BreakWindow(start="13:00", end="14:00", label="Lunch Break")]
    )
    avg_consult_minutes: float = Field(10.0, gt=0, le=120)
    pre_booked_count: int = Field(30, ge=0, le=500)
    expected_walkins: int = Field(8, ge=0, le=500)
    emergency_buffer_slots: int = Field(2, ge=0, le=100)
    emergency_consult_minutes: float = Field(15.0, gt=0, le=120)
    pre_booking_distribution: Literal["uniform", "morning_heavy"] = "morning_heavy"
    slot_minutes: int = Field(30, ge=15, le=60)


class SlotAssessment(BaseModel):
    time_window: str
    start_time: str
    end_time: str
    is_break: bool = False
    break_label: Optional[str] = None
    active_minutes: int
    slot_capacity: float
    pre_booked: int
    walkins: int
    emergency_reserve: int
    total_arrivals: int
    carryover_queue_patients: float
    predicted_wait_minutes: float
    utilization_pct: float
    status: Literal["optimal", "moderate", "congested", "break"]


class TokenArrivalAdvice(BaseModel):
    token_number: int
    patient_label: Optional[str] = None
    category: Literal["pre_booked", "walk_in", "emergency"]
    slot_window: str
    recommended_arrival_time: str
    estimated_consult_time: str
    predicted_wait_minutes: float
    recommended_wait_minutes: float
    status: Literal["optimal", "moderate", "congested", "overflow"]
    overflow: bool = False


class BestArrivalWindow(BaseModel):
    time_window: str
    recommended_arrival: str
    predicted_wait_minutes: float
    available_headroom: int
    reason: str


class PlannerAssessResponse(BaseModel):
    doctor_id: Optional[str] = None
    doctor_name: str
    target_date: str
    in_time: str
    out_time: str
    total_shift_minutes: int
    total_break_minutes: int
    effective_working_minutes: int
    max_patient_capacity: int
    total_demand: int
    pre_booked_count: int
    expected_walkins: int
    emergency_buffer_slots: int
    capacity_surplus_or_deficit: int
    deficit_minutes: float
    avg_predicted_wait_minutes: float
    peak_wait_minutes: float
    peak_window: Optional[str] = None
    best_arrival_windows: list[BestArrivalWindow]
    slots: list[SlotAssessment]
    token_schedule: list[TokenArrivalAdvice]
    recommendations: list[str]
    used_historical_walkin_pattern: bool = False
    source_mode: Literal["manual", "csv"] = "manual"
    uploaded_filename: Optional[str] = None
    csv_rows_parsed: int = 0


class PlannerSaveRequest(BaseModel):
    plan_name: Optional[str] = None
    request: PlannerAssessRequest
    assessment: PlannerAssessResponse


class SavedPlanOut(BaseModel):
    id: str
    clinic_id: str
    plan_name: str
    target_date: str
    doctor_name: str
    total_demand: int
    max_patient_capacity: int
    avg_predicted_wait_minutes: float
    created_at: datetime
