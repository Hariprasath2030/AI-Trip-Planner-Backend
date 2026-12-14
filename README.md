# Trip Planner API

A Python (FastAPI) backend for the AI Trip Planner mobile app. The mobile frontend — a separate Expo React Native app — talks to this API over HTTP and never touches the database directly. The only contract between the two repos is the HTTP API documented below.

## Stack
FastAPI + Uvicorn
Supabase (PostgreSQL) via the supabase Python package
Supabase Auth (email + password) with JWT verification on every protected route
## Setup
```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```
### Environment variables

Copy .env.example to .env and fill in the values. All configuration comes from environment variables — nothing is hardcoded.

Variable	Purpose
SUPABASE_URL	Your Supabase project URL
SUPABASE_ANON_KEY	Supabase anon (public) key — used for auth flows
SUPABASE_SERVICE_ROLE_KEY	Supabase service role key — server-side only, e.g. creating profile rows at sign-up
SUPABASE_JWT_SECRET	Secret used to verify user JWTs (Project Settings -> API -> JWT Settings)
ALLOWED_ORIGINS	Comma-separated list of origins allowed by CORS (Expo dev ports + your deployed frontend domain)
API_PORT	Port the API listens on (default 8000)
Supabase Database Migrations

This project uses Supabase CLI migrations to manage PostgreSQL schema changes.

All migration SQL files are stored in:

text
supabase/migrations/


Important: Always create a new migration for database changes. Never modify or delete an already-applied migration.

1. Initial Supabase CLI Setup (One Time)

Install the Supabase CLI if it is not already installed.

Documentation: https://supabase.com/docs/guides/cli

Login:

powershell
supabase login


Link the project:

powershell
supabase link --project-ref lftbrlogbqczgybuaags


Project: AI-Trip-Planner-App

Project Reference: lftbrlogbqczgybuaags

Login and project linking are normally required only once per development environment.

2. Create a New Migration

Whenever a new database table, column, index, function, trigger, or RLS policy is required, create a migration.

powershell
supabase migration new migration_name


Example:

powershell
supabase migration new add_user_preferences


This creates a timestamped SQL file inside:

text
supabase/migrations/


Example:

text
supabase/migrations/
└── 20261214120000_add_user_preferences.sql

3. Write SQL Changes

Open the newly created SQL file and add the required SQL statements.

Example:

sql
CREATE TABLE public.user_preferences (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES auth.users(id) ON DELETE CASCADE,
    preferences JSONB DEFAULT '{}',
    created_at TIMESTAMPTZ DEFAULT NOW()
);


For tables containing user data, ensure that appropriate Row Level Security (RLS) policies are included.

4. Check Migration Status Before Pushing

Always check the local and remote migration history before applying migrations.

powershell
supabase migration list --remote


Check that:

Your new migration appears in the Local column.
The migration is not already applied remotely.
There are no unexpected remote-only migrations.
Previous migrations are synchronized.

Do not push migrations if the migration history is inconsistent. Investigate and reconcile the history first.

5. Apply Migrations to the Remote Database

After reviewing the migration SQL and confirming the migration history is synchronized, run:

powershell
supabase db push --remote


Review the migration list displayed by the CLI before confirming.

This applies pending local migrations to the linked Supabase remote database.

6. Verify Successful Migration

After pushing, execute:

powershell
supabase migration list --remote


Verify that the newly applied migration appears in both Local and Remote columns.

Example:

text
Local            | Remote
-----------------|-----------------
20261214120000   | 20261214120000


Both columns should match for the migration.

7. Commit Migration Files to GitHub

After successful verification, commit the migration files along with the related backend changes.

powershell
git add supabase/migrations/

powershell
git commit -m "Add database migration: add_user_preferences"

powershell
git push origin main


Always commit migration files so that other developers and deployment environments have the same database migration history.

8. Complete Migration Workflow (Quick Reference)

Whenever you create a new migration, follow this sequence:

Step 1 — Create migration

powershell
supabase migration new migration_name


Step 2 — Add SQL changes

Edit the generated SQL file inside supabase/migrations/.

Step 3 — Check migration history

powershell
supabase migration list --remote


Step 4 — Push migration

powershell
supabase db push --remote


Step 5 — Verify migration

powershell
supabase migration list --remote


Step 6 — Commit to GitHub

powershell
git add supabase/migrations/
git commit -m "Add database migration"
git push origin main

9. Useful Supabase Commands
Purpose	Command
Login	supabase login
Link project	supabase link --project-ref lftbrlogbqczgybuaags
Create migration	supabase migration new migration_name
Check migration history	supabase migration list --remote
Apply pending migrations	supabase db push --remote
Pull remote schema	supabase db pull --remote
Check CLI version	supabase --version
Update CLI	npm update -g supabase
10. Important Migration Rules
Never modify an already-applied migration file.
Never delete previously committed migration files.
Always create a new migration for additional database changes.
Always check migration history before pushing.
Never mark migrations as applied or reverted without verifying the actual database state.
Do not use supabase migration repair as a normal migration workflow.
Test destructive database changes in a development environment before production.
Keep all migration files committed to GitHub.
Back up important data before destructive schema changes.
Review SQL statements carefully before applying them to production.

Note: If you encounter Remote migration versions not found in local migrations directory, do not immediately run migration repair. First recover the missing SQL files from Git history or backups and investigate the remote schema and migration history.

Run
bash
uvicorn app.main:app --reload


The API is then available at http://localhost:8000. Interactive, auto-generated API docs are served by FastAPI for free at /docs — open it in a browser to explore and try every endpoint.

Endpoints
Health
Method	Path	Auth	Description
GET	/api/health	none	Returns { "status": "ok" }
Auth — /api/auth
Method	Path	Auth	Body	Description
POST	/api/auth/sign-up	none	{ email, password, full_name }	Creates the account + profile row, returns { session: { access_token, refresh_token, expires_in }, profile, error }
POST	/api/auth/sign-in	none	{ email, password }	Signs in, same response shape as sign-up
POST	/api/auth/refresh	none	{ refresh_token }	Exchanges a refresh token for a new session

Errors are returned as { "error": "message" } — never raw stack traces.

User profile — /api/profile

Both endpoints require the access token returned by sign-up, sign-in, or refresh, sent using the HTTP Authorization bearer scheme. A user can only read or update their own profile.

Method	Path	Auth	Body	Description
GET	/api/profile	Access token	none	Gets the signed-in user's profile
PATCH	/api/profile	Access token	JSON fields below	Updates the supplied profile fields

PATCH accepts either or both editable fields. Omitted fields are unchanged; avatar_url: null clears the avatar, and full_name: null clears the name. email is returned by GET but is not editable through this endpoint.

Example update payload:

json
{
  "full_name": "Hariprasath",
  "avatar_url": "https://example.com/avatar.png"
}


Example GET/PATCH response:

json
{
  "id": "user-uuid",
  "email": "user@example.com",
  "full_name": "Hariprasath",
  "avatar_url": "https://example.com/avatar.png",
  "created_at": "2026-11-30T12:00:00+00:00",
  "updated_at": "2026-11-30T12:05:00+00:00"
}


An empty PATCH body returns 400; a missing profile returns 404; missing or invalid tokens return 401.

Trips — /api/trips
Method	Path	Auth	Description
GET	/api/trips	Bearer token	The signed-in user's trips, newest first
POST	/api/trips	Bearer token	Create a trip (destination required, dates YYYY-MM-DD, status defaults to Planning)
GET	/api/trips/{id}	Bearer token	One trip; 404 if not found or not owned
PATCH	/api/trips/{id}	Bearer token	Update allowed fields only
DELETE	/api/trips/{id}	Bearer token	204 on success
GET	/api/trips/{id}/itinerary	Bearer token	Itinerary items ordered by day_number
Every trips/itinerary route requires the header
Authorization: Bearer <access_token> (the token from sign-up / sign-in /
refresh). Invalid or expired tokens are rejected with 401 { "error": ... }.

The same bearer-token requirement applies to /api/profile.

Trip details

The trip banner uses existing trip fields (title, destination, dates, description, and cover_image_path) from GET /api/trips/{trip_id}. The itinerary tab uses the existing /api/trips/{trip_id}/itinerary endpoints. These new authenticated endpoints provide the remaining tabs:

Method	Path	Purpose
GET / POST	/api/trips/{trip_id}/bookings	List or add a flight, car rental, hotel, or extra reservation
PATCH / DELETE	/api/trips/{trip_id}/bookings/{item_id}	Update or remove a booking
GET / POST	/api/trips/{trip_id}/packing-items	List or add checklist items
PATCH / DELETE	/api/trips/{trip_id}/packing-items/{item_id}	Update packed state/details or remove an item
GET / POST	/api/trips/{trip_id}/photos	List or add photo references
PATCH / DELETE	/api/trips/{trip_id}/photos/{item_id}	Update a photo caption/order or remove it

All routes require Authorization: Bearer YOUR_ACCESS_TOKEN and enforce the trip owner's or member's configured permissions. POST returns 201, PATCH returns the updated record, DELETE returns 204. Empty PATCH bodies return 400; invalid payloads return 422.

Example booking payload (category-specific card values go in details):

json
{
  "category": "flight",
  "title": "ANA flight NH 848",
  "provider_name": "ANA",
  "confirmation_code": "ABC123",
  "starts_at": "2026-05-20T09:30:00+09:00",
  "ends_at": "2026-05-20T14:55:00+09:00",
  "location": "Narita Airport",
  "details": {
    "departure": "Narita",
    "arrival": "Kansai",
    "flight_number": "NH 848"
  },
  "notes": "Check in online",
  "sort_order": 0
}


Example packing item:

json
{
  "item": "T-shirt",
  "category": "Clothing",
  "quantity": 3,
  "is_packed": false,
  "sort_order": 0
}


Example photo reference:

json
{
  "image_url": "https://example.com/trip-photo.jpg",
  "caption": "Kyoto temple",
  "taken_at": "2026-05-21T10:00:00+09:00",
  "sort_order": 0
}


The photo endpoint stores a URL/reference; it does not upload image bytes. Upload images to your chosen storage first, then submit the resulting URL. Database changes are in supabase/migrations/20261130173600_add_trip_detail_tables.sql.

AI trip-planning agent — /api/ai-agent

All endpoints require the signed-in user's bearer token. Set AI_API_BASE_URL, AI_API_KEY, and AI_MODEL to an OpenAI-compatible Chat Completions provider. For example, OpenAI uses https://api.openai.com/v1 as the base URL. Without these settings, AI generation endpoints return 503; session/history endpoints remain usable. Chat text and trip context are sent to the configured AI provider; do not include sensitive information in a travel-planning prompt.

Method	Path	Purpose
POST	/api/ai-agent/sessions	Start a chat; optional trip_id attaches an existing trip
GET	/api/ai-agent/sessions	List the signed-in user's chats
GET / PATCH / DELETE	/api/ai-agent/sessions/{session_id}	Get, rename, or delete a chat
GET	/api/ai-agent/sessions/{session_id}/messages	Load saved conversation history
POST	/api/ai-agent/sessions/{session_id}/messages	Send a message; returns user + assistant messages and suggestion chips
POST	/api/ai-agent/sessions/{session_id}/messages/stream	Stream the assistant response as Server-Sent Events
GET	/api/ai-agent/sessions/{session_id}/suggestions	Get suggestions from the latest assistant response
POST	/api/ai-agent/sessions/{session_id}/plans	Generate and save a reviewable draft plan (does not update the trip yet)
GET	/api/ai-agent/sessions/{session_id}/plans	List draft/saved plans
GET	/api/ai-agent/sessions/{session_id}/plans/{plan_id}	Get one plan
POST	/api/ai-agent/sessions/{session_id}/plans/{plan_id}/save	Create or update a trip and replace its itinerary atomically

Five-step screen flow:

Create a session, optionally with an existing trip_id.
Send a question or trip request; use the streaming route for live chat, then show the returned suggestions as selectable chips.
Send chosen suggestions as the next message, or request a plan draft.
Render the draft trip summary and itinerary as editable UI cards.
Save the draft to create a new trip, or update the session's attached trip.

Create a new chat:

json
{
  "title": "Japan adventure"
}


To attach an existing trip, include its id:

json
{
  "title": "Improve my Japan trip",
  "trip_id": "00000000-0000-0000-0000-000000000001"
}


Send a user message:

json
{
  "content": "Plan a 5 day trip to Tokyo for first time visitors."
}


The normal message response contains user_message and assistant_message; the assistant message has content and a suggestions array. Streaming returns SSE data events: {"type":"token","content":"..."} while generating and a final {"type":"done","user_message":...,"assistant_message":...} event.

Generate a structured trip draft:

json
{
  "prompt": "Five days in Tokyo, first visit, food and culture",
  "destination": "Tokyo",
  "start_date": "2026-05-20",
  "end_date": "2026-05-24",
  "budget": 1800,
  "travelers": 2,
  "interests": ["food", "culture"]
}


For an existing-trip update, create the session with trip_id and omit destination/date overrides; optional prompt, budget, traveler, or interest constraints can still guide the regenerated draft. POST .../plans stores a draft only. Call POST .../plans/{plan_id}/save after the user confirms. Existing-trip saves replace its itinerary with the accepted draft itinerary. AI-generated travel suggestions are not live availability or confirmed reservations.

Apply supabase/migrations/20261130173700_add_ai_agent_tables.sql before using this module. It adds user-scoped chat history and plans; its save_ai_trip_plan database function atomically creates/updates the trip and replaces the itinerary.

Family trip sharing

The family sharing flow reuses POST /api/trips to create the trip. The owner then creates a short-lived share code; family members sign in, join with that code, and the trip appears in their GET /api/trips and GET /api/trip-shares lists. Owners can view members, update their permissions, remove members, or revoke the active code. A member can leave a trip.

All endpoints require Authorization: Bearer YOUR_ACCESS_TOKEN.

Method	Path	Purpose
POST	/api/trips	Create the trip (existing endpoint; creator is owner)
POST	/api/trips/{trip_id}/share-code	Owner creates/replaces a join code
DELETE	/api/trips/{trip_id}/share-code	Owner revokes active join codes
POST	/api/trip-shares/join	Join a trip with the code
GET	/api/trip-shares	List trips shared with the current user
GET	/api/trips	List owned and shared trips
GET	/api/trips/{trip_id}/members	List owner, family members, and permissions
PATCH	/api/trips/{trip_id}/members/{member_user_id}/permissions	Owner updates a member's permissions
DELETE	/api/trips/{trip_id}/members/{member_user_id}	Owner removes a member; a member may remove themselves to leave

Create a share code (default expiry is 7 days; max uses is unlimited):

json
{
  "expires_in_hours": 168,
  "max_uses": 10
}


The returned code is shown only when generated. Copy/share it then; generate a replacement if it is lost. Generating a replacement invalidates the previous code.

Join a trip:

json
{
  "code": "JPN8-7X5K"
}


Member permissions default to viewing trip details, itinerary, bookings, packing, and photos. Editing each section is disabled by default. The owner can selectively enable can_edit_trip, can_edit_itinerary, can_edit_bookings, can_edit_packing, and can_edit_photos. View flags are can_view_trip, can_view_itinerary, can_view_bookings, can_view_packing, and can_view_photos.

Example permission update:

json
{
  "can_view_trip": true,
  "can_edit_trip": true,
  "can_view_itinerary": true,
  "can_edit_itinerary": true,
  "can_view_bookings": true,
  "can_edit_bookings": false,
  "can_view_packing": true,
  "can_edit_packing": true,
  "can_view_photos": true,
  "can_edit_photos": false
}


The family-sharing migration adds membership tables, permission-aware RLS for trips and their itinerary/bookings/packing/photos, hashed invite codes, and join/profile-sharing database functions. Apply supabase/migrations/20261130173800_add_family_trip_sharing.sql after the trip-detail migration. A user can only join after authenticating; trip owners cannot join their own trip as a member. Owner access is retained regardless of member permission settings.

Data model
profiles — one row per user (id matches the auth user): email, full name, avatar.
trips — user's trips: title, destination, source, start/end dates, budget, interests (text array), travelers, description, status (Planning / Upcoming / Completed), cover image path.
trip_itinerary_items — day-by-day plan attached to a trip: day number, title, category (flight / hotel / car / activity / meal / extra), start time, description, and a free-form metadata JSON field.
trip_bookings — trip reservations by category, provider, dates, locations, and flexible category-specific details.
trip_packing_items — categorized checklist items with quantity and packed state.
trip_photos — photo URL references, captions, timestamps, and display order.
ai_chat_sessions, ai_chat_messages, and ai_trip_plans — user-owned AI conversations, assistant suggestions, and reviewable plan drafts.
trip_memberships and trip_share_invites — family collaborator access, granular permissions, and hashed invite codes.

Row Level Security is enabled on every table: users can only read and write their own records or records explicitly shared with them. Trip detail and family-share records are scoped to the owning trip; member permissions are checked in both the API and database policies.

CORS

CORSMiddleware allows the origins listed in ALLOWED_ORIGINS. For Expo development the defaults include the common localhost ports (19000–19002, 8081, 3000); add your deployed frontend domain before going live.

Project structure
text
trip-planner-backend/
├── app/
│   ├── main.py            # FastAPI app, CORS, error handlers
│   ├── core/
│   │   ├── config.py      # Environment-variable settings
│   │   ├── database.py    # Supabase clients (anon + service role)
│   │   ├── deps.py        # JWT verification dependency
│   │   └── errors.py      # Consistent { "error": ... } responses
│   ├── routers/
│   │   ├── auth.py        # /api/auth/*
│   │   ├── profile.py     # /api/profile/*
│   │   ├── ai_agent.py    # /api/ai-agent/*
│   │   ├── trip_sharing.py # trip member and invite-code APIs
│   │   ├── trip_details.py # bookings, packing items, photos
│   │   ├── trips.py       # /api/trips/*
│   │   └── health.py      # /api/health
│   └── schemas/
│       ├── auth.py        # Auth request/response models
│       ├── profile.py     # User profile request/response models
│       ├── ai_agent.py    # Chat, suggestion, and trip-plan models
│       ├── trip_sharing.py # Member and permissions models
│       ├── trip_details.py # Trip-detail API models
│       └── trips.py       # Trip / itinerary request + response models
├── supabase/
│   └── migrations/        # Database migration SQL files
├── requirements.txt
├── .env.example
├── .gitignore
└── README.md