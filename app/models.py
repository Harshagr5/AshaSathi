from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from app.db import today

Language = Literal["hi-IN", "en-IN", "gu-IN"]
CareGroup = Literal["pregnancy", "postnatal", "child", "adolescent", "family_planning", "tb_support", "ncd_followup", "community_health", "other"]
WorkType = Literal["anc", "postnatal", "child", "immunization", "nutrition", "family_planning", "tb_support", "ncd_followup", "adolescent", "community_health", "referral", "other"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Flag(StrictModel):
    signal: Literal["worsening", "urgent_help", "serious_symptom"] | None = Field(
        default=None, exclude_if=lambda value: value is None)
    reason: str = Field(min_length=1, max_length=300)
    evidence_quote: str = Field(min_length=2, max_length=400)


class Visit(StrictModel):
    visit_type: WorkType = "other"
    visit_date: date = Field(default_factory=today)
    observations: str = Field(default="", max_length=2000)
    bp_systolic: int | None = Field(default=None, ge=1, le=400)
    bp_diastolic: int | None = Field(default=None, ge=1, le=300)
    weight_kg: float | None = Field(default=None, gt=0, le=500)
    gestational_weeks: int | None = Field(default=None, ge=1, le=45)
    hemoglobin_g_dl: float | None = Field(default=None, gt=0, le=30)
    not_measured: list[Literal["blood_pressure", "weight_kg", "gestational_weeks", "hemoglobin_g_dl"]] = Field(default_factory=list)
    next_visit_date: date | None = None
    next_visit_reason: str | None = Field(default=None, max_length=300)
    flags: list[Flag] = Field(default_factory=list, max_length=8)


class NewPatient(StrictModel):
    name: str = Field(min_length=2, max_length=120, description="Only the person's actual name, excluding introductions, patient labels, household, symptoms and grammatical particles. Preserve the spoken script.")
    household: str = Field(min_length=1, max_length=20)
    category: CareGroup = "other"


class HistoryQuery(StrictModel):
    mode: Literal["latest", "list", "compare"] = "latest"
    start_date: date | None = None
    end_date: date | None = None
    before_date: date | None = None
    field: Literal["all", "blood_pressure", "weight_kg", "gestational_weeks", "hemoglobin_g_dl"] = "all"
    limit: int = Field(default=5, ge=1, le=10)
    offset: int = Field(default=0, ge=0, le=10000)
    recorded_only: bool = False
    continue_previous: bool = False
    next_page: bool = False


class Plan(StrictModel):
    intent: Literal["report", "schedule", "history", "complete_task", "reschedule", "cancel", "clarify"]
    patient_id: str | None = None
    new_patient: NewPatient | None = None
    task_id: str | None = None
    target_date: date | None = None
    overdue: bool = False
    work_type: WorkType | None = None
    visit: Visit | None = None
    history: HistoryQuery | None = None
    clarification: str | None = Field(default=None, max_length=500)


class Login(StrictModel):
    worker_id: str
    pin: str = Field(min_length=4, max_length=50)
    language: Language = "hi-IN"


class ANMLogin(StrictModel):
    pin: str = Field(min_length=4, max_length=50)


class TextTurn(StrictModel):
    text: str = Field(min_length=1, max_length=5000)


class Confirm(StrictModel):
    revision: int = Field(ge=1)


class Review(StrictModel):
    status: Literal["reviewed", "follow_up"]
    note: str = Field(min_length=1, max_length=1000)


class Speech(StrictModel):
    text: str = Field(min_length=1, max_length=3000)
