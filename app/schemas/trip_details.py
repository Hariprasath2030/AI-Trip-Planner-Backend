from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field

BookingCategory = Literal["flight", "car_rental", "hotel", "extra"]


class TripBookingCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: BookingCategory
    title: str = Field(min_length=1, max_length=160)
    provider_name: str | None = Field(default=None, max_length=160)
    confirmation_code: str | None = Field(default=None, max_length=120)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    location: str | None = Field(default=None, max_length=500)
    details: dict[str, Any] = Field(default_factory=dict)
    notes: str | None = Field(default=None, max_length=5000)
    sort_order: int = Field(default=0, ge=0)


class TripBookingUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: BookingCategory | None = None
    title: str | None = Field(default=None, min_length=1, max_length=160)
    provider_name: str | None = Field(default=None, max_length=160)
    confirmation_code: str | None = Field(default=None, max_length=120)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    location: str | None = Field(default=None, max_length=500)
    details: dict[str, Any] | None = None
    notes: str | None = Field(default=None, max_length=5000)
    sort_order: int | None = Field(default=None, ge=0)


class TripBookingOut(BaseModel):
    id: str
    trip_id: str
    category: BookingCategory
    title: str
    provider_name: str | None = None
    confirmation_code: str | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    location: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    notes: str | None = None
    sort_order: int = 0
    created_at: datetime | None = None
    updated_at: datetime | None = None


class PackingItemCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item: str = Field(min_length=1, max_length=160)
    category: str = Field(default="Other", min_length=1, max_length=80)
    quantity: int = Field(default=1, ge=1, le=999)
    is_packed: bool = False
    sort_order: int = Field(default=0, ge=0)
    notes: str | None = Field(default=None, max_length=1000)


class PackingItemUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item: str | None = Field(default=None, min_length=1, max_length=160)
    category: str | None = Field(default=None, min_length=1, max_length=80)
    quantity: int | None = Field(default=None, ge=1, le=999)
    is_packed: bool | None = None
    sort_order: int | None = Field(default=None, ge=0)
    notes: str | None = Field(default=None, max_length=1000)


class PackingItemOut(BaseModel):
    id: str
    trip_id: str
    item: str
    category: str
    quantity: int
    is_packed: bool
    sort_order: int
    notes: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class TripPhotoCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    image_url: AnyHttpUrl
    caption: str | None = Field(default=None, max_length=1000)
    taken_at: datetime | None = None
    sort_order: int = Field(default=0, ge=0)


class TripPhotoUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    image_url: AnyHttpUrl | None = None
    caption: str | None = Field(default=None, max_length=1000)
    taken_at: datetime | None = None
    sort_order: int | None = Field(default=None, ge=0)


class TripPhotoOut(BaseModel):
    id: str
    trip_id: str
    image_url: AnyHttpUrl
    caption: str | None = None
    taken_at: datetime | None = None
    sort_order: int
    created_at: datetime | None = None
    updated_at: datetime | None = None
