from __future__ import annotations

from fastapi import APIRouter, Depends

from app.core.database import get_user_client
from app.core.deps import verify_access_token
from app.core.errors import APIError
from app.schemas.profile import ProfileOut, ProfileUpdate

router = APIRouter(prefix="/api/profile", tags=["profile"])


def _get_profile(access_token: str, user_id: str) -> ProfileOut:
    response = (
        get_user_client(access_token)
        .table("profiles")
        .select("id, email, full_name, avatar_url, created_at, updated_at")
        .eq("id", user_id)
        .execute()
    )
    rows = response.data or []
    if not rows:
        raise APIError("Profile not found", 404)
    return ProfileOut(**rows[0])


@router.get("", response_model=ProfileOut)
def get_profile(claims: dict = Depends(verify_access_token)) -> ProfileOut:
    return _get_profile(claims["token"], claims["sub"])


@router.patch("", response_model=ProfileOut)
def update_profile(
    payload: ProfileUpdate,
    claims: dict = Depends(verify_access_token),
) -> ProfileOut:
    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        raise APIError("No fields to update", 400)

    response = (
        get_user_client(claims["token"])
        .table("profiles")
        .update(updates)
        .eq("id", claims["sub"])
        .execute()
    )
    rows = response.data or []
    if not rows:
        raise APIError("Profile not found", 404)
    return ProfileOut(**rows[0])
