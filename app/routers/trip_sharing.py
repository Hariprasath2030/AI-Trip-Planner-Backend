from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Response

from app.core.database import get_user_client
from app.core.deps import verify_access_token
from app.core.errors import APIError
from app.core.trip_access import (
    get_accessible_trip,
    get_owned_trip,
    require_trip_permission,
)
from app.schemas.trip_sharing import (
    JoinTripOut,
    JoinTripRequest,
    ShareCodeCreate,
    ShareCodeOut,
    SharedTripOut,
    TripMemberOut,
    TripMembersOut,
    TripPermissions,
    TripPermissionsUpdate,
)

router = APIRouter(tags=["trip sharing"])
_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_PERMISSION_FIELDS = tuple(TripPermissions.model_fields)


def _client(claims: dict):
    return get_user_client(claims["token"])


def _new_share_code() -> str:
    value = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(8))
    return f"{value[:4]}-{value[4:]}"


def _permissions(row: dict) -> TripPermissions:
    return TripPermissions(
        **{field: row.get(field, getattr(TripPermissions(), field)) for field in _PERMISSION_FIELDS}
    )


@router.post(
    "/api/trips/{trip_id}/share-code",
    response_model=ShareCodeOut,
    status_code=201,
)
def create_share_code(
    trip_id: UUID,
    payload: ShareCodeCreate,
    claims: dict = Depends(verify_access_token),
) -> ShareCodeOut:
    get_owned_trip(trip_id, claims)
    client = _client(claims)
    client.table("trip_share_invites").update({"active": False}).eq(
        "trip_id", str(trip_id)
    ).eq("active", True).execute()

    code = _new_share_code()
    expires_at = datetime.now(timezone.utc) + timedelta(
        hours=payload.expires_in_hours
    )
    response = (
        client.table("trip_share_invites")
        .insert(
            {
                "trip_id": str(trip_id),
                "created_by": claims["sub"],
                "code_hash": hashlib.sha256(code.encode("ascii")).hexdigest(),
                "expires_at": expires_at.isoformat(),
                "max_uses": payload.max_uses,
            }
        )
        .execute()
    )
    if not response.data:
        raise APIError("Could not create trip share code", 500)
    return ShareCodeOut(
        trip_id=trip_id,
        code=code,
        expires_at=expires_at,
        max_uses=payload.max_uses,
    )


@router.delete("/api/trips/{trip_id}/share-code", status_code=204)
def revoke_share_code(
    trip_id: UUID,
    claims: dict = Depends(verify_access_token),
) -> Response:
    get_owned_trip(trip_id, claims)
    _client(claims).table("trip_share_invites").update({"active": False}).eq(
        "trip_id", str(trip_id)
    ).eq("active", True).execute()
    return Response(status_code=204)


@router.get(
    "/api/trips/{trip_id}/members",
    response_model=TripMembersOut,
)
def list_trip_members(
    trip_id: UUID,
    claims: dict = Depends(verify_access_token),
) -> TripMembersOut:
    trip = require_trip_permission(trip_id, claims, "can_view_trip")
    client = _client(claims)
    memberships = (
        client.table("trip_memberships")
        .select("*")
        .eq("trip_id", str(trip_id))
        .order("created_at", desc=False)
        .execute()
    )
    member_rows = memberships.data or []
    user_ids = [trip["user_id"], *(row["user_id"] for row in member_rows)]
    profile_rows = (
        client.table("profiles")
        .select("id, full_name, avatar_url")
        .in_("id", list(set(user_ids)))
        .execute()
    )
    profiles = {row["id"]: row for row in (profile_rows.data or [])}

    owner_profile = profiles.get(trip["user_id"], {})
    members = [
        TripMemberOut(
            user_id=trip["user_id"],
            full_name=owner_profile.get("full_name"),
            avatar_url=owner_profile.get("avatar_url"),
            role="owner",
            permissions=TripPermissions(**{field: True for field in _PERMISSION_FIELDS}),
        )
    ]
    members.extend(
        TripMemberOut(
            user_id=row["user_id"],
            full_name=profiles.get(row["user_id"], {}).get("full_name"),
            avatar_url=profiles.get(row["user_id"], {}).get("avatar_url"),
            role="member",
            permissions=_permissions(row),
            joined_at=row.get("created_at"),
        )
        for row in member_rows
    )
    return TripMembersOut(
        trip_id=trip_id,
        owner_user_id=trip["user_id"],
        members=members,
    )


@router.patch(
    "/api/trips/{trip_id}/members/{member_user_id}/permissions",
    response_model=TripMemberOut,
)
def update_member_permissions(
    trip_id: UUID,
    member_user_id: UUID,
    payload: TripPermissionsUpdate,
    claims: dict = Depends(verify_access_token),
) -> TripMemberOut:
    get_owned_trip(trip_id, claims)
    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        raise APIError("No permissions to update", 400)
    response = (
        _client(claims)
        .table("trip_memberships")
        .update(updates)
        .eq("trip_id", str(trip_id))
        .eq("user_id", str(member_user_id))
        .execute()
    )
    rows = response.data or []
    if not rows:
        raise APIError("Trip member not found", 404)

    profile_response = (
        _client(claims)
        .table("profiles")
        .select("full_name, avatar_url")
        .eq("id", str(member_user_id))
        .execute()
    )
    profile = (profile_response.data or [{}])[0]
    return TripMemberOut(
        user_id=member_user_id,
        full_name=profile.get("full_name"),
        avatar_url=profile.get("avatar_url"),
        role="member",
        permissions=_permissions(rows[0]),
        joined_at=rows[0].get("created_at"),
    )


@router.delete(
    "/api/trips/{trip_id}/members/{member_user_id}",
    status_code=204,
)
def remove_trip_member(
    trip_id: UUID,
    member_user_id: UUID,
    claims: dict = Depends(verify_access_token),
) -> Response:
    is_self = str(member_user_id) == claims["sub"]
    if is_self:
        membership_query = (
            _client(claims)
            .table("trip_memberships")
            .select("id")
            .eq("trip_id", str(trip_id))
            .eq("user_id", claims["sub"])
            .execute()
        )
        if not membership_query.data:
            trip = get_owned_trip(trip_id, claims)
            if trip["user_id"] == claims["sub"]:
                raise APIError("The trip owner cannot leave or be removed", 400)
            raise APIError("Trip member not found", 404)
    else:
        get_owned_trip(trip_id, claims)
        membership_query = (
            _client(claims)
            .table("trip_memberships")
            .select("id")
            .eq("trip_id", str(trip_id))
            .eq("user_id", str(member_user_id))
            .execute()
        )
        if not membership_query.data:
            raise APIError("Trip member not found", 404)

    _client(claims).table("trip_memberships").delete().eq(
        "trip_id", str(trip_id)
    ).eq("user_id", str(member_user_id)).execute()
    return Response(status_code=204)


@router.post("/api/trip-shares/join", response_model=JoinTripOut)
def join_trip(
    payload: JoinTripRequest,
    claims: dict = Depends(verify_access_token),
) -> JoinTripOut:
    normalized_code = payload.code.replace("-", "").upper()
    code_hash = hashlib.sha256(normalized_code.encode("ascii")).hexdigest()
    result = _client(claims).rpc(
        "join_trip_by_code", {"p_code_hash": code_hash}
    ).execute()
    trip_id = result.data
    if isinstance(trip_id, list):
        trip_id = trip_id[0] if trip_id else None
    if isinstance(trip_id, dict):
        trip_id = trip_id.get("join_trip_by_code")
    if not trip_id:
        raise APIError("Share code is invalid, expired, or no longer available", 404)
    trip = get_accessible_trip(UUID(str(trip_id)), claims)
    membership_response = (
        _client(claims)
        .table("trip_memberships")
        .select("*")
        .eq("trip_id", str(trip_id))
        .eq("user_id", claims["sub"])
        .execute()
    )
    membership = (membership_response.data or [{}])[0]
    return JoinTripOut(
        trip=SharedTripOut(
            id=trip["id"],
            title=trip["title"],
            destination=trip["destination"],
            cover_image_path=trip.get("cover_image_path"),
            start_date=trip.get("start_date"),
            end_date=trip.get("end_date"),
            owner_user_id=trip["user_id"],
            permissions=_permissions(membership),
        )
    )


@router.get("/api/trip-shares", response_model=list[SharedTripOut])
def list_shared_trips(
    claims: dict = Depends(verify_access_token),
) -> list[SharedTripOut]:
    client = _client(claims)
    membership_response = (
        client.table("trip_memberships")
        .select("*")
        .eq("user_id", claims["sub"])
        .order("created_at", desc=True)
        .execute()
    )
    memberships = membership_response.data or []
    if not memberships:
        return []
    trip_ids = [row["trip_id"] for row in memberships]
    trips_response = (
        client.table("trips")
        .select("*")
        .in_("id", trip_ids)
        .execute()
    )
    trips = {row["id"]: row for row in (trips_response.data or [])}
    return [
        SharedTripOut(
            id=trip["id"],
            title=trip["title"],
            destination=trip["destination"],
            cover_image_path=trip.get("cover_image_path"),
            start_date=trip.get("start_date"),
            end_date=trip.get("end_date"),
            owner_user_id=trip["user_id"],
            permissions=_permissions(membership),
        )
        for membership in memberships
        if (trip := trips.get(membership["trip_id"])) is not None
    ]
