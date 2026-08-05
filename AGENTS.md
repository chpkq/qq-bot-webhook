# Repository Guidelines

## Project Structure

Application code lives in app/. The FastAPI entry point is app/main.py; QQ Gateway integration is isolated in app/qqbot.py; persistence and registration logic are in app/database.py and app/services.py. Tests live in tests/ and use a fake provider, so unit and API tests do not require real QQ credentials. Docker configuration is kept in Dockerfile and compose.yaml. Runtime SQLite data belongs in data/ or the mounted /data volume and must not be committed.

## Development Commands

    uv sync --locked
    uv run --locked pytest
    uv run --locked ruff check .
    uv run --locked ruff format --check .
    docker compose up --build

The project uses uv and commits uv.lock for reproducible environments. The local server listens on port 9002. Copy .env.example to .env and provide QQ_APP_ID and QQ_APP_SECRET before starting the real bot. Use /healthz for liveness and /readyz for QQ Gateway readiness.

## Coding Style

Use Python 3.9-compatible type hints, four-space indentation, descriptive English file and directory names, and small dependency-injected components. Keep public HTTP models explicit and validate inputs at the boundary. Code comments must be written in Chinese. Do not log AppSecret, access tokens, or user_openid values.

## Testing

Use pytest and pytest-asyncio. Name tests test_*.py and functions test_*. Cover registration command parsing, idempotency, binding conflicts, duplicate events, unknown QQ numbers, invalid payloads, provider failures, and health states. Real QQ delivery requires a separate manual test with valid credentials and must not be treated as covered by mocks.

## Git and Pull Requests

Create feature branches from main using feat/yyyymmDD/feature-name; bug fixes use fix/yyyymmDD/fix-name. For this service use feat/20260805/qq-webhook-service. Commit messages and review suggestions must be Chinese; commits for planned work must include the milestone, for example feat: M1 完成QQ号绑定. Pull requests should describe behavior changes, configuration changes, test results, Docker validation, and any manual QQ acceptance that remains outstanding.
