from collections import Counter
from datetime import datetime, timezone
from bson import ObjectId
from fastapi import HTTPException
from app.core.database import get_database
from app.modules.planner.engine import parse_appointments_file, run_planner_assessment
from app.modules.planner.schemas import (
    BreakWindow,
    PlannerAssessRequest,
    PlannerAssessResponse,
    PlannerSaveRequest,
    SavedPlanOut,
)


class PlannerService:
    async def get_doctor_defaults(self, clinic_id: str, doctor_id: str) -> dict:
        db = get_database()
        try:
            doc = await db["doctors"].find_one({"_id": ObjectId(doctor_id), "clinic_id": clinic_id})
        except Exception:
            doc = None

        if not doc:
            raise HTTPException(404, "Doctor not found")

        in_time = doc.get("start_time") or "09:00"
        out_time = doc.get("end_time") or "17:00"
        avg_consult = float(doc.get("avg_consultation_minutes") or doc.get("target_consultation_minutes") or 15.0)
        breaks = []
        if doc.get("break_time"):
            # Try parsing "13:00-14:00"
            parts = str(doc["break_time"]).replace(" ", "").split("-")
            if len(parts) == 2 and ":" in parts[0] and ":" in parts[1]:
                breaks.append({"start": parts[0], "end": parts[1], "label": "Scheduled Break"})

        if not breaks:
            # Provide sensible lunch break if shift spans across 13:00-14:00
            try:
                in_h = int(in_time.split(":")[0])
                out_h = int(out_time.split(":")[0])
                if in_h < 13 and out_h >= 14:
                    breaks.append({"start": "13:00", "end": "14:00", "label": "Lunch Break"})
            except Exception:
                pass

        return {
            "doctor_id": str(doc["_id"]),
            "doctor_name": doc.get("full_name") or doc.get("name") or "Doctor",
            "specialization": doc.get("specialization") or "General Medicine",
            "in_time": in_time,
            "out_time": out_time,
            "avg_consult_minutes": avg_consult,
            "breaks": breaks,
        }

    async def _get_historical_walkin_weights(self, clinic_id: str) -> dict[int, float]:
        db = get_database()
        visits = await db["visits"].find(
            {"clinic_id": clinic_id},
            {"arrival_time": 1, "visit_type": 1},
        ).to_list(1000)

        if len(visits) < 5:
            return {}

        hour_counts: Counter = Counter()
        for v in visits:
            arr = v.get("arrival_time")
            if isinstance(arr, str):
                try:
                    arr = datetime.fromisoformat(arr.replace("Z", "+00:00"))
                except Exception:
                    arr = None
            if isinstance(arr, datetime):
                hour_counts[arr.hour] += 1

        if not hour_counts:
            return {}

        max_c = max(hour_counts.values())
        return {h: round(0.3 + 1.4 * (c / max_c), 2) for h, c in hour_counts.items()}

    async def assess(self, clinic_id: str, req: PlannerAssessRequest) -> PlannerAssessResponse:
        if req.doctor_id and (not req.doctor_name or req.doctor_name == "Consulting Physician"):
            try:
                defaults = await self.get_doctor_defaults(clinic_id, req.doctor_id)
                req.doctor_name = defaults["doctor_name"]
            except HTTPException:
                pass

        hist_weights = await self._get_historical_walkin_weights(clinic_id)
        try:
            return run_planner_assessment(req, historical_hourly_weights=hist_weights)
        except ValueError as exc:
            raise HTTPException(422, str(exc))

    async def assess_csv(
        self,
        clinic_id: str,
        file_bytes: bytes,
        filename: str,
        req: PlannerAssessRequest,
    ) -> PlannerAssessResponse:
        if req.doctor_id and (not req.doctor_name or req.doctor_name == "Consulting Physician"):
            try:
                defaults = await self.get_doctor_defaults(clinic_id, req.doctor_id)
                req.doctor_name = defaults["doctor_name"]
            except HTTPException:
                pass

        try:
            parsed = parse_appointments_file(file_bytes, filename)
            hist_weights = await self._get_historical_walkin_weights(clinic_id)
            return run_planner_assessment(
                req,
                historical_hourly_weights=hist_weights,
                custom_appointments=parsed,
                uploaded_filename=filename,
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        except Exception as exc:
            raise HTTPException(400, f"Could not parse uploaded file: {exc}")

    async def save_plan(self, clinic_id: str, payload: PlannerSaveRequest) -> SavedPlanOut:
        db = get_database()
        now = datetime.now(timezone.utc)
        plan_name = payload.plan_name or f"{payload.assessment.doctor_name} - {payload.assessment.target_date}"
        doc = {
            "clinic_id": clinic_id,
            "plan_name": plan_name,
            "target_date": payload.assessment.target_date,
            "doctor_id": payload.assessment.doctor_id,
            "doctor_name": payload.assessment.doctor_name,
            "total_demand": payload.assessment.total_demand,
            "max_patient_capacity": payload.assessment.max_patient_capacity,
            "avg_predicted_wait_minutes": payload.assessment.avg_predicted_wait_minutes,
            "request": payload.request.model_dump(mode="json"),
            "assessment": payload.assessment.model_dump(mode="json"),
            "created_at": now,
        }
        res = await db["appointment_plans"].insert_one(doc)
        return SavedPlanOut(
            id=str(res.inserted_id),
            clinic_id=clinic_id,
            plan_name=plan_name,
            target_date=payload.assessment.target_date,
            doctor_name=payload.assessment.doctor_name,
            total_demand=payload.assessment.total_demand,
            max_patient_capacity=payload.assessment.max_patient_capacity,
            avg_predicted_wait_minutes=payload.assessment.avg_predicted_wait_minutes,
            created_at=now,
        )

    async def list_saved_plans(self, clinic_id: str) -> list[dict]:
        db = get_database()
        docs = await db["appointment_plans"].find({"clinic_id": clinic_id}).sort("created_at", -1).to_list(25)
        out = []
        for d in docs:
            d["id"] = str(d.pop("_id"))
            out.append(d)
        return out

    async def delete_saved_plan(self, clinic_id: str, plan_id: str) -> dict:
        db = get_database()
        res = await db["appointment_plans"].delete_one({"_id": ObjectId(plan_id), "clinic_id": clinic_id})
        if res.deleted_count == 0:
            raise HTTPException(404, "Saved plan not found")
        return {"deleted": True}
