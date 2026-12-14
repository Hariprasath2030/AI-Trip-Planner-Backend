from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from fastapi.responses import StreamingResponse
from pydantic import ValidationError

from app.core.ai_agent import complete_chat, stream_chat
from app.core.database import get_user_client
from app.core.deps import verify_access_token
from app.core.errors import APIError
from app.core.trip_access import get_owned_trip
from app.schemas.ai_agent import (
    AgentSessionCreate,
    AgentSessionOut,
    AgentSessionUpdate,
    ChatMessageCreate,
    ChatMessageOut,
    ChatTurnOut,
    SavePlanResponse,
    TripPlan,
    TripPlanGenerate,
    TripPlanOut,
)

logger = logging.getLogger("trip-planner.ai-agent")
router = APIRouter(prefix="/api/ai-agent", tags=["AI agent"])

CHAT_SYSTEM_PROMPT = (
    "You are a helpful trip-planning assistant. Answer clearly and concisely. "
    "Use the trip context and conversation history. Do not invent confirmed "
    "bookings, real-time prices, or availability. Reply only as a JSON object "
    'with keys "message" (string) and "suggestions" (array of up to 4 short '
    "follow-up suggestions)."
)

PLAN_SYSTEM_PROMPT = (
    "You are a trip-planning assistant. Generate a practical day-by-day trip "
    "plan matching the user's conversation and constraints. Return only a "
    "valid JSON object with keys trip and itinerary. The trip object must have "
    "title, destination, source, start_date, end_date, budget, interests, "
    "travelers, description, status, cover_image_path. Use ISO dates, status "
    '"Planning", "Upcoming", or "Completed", and itinerary categories '
    '"flight", "hotel", "car", "activity", "meal", or "extra". Each itinerary '
    "item must have day_number, title, category, start_time, description, "
    "metadata. Use null for unknown optional values, do not claim bookings "
    "were made, and ensure the plan is valid for saving."
)


def _client(token: str):
    return get_user_client(token)


def _get_session(session_id: UUID, claims: dict) -> dict:
    response = (
        _client(claims["token"])
        .table("ai_chat_sessions")
        .select("*")
        .eq("id", str(session_id))
        .eq("user_id", claims["sub"])
        .execute()
    )
    rows = response.data or []
    if not rows:
        raise APIError("Chat session not found", 404)
    return rows[0]


def _get_plan(session_id: UUID, plan_id: UUID, claims: dict) -> dict:
    _get_session(session_id, claims)
    response = (
        _client(claims["token"])
        .table("ai_trip_plans")
        .select("*")
        .eq("id", str(plan_id))
        .eq("session_id", str(session_id))
        .eq("user_id", claims["sub"])
        .execute()
    )
    rows = response.data or []
    if not rows:
        raise APIError("Trip plan not found", 404)
    return rows[0]


def _insert_message(
    session_id: UUID, role: str, content: str, claims: dict, suggestions: list[str] | None = None
) -> ChatMessageOut:
    row = {
        "session_id": str(session_id),
        "user_id": claims["sub"],
        "role": role,
        "content": content,
        "suggestions": suggestions or [],
    }
    response = _client(claims["token"]).table("ai_chat_messages").insert(row).execute()
    if not response.data:
        raise APIError("Could not save chat message", 500)
    return ChatMessageOut(**response.data[0])


def _recent_messages(session_id: UUID, claims: dict) -> list[dict]:
    response = (
        _client(claims["token"])
        .table("ai_chat_messages")
        .select("role, content")
        .eq("session_id", str(session_id))
        .order("created_at", desc=True)
        .limit(20)
        .execute()
    )
    return list(reversed(response.data or []))


def _session_context(session: dict, claims: dict) -> str:
    trip_id = session.get("trip_id")
    if not trip_id:
        return ""
    trip = get_owned_trip(UUID(trip_id), claims)
    return "Current trip details: " + json.dumps(
        {
            key: trip.get(key)
            for key in (
                "title",
                "destination",
                "source",
                "start_date",
                "end_date",
                "budget",
                "interests",
                "travelers",
                "description",
                "status",
            )
        },
        default=str,
    )


def _chat_messages(session: dict, session_id: UUID, claims: dict) -> list[dict[str, str]]:
    system = CHAT_SYSTEM_PROMPT
    context = _session_context(session, claims)
    if context:
        system = f"{system}\n{context}"
    messages = [{"role": "system", "content": system}]
    messages.extend(_recent_messages(session_id, claims))
    return messages


def _parse_chat_reply(content: str) -> tuple[str, list[str]]:
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError:
        return content, []
    if not isinstance(parsed, dict) or not isinstance(parsed.get("message"), str):
        return content, []
    suggestions = parsed.get("suggestions", [])
    if not isinstance(suggestions, list):
        suggestions = []
    return parsed["message"], [
        item.strip()[:160]
        for item in suggestions
        if isinstance(item, str) and item.strip()
    ][:4]


def _model_response(
    session_id: UUID, claims: dict, role: str, content: str, suggestions: list[str] | None = None
) -> ChatMessageOut:
    return _insert_message(session_id, role, content, claims, suggestions)


def _parse_plan(content: str) -> TripPlan:
    candidate = content.strip()
    if candidate.startswith("```"):
        candidate = candidate.removeprefix("```json").removeprefix("```")
        candidate = candidate.removesuffix("```").strip()
    try:
        payload = json.loads(candidate)
        return TripPlan.model_validate(payload)
    except (json.JSONDecodeError, ValidationError, TypeError, ValueError) as err:
        raise APIError(
            "AI generated a plan that did not match the required trip format. Please try again.",
            502,
        ) from err


@router.post("/sessions", response_model=AgentSessionOut, status_code=201)
def create_session(
    payload: AgentSessionCreate,
    claims: dict = Depends(verify_access_token),
) -> AgentSessionOut:
    if payload.trip_id:
        get_owned_trip(payload.trip_id, claims)
    row = {
        "user_id": claims["sub"],
        "trip_id": str(payload.trip_id) if payload.trip_id else None,
        "title": payload.title or "New trip plan",
    }
    response = _client(claims["token"]).table("ai_chat_sessions").insert(row).execute()
    if not response.data:
        raise APIError("Could not create chat session", 500)
    return AgentSessionOut(**response.data[0])


@router.get("/sessions", response_model=list[AgentSessionOut])
def list_sessions(claims: dict = Depends(verify_access_token)) -> list[AgentSessionOut]:
    response = (
        _client(claims["token"])
        .table("ai_chat_sessions")
        .select("*")
        .eq("user_id", claims["sub"])
        .order("updated_at", desc=True)
        .execute()
    )
    return [AgentSessionOut(**row) for row in (response.data or [])]


@router.get("/sessions/{session_id}", response_model=AgentSessionOut)
def get_session(
    session_id: UUID, claims: dict = Depends(verify_access_token)
) -> AgentSessionOut:
    return AgentSessionOut(**_get_session(session_id, claims))


@router.patch("/sessions/{session_id}", response_model=AgentSessionOut)
def update_session(
    session_id: UUID,
    payload: AgentSessionUpdate,
    claims: dict = Depends(verify_access_token),
) -> AgentSessionOut:
    _get_session(session_id, claims)
    response = (
        _client(claims["token"])
        .table("ai_chat_sessions")
        .update(payload.model_dump())
        .eq("id", str(session_id))
        .eq("user_id", claims["sub"])
        .execute()
    )
    if not response.data:
        raise APIError("Chat session not found", 404)
    return AgentSessionOut(**response.data[0])


@router.delete("/sessions/{session_id}", status_code=204)
def delete_session(
    session_id: UUID, claims: dict = Depends(verify_access_token)
) -> Response:
    _get_session(session_id, claims)
    _client(claims["token"]).table("ai_chat_sessions").delete().eq(
        "id", str(session_id)
    ).eq("user_id", claims["sub"]).execute()
    return Response(status_code=204)


@router.get(
    "/sessions/{session_id}/messages", response_model=list[ChatMessageOut]
)
def list_messages(
    session_id: UUID, claims: dict = Depends(verify_access_token)
) -> list[ChatMessageOut]:
    _get_session(session_id, claims)
    response = (
        _client(claims["token"])
        .table("ai_chat_messages")
        .select("*")
        .eq("session_id", str(session_id))
        .order("created_at", desc=False)
        .execute()
    )
    return [ChatMessageOut(**row) for row in (response.data or [])]


@router.post(
    "/sessions/{session_id}/messages", response_model=ChatTurnOut, status_code=201
)
async def send_message(
    session_id: UUID,
    payload: ChatMessageCreate,
    claims: dict = Depends(verify_access_token),
) -> ChatTurnOut:
    session = _get_session(session_id, claims)
    user_message = _insert_message(
        session_id, "user", payload.content.strip(), claims
    )
    content = await complete_chat(_chat_messages(session, session_id, claims))
    answer, suggestions = _parse_chat_reply(content)
    assistant_message = _model_response(
        session_id, claims, "assistant", answer, suggestions
    )
    return ChatTurnOut(
        user_message=user_message, assistant_message=assistant_message
    )


@router.post("/sessions/{session_id}/messages/stream")
async def stream_message(
    session_id: UUID,
    payload: ChatMessageCreate,
    claims: dict = Depends(verify_access_token),
) -> StreamingResponse:
    session = _get_session(session_id, claims)
    user_message = _insert_message(
        session_id, "user", payload.content.strip(), claims
    )
    messages = _chat_messages(session, session_id, claims)
    messages[0]["content"] = (
        "You are a helpful trip-planning assistant. Reply as plain text, not JSON. "
        "Do not invent confirmed bookings, real-time prices, or availability. "
        + _session_context(session, claims)
    )

    async def events() -> AsyncIterator[str]:
        chunks: list[str] = []
        try:
            async for chunk in stream_chat(messages):
                chunks.append(chunk)
                yield f"data: {json.dumps({'type': 'token', 'content': chunk})}\n\n"
            content = "".join(chunks).strip()
            if not content:
                raise APIError("AI provider returned an empty response", 502)
            assistant_message = _model_response(
                session_id, claims, "assistant", content
            )
            yield (
                "data: "
                + json.dumps(
                    {
                        "type": "done",
                        "user_message": user_message.model_dump(mode="json"),
                        "assistant_message": assistant_message.model_dump(mode="json"),
                    }
                )
                + "\n\n"
            )
        except APIError as err:
            logger.warning("AI streaming response failed: %s", err.message)
            yield f"event: error\ndata: {json.dumps({'error': err.message})}\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get(
    "/sessions/{session_id}/suggestions", response_model=list[str]
)
def get_suggestions(
    session_id: UUID, claims: dict = Depends(verify_access_token)
) -> list[str]:
    _get_session(session_id, claims)
    response = (
        _client(claims["token"])
        .table("ai_chat_messages")
        .select("suggestions")
        .eq("session_id", str(session_id))
        .eq("role", "assistant")
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )
    rows = response.data or []
    return rows[0].get("suggestions") or [] if rows else []


@router.post(
    "/sessions/{session_id}/plans",
    response_model=TripPlanOut,
    status_code=201,
)
async def generate_plan(
    session_id: UUID,
    payload: TripPlanGenerate,
    claims: dict = Depends(verify_access_token),
) -> TripPlanOut:
    session = _get_session(session_id, claims)
    target_trip_id = payload.trip_id or session.get("trip_id")
    if payload.trip_id and session.get("trip_id") and str(payload.trip_id) != str(
        session["trip_id"]
    ):
        raise APIError("Trip does not match this chat session", 400)
    existing_trip = (
        get_owned_trip(UUID(target_trip_id), claims) if target_trip_id else None
    )
    options = payload.model_dump(mode="json", exclude_none=True)
    options.pop("trip_id", None)
    if existing_trip:
        options["current_trip"] = existing_trip
    if payload.prompt:
        _insert_message(session_id, "user", payload.prompt.strip(), claims)
    history = _recent_messages(session_id, claims)
    if not history and not options:
        raise APIError("Provide a trip request or trip details to generate a plan", 400)

    instructions = (
        "Create a structured trip plan from the conversation and these explicit "
        "constraints: "
        + json.dumps(options, default=str)
    )
    content = await complete_chat(
        [
            {"role": "system", "content": PLAN_SYSTEM_PROMPT},
            *history,
            {"role": "user", "content": instructions},
        ]
    )
    plan = _parse_plan(content)
    response = (
        _client(claims["token"])
        .table("ai_trip_plans")
        .insert(
            {
                "session_id": str(session_id),
                "user_id": claims["sub"],
                "trip_id": str(target_trip_id) if target_trip_id else None,
                "status": "draft",
                "plan": plan.model_dump(mode="json"),
            }
        )
        .execute()
    )
    if not response.data:
        raise APIError("Could not save generated trip plan", 500)
    row = response.data[0]
    _insert_message(
        session_id,
        "assistant",
        "I created a trip plan draft. Review the summary and itinerary before saving.",
        claims,
        ["Change the budget", "Adjust the itinerary", "Save this trip plan"],
    )
    return TripPlanOut(
        **{
            **row,
            "plan": plan,
        }
    )


@router.get(
    "/sessions/{session_id}/plans", response_model=list[TripPlanOut]
)
def list_plans(
    session_id: UUID, claims: dict = Depends(verify_access_token)
) -> list[TripPlanOut]:
    _get_session(session_id, claims)
    response = (
        _client(claims["token"])
        .table("ai_trip_plans")
        .select("*")
        .eq("session_id", str(session_id))
        .eq("user_id", claims["sub"])
        .order("created_at", desc=True)
        .execute()
    )
    return [TripPlanOut(**row) for row in (response.data or [])]


@router.get(
    "/sessions/{session_id}/plans/{plan_id}", response_model=TripPlanOut
)
def get_plan(
    session_id: UUID,
    plan_id: UUID,
    claims: dict = Depends(verify_access_token),
) -> TripPlanOut:
    return TripPlanOut(**_get_plan(session_id, plan_id, claims))


@router.post(
    "/sessions/{session_id}/plans/{plan_id}/save",
    response_model=SavePlanResponse,
)
def save_plan(
    session_id: UUID,
    plan_id: UUID,
    claims: dict = Depends(verify_access_token),
) -> SavePlanResponse:
    plan = _get_plan(session_id, plan_id, claims)
    if plan["status"] == "saved" and plan.get("saved_trip_id"):
        return SavePlanResponse(trip_id=plan["saved_trip_id"], status="saved")
    response = _client(claims["token"]).rpc(
        "save_ai_trip_plan", {"p_plan_id": str(plan_id)}
    ).execute()
    if not response.data:
        raise APIError("Could not save trip plan", 500)
    return SavePlanResponse(trip_id=response.data, status="saved")
