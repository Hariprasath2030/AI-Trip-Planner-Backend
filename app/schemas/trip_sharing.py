from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class TripPermissions(BaseModel):
    can_view_trip: bool = True
    can_edit_trip: bool = False
    can_view_itinerary: bool = True
    can_edit_itinerary: bool = False
    can_view_bookings: bool = True
    can_edit_bookings: bool = False
    can_view_packing: bool = True
    can_edit_packing: bool = False
    can_view_photos: bool = True
    can_edit_photos: bool = False


class TripPermissionsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    can_view_trip: bool | None = None
    can_edit_trip: bool | None = None
    can_view_itinerary: bool | None = None
    can_edit_itinerary: bool | None = None
    can_view_bookings: bool | None = None
    can_edit_bookings: bool | None = None
    can_view_packing: bool | None = None
    can_edit_packing: bool | None = None
    can_view_photos: bool | None = None
    can_edit_photos: bool | None = None

    @model_validator(mode="after")
    def permissions_cannot_be_null(self) -> TripPermissionsUpdate:
        if any(
            getattr(self, field) is None for field in self.model_fields_set
        ):
            raise ValueError("Permission values cannot be null")
        return self


class TripMemberOut(BaseModel):
    user_id: UUID
    full_name: str | None = None
    avatar_url: str | None = None
    role: str
    permissions: TripPermissions
    joined_at: datetime | None = None


class TripMembersOut(BaseModel):
    trip_id: UUID
    owner_user_id: UUID
    members: list[TripMemberOut]


class ShareCodeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expires_in_hours: int = Field(default=168, ge=1, le=720)
    max_uses: int | None = Field(default=None, ge=1, le=500)


class ShareCodeOut(BaseModel):
    trip_id: UUID
    code: str
    expires_at: datetime
    max_uses: int | None = None


class JoinTripRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=8, max_length=9, pattern=r"^[A-HJ-NP-Z2-9]{4}-?[A-HJ-NP-Z2-9]{4}$")

    @field_validator("code", mode="before")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        return value.upper() if isinstance(value, str) else value


class SharedTripOut(BaseModel):
    id: UUID
    title: str
    destination: str
    cover_image_path: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    owner_user_id: UUID
    permissions: TripPermissions


class JoinTripOut(BaseModel):
    trip: SharedTripOut
