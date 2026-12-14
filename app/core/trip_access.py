from __future__ import annotations

from uuid import UUID

from app.core.database import get_user_client
from app.core.errors import APIError


def get_owned_trip(trip_id: UUID, claims: dict) -> dict:
    response = (
        get_user_client(claims["token"])
        .table("trips")
        .select("*")
        .eq("id", str(trip_id))
        .eq("user_id", claims["sub"])
        .execute()
    )
    rows = response.data or []
    if not rows:
        raise APIError("Trip not found", 404)
    return rows[0]


def get_accessible_trip(trip_id: UUID, claims: dict) -> dict:
    response = (
        get_user_client(claims["token"])
        .table("trips")
        .select("*")
        .eq("id", str(trip_id))
        .execute()
    )
    rows = response.data or []
    if not rows:
        raise APIError("Trip not found", 404)
    return rows[0]


def require_trip_permission(trip_id: UUID, claims: dict, permission: str) -> dict:
    trip = get_accessible_trip(trip_id, claims)
    if trip["user_id"] == claims["sub"]:
        return trip

    response = (
        get_user_client(claims["token"])
        .table("trip_memberships")
        .select(permission)
        .eq("trip_id", str(trip_id))
        .eq("user_id", claims["sub"])
        .execute()
    )
    rows = response.data or []
    if not rows:
        raise APIError("Trip not found", 404)
    if not rows[0].get(permission, False):
        raise APIError("You do not have permission to perform this action", 403)
    return trip
