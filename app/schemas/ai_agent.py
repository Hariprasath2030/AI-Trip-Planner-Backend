from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.trips import ItineraryCategory, TripStatus

ChatRole = Literal["user", "assistant"]
PlanStatus = Literal["draft", "saved"]


class AgentSessionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=160)
    trip_id: UUID | None = None


class AgentSessionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=160)


class AgentSessionOut(BaseModel):
    id: UUID
    user_id: UUID
    trip_id: UUID | None = None
    title: str
    created_at: datetime
    updated_at: datetime


class ChatMessageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=8000)


class ChatMessageOut(BaseModel):
    id: UUID
    session_id: UUID
    role: ChatRole
    content: str
    suggestions: list[str] = Field(default_factory=list)
    created_at: datetime


class ChatTurnOut(BaseModel):
    user_message: ChatMessageOut
    assistant_message: ChatMessageOut


class PlanTrip(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    destination: str = Field(min_length=1, max_length=160)
    source: str | None = Field(default=None, max_length=160)
    start_date: date
    end_date: date
    budget: float | None = Field(default=None, ge=0)
    interests: list[str] = Field(default_factory=list)
    travelers: int = Field(default=1, ge=1, le=100)
    description: str | None = Field(default=None, max_length=5000)
    status: TripStatus = "Planning"
    cover_image_path: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def dates_are_ordered(self) -> PlanTrip:
        if self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date")
        return self


class PlanItineraryItem(BaseModel):
    day_number: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=160)
    category: ItineraryCategory
    start_time: str | None = Field(default=None, max_length=8)
    description: str | None = Field(default=None, max_length=5000)
    metadata: dict[str, Any] | None = None


class TripPlan(BaseModel):
    trip: PlanTrip
    itinerary: list[PlanItineraryItem] = Field(min_length=1, max_length=100)


class TripPlanGenerate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt: str | None = Field(default=None, min_length=1, max_length=8000)
    trip_id: UUID | None = None
    destination: str | None = Field(default=None, max_length=160)
    start_date: date | None = None
    end_date: date | None = None
    budget: float | None = Field(default=None, ge=0)
    travelers: int | None = Field(default=None, ge=1, le=100)
    interests: list[str] | None = None
    trip_length_days: int | None = Field(default=None, ge=1, le=60)

    @model_validator(mode="after")
    def validate_trip_dates(self) -> TripPlanGenerate:
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date")
        if self.trip_id is not None and any(
            value is not None
            for value in (self.destination, self.start_date, self.end_date)
        ):
            raise ValueError(
                "Do not combine trip_id with destination or date overrides"
            )
        return self


class TripPlanOut(BaseModel):
    id: UUID
    session_id: UUID
    trip_id: UUID | None = None
    saved_trip_id: UUID | None = None
    status: PlanStatus
    plan: TripPlan
    created_at: datetime
    updated_at: datetime


class SavePlanResponse(BaseModel):
    trip_id: UUID
    status: Literal["saved"]
