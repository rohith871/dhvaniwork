from typing import Literal
from pydantic import BaseModel, Field


class SimTurnRequest(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=64)
    phone: str = Field(..., min_length=6, max_length=15)
    role: Literal["worker", "owner"]
    transcript: str = Field(..., min_length=1, max_length=1000)
    language_hint: Literal["en", "hi", "te", "ml"] | None = None


class HireDecisionRequest(BaseModel):
    hire: bool
    reason: str | None = None


class AttendanceRequest(BaseModel):
    application_id: str
    check_in_method: Literal["voice", "sim"] = "voice"


class PaymentConfirmRequest(BaseModel):
    application_id: str
    actor_role: Literal["worker", "owner"]
    confirmed: bool
    amount: int | None = Field(default=None, gt=0)
    upi_txn_id: str | None = None
    dispute_reason: str | None = None


class ComplaintRequest(BaseModel):
    application_id: str
    kind: Literal["not_paid", "fee_demanded", "other"]
