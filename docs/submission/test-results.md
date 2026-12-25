# Backend test execution

Date: 2026-12-25

## Result

**10 passed**, 0 failed, 0 errors.

Command: `python -m pytest backend/tests -q`

The suite ran against a fresh disposable Docker PostgreSQL database initialized from `backend/schema.sql`. The pre-existing `orbit_test` database was left unchanged because it had an older schema.

## Warning

The run emitted one `StarletteDeprecationWarning`: Starlette's test client currently uses `httpx`, and the installed Starlette release recommends `httpx2`. The warning did not affect the test results.

The project has backend integration tests. No automated frontend test suite is configured.