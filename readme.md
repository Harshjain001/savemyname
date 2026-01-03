Files That Will Require Changes or Be Created
To implement the robust router-based structure with session-based authentication (using Starlette's built-in SessionMiddleware for secure HTTP-only cookies), automatic token refresh, and the exact endpoints we discussed, the following files need to be modified or created:
Modified Existing Files (minimal changes to adapt to web users – e.g., using Google email as the unique key instead of telegram_id):

json_manager.py – Change user key from telegram_id to email (Google email is unique and reliable for web auth).
gsheet_manager.py – Minor updates to accept email instead of telegram_id for user lookup.
oauth_manager.py – No major changes needed (reused as-is).

Renamed/Heavily Modified Existing File:
4. main_fastapi.py → renamed to app/main.py (now the entry point that includes routers and middleware).
New Files to Create:
5. app/dependencies/auth.py – Shared dependency for getting current authenticated user + auto token refresh.
6. app/routers/auth_router.py – Handles public auth routes (/auth/google/login, /auth/google/callback, /auth/logout).
7. app/routers/contact_router.py – Handles protected API routes (/api/auth/me, /api/extract-contact, /api/append-contact, /api/contacts).
8. app/schemas/contact.py – Pydantic models for request/response validation.
Optional/New Directory Setup:

Create folder app/ and subfolders dependencies/, routers/, schemas/.
Move your existing manager files (oauth_manager.py, json_manager.py, gsheet_manager.py, llm_manager.py, config.py) into app/ or app/managers/ for cleanliness (imports will adjust accordingly).

No other files (like bot.py, set_webhook.py, etc.) need changes – they can stay or be removed since we're focusing on the web/PWA backend.
The code will be highly robust:

Session cookies (HTTP-only, secure, signed).
Automatic access token refresh on every protected call.
Proper error handling (HTTP 401/500).
Input validation via Pydantic.
Structured logging.

Next Step: Reply with the name of the file you want first (e.g., "give me app/main.py"), and I'll provide the full, ready-to-copy code for it one by one. We can go in any order you prefer!