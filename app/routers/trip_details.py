from __future__ import annotations

from typing import TypeVar
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel

from app.core.database import get_user_client
from app.core.deps import verify_access_token
from app.core.errors import APIError
from app.core.trip_access import require_trip_permission
from app.schemas.trip_details import (
    PackingItemCreate,
    PackingItemOut,
    PackingItemUpdate,
    TripBookingCreate,
    TripBookingOut,
    TripBookingUpdate,
    TripPhotoCreate,
    TripPhotoOut,
    TripPhotoUpdate,
)

router = APIRouter(prefix="/api/trips/{trip_id}", tags=["trip details"])
ModelT = TypeVar("ModelT", bound=BaseModel)


def _update_values(payload: BaseModel, required_fields: set[str]) -> dict:
    values = payload.model_dump(mode="json", exclude_unset=True)
    if not values:
        raise APIError("No fields to update", 400)
    null_fields = required_fields.intersection(
        field for field, value in values.items() if value is None
    )
    if null_fields:
        raise APIError(
            f"Fields cannot be null: {', '.join(sorted(null_fields))}", 422
        )
    return values


def _list_items(
    trip_id: UUID,
    claims: dict,
    table_name: str,
    output_model: type[ModelT],
    permission: str,
) -> list[ModelT]:
    require_trip_permission(trip_id, claims, permission)
    response = (
        get_user_client(claims["token"])
        .table(table_name)
        .select("*")
        .eq("trip_id", str(trip_id))
        .order("sort_order", desc=False)
        .order("created_at", desc=False)
        .execute()
    )
    return [output_model(**row) for row in (response.data or [])]


def _create_item(
    trip_id: UUID,
    claims: dict,
    table_name: str,
    payload: BaseModel,
    output_model: type[ModelT],
    permission: str,
    error_message: str,
) -> ModelT:
    require_trip_permission(trip_id, claims, permission)
    row = payload.model_dump(mode="json")
    row["trip_id"] = str(trip_id)
    response = (
        get_user_client(claims["token"]).table(table_name).insert(row).execute()
    )
    if not response.data:
        raise APIError(error_message, 500)
    return output_model(**response.data[0])


def _update_item(
    trip_id: UUID,
    item_id: UUID,
    claims: dict,
    table_name: str,
    payload: BaseModel,
    output_model: type[ModelT],
    required_fields: set[str],
    not_found_message: str,
    permission: str,
) -> ModelT:
    require_trip_permission(trip_id, claims, permission)
    values = _update_values(payload, required_fields)
    response = (
        get_user_client(claims["token"])
        .table(table_name)
        .update(values)
        .eq("id", str(item_id))
        .eq("trip_id", str(trip_id))
        .execute()
    )
    if not response.data:
        raise APIError(not_found_message, 404)
    return output_model(**response.data[0])


def _delete_item(
    trip_id: UUID,
    item_id: UUID,
    claims: dict,
    table_name: str,
    not_found_message: str,
    permission: str,
) -> Response:
    require_trip_permission(trip_id, claims, permission)
    client = get_user_client(claims["token"])
    existing = (
        client.table(table_name)
        .select("id")
        .eq("id", str(item_id))
        .eq("trip_id", str(trip_id))
        .execute()
    )
    if not existing.data:
        raise APIError(not_found_message, 404)
    (
        client.table(table_name)
        .delete()
        .eq("id", str(item_id))
        .eq("trip_id", str(trip_id))
        .execute()
    )
    return Response(status_code=204)


@router.get("/bookings", response_model=list[TripBookingOut])
def list_bookings(
    trip_id: UUID, claims: dict = Depends(verify_access_token)
) -> list[TripBookingOut]:
    return _list_items(
        trip_id, claims, "trip_bookings", TripBookingOut, "can_view_bookings"
    )


@router.post("/bookings", response_model=TripBookingOut, status_code=201)
def create_booking(
    trip_id: UUID,
    payload: TripBookingCreate,
    claims: dict = Depends(verify_access_token),
) -> TripBookingOut:
    return _create_item(
        trip_id,
        claims,
        "trip_bookings",
        payload,
        TripBookingOut,
        "can_edit_bookings",
        "Could not create the booking",
    )


@router.patch("/bookings/{item_id}", response_model=TripBookingOut)
def update_booking(
    trip_id: UUID,
    item_id: UUID,
    payload: TripBookingUpdate,
    claims: dict = Depends(verify_access_token),
) -> TripBookingOut:
    return _update_item(
        trip_id,
        item_id,
        claims,
        "trip_bookings",
        payload,
        TripBookingOut,
        {"category", "title", "details", "sort_order"},
        "Booking not found",
        "can_edit_bookings",
    )


@router.delete("/bookings/{item_id}", status_code=204)
def delete_booking(
    trip_id: UUID,
    item_id: UUID,
    claims: dict = Depends(verify_access_token),
) -> Response:
    return _delete_item(
        trip_id,
        item_id,
        claims,
        "trip_bookings",
        "Booking not found",
        "can_edit_bookings",
    )


@router.get("/packing-items", response_model=list[PackingItemOut])
def list_packing_items(
    trip_id: UUID, claims: dict = Depends(verify_access_token)
) -> list[PackingItemOut]:
    return _list_items(
        trip_id, claims, "trip_packing_items", PackingItemOut, "can_view_packing"
    )


@router.post("/packing-items", response_model=PackingItemOut, status_code=201)
def create_packing_item(
    trip_id: UUID,
    payload: PackingItemCreate,
    claims: dict = Depends(verify_access_token),
) -> PackingItemOut:
    return _create_item(
        trip_id,
        claims,
        "trip_packing_items",
        payload,
        PackingItemOut,
        "can_edit_packing",
        "Could not create the packing item",
    )


@router.patch("/packing-items/{item_id}", response_model=PackingItemOut)
def update_packing_item(
    trip_id: UUID,
    item_id: UUID,
    payload: PackingItemUpdate,
    claims: dict = Depends(verify_access_token),
) -> PackingItemOut:
    return _update_item(
        trip_id,
        item_id,
        claims,
        "trip_packing_items",
        payload,
        PackingItemOut,
        {"item", "category", "quantity", "is_packed", "sort_order"},
        "Packing item not found",
        "can_edit_packing",
    )


@router.delete("/packing-items/{item_id}", status_code=204)
def delete_packing_item(
    trip_id: UUID,
    item_id: UUID,
    claims: dict = Depends(verify_access_token),
) -> Response:
    return _delete_item(
        trip_id,
        item_id,
        claims,
        "trip_packing_items",
        "Packing item not found",
        "can_edit_packing",
    )


@router.get("/photos", response_model=list[TripPhotoOut])
def list_photos(
    trip_id: UUID, claims: dict = Depends(verify_access_token)
) -> list[TripPhotoOut]:
    return _list_items(trip_id, claims, "trip_photos", TripPhotoOut, "can_view_photos")


@router.post("/photos", response_model=TripPhotoOut, status_code=201)
def create_photo(
    trip_id: UUID,
    payload: TripPhotoCreate,
    claims: dict = Depends(verify_access_token),
) -> TripPhotoOut:
    return _create_item(
        trip_id,
        claims,
        "trip_photos",
        payload,
        TripPhotoOut,
        "can_edit_photos",
        "Could not add the photo",
    )


@router.patch("/photos/{item_id}", response_model=TripPhotoOut)
def update_photo(
    trip_id: UUID,
    item_id: UUID,
    payload: TripPhotoUpdate,
    claims: dict = Depends(verify_access_token),
) -> TripPhotoOut:
    return _update_item(
        trip_id,
        item_id,
        claims,
        "trip_photos",
        payload,
        TripPhotoOut,
        {"image_url", "sort_order"},
        "Photo not found",
        "can_edit_photos",
    )


@router.delete("/photos/{item_id}", status_code=204)
def delete_photo(
    trip_id: UUID,
    item_id: UUID,
    claims: dict = Depends(verify_access_token),
) -> Response:
    return _delete_item(
        trip_id,
        item_id,
        claims,
        "trip_photos",
        "Photo not found",
        "can_edit_photos",
    )
