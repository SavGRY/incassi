# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Mobile-first app for delivery drivers to record "incassi". An incasso is a sum of money a client pays the driver during a delivery round, either in cash (a fiscal receipt is issued) or by cheque. At the end of the round the driver has to account for all of them. They enter every incasso plus photos/scans of the receipts and cheques, and the backend produces two documents.

- **Busta** (envelope format), the written summary of who paid what:
  - the creation date;
  - the driver's (haulier's) company name;
  - the company name and address of the company the money goes to;
  - a bulleted list with one line per client: client company name, payment type (cash or cheque) and amount in €.

  Payments are grouped by client, since a client can pay several incassi in the same round. When a client has several fiscal documents of the same amount, the line shows how many there are and the amount, in the form "N × amount".
- **Riepilogo** (printable A4), the proof the money was received:
  - a header with the driver's company name and the creation date;
  - a signature box for whoever receives it;
  - the images of the fiscal receipts (cash) and cheques, all of which must be visible.

  An A4 page fits at most 4 cheques or 3 fiscal receipts. Images should be isolated from their surroundings as much as possible, the way a flatbed scan would be, which is why the app supports a network scanner as well as the camera.

Documents are subject to a permission check: a driver sees only their own documents, while an administrator (`User.is_superuser`) sees everyone's.

### What the user can do

- Log in and log out.
- See the latest documents at a glance, and browse them all in a detailed list with filters (busta and A4).
- Create a client: company name, address and client code.
- Create incassi. For the busta, pick the client (autocomplete on "client code – company name"), then enter the amount and the payment type. For the A4, add a photo or scan of each receipt or cheque.
- Download and print both documents.

UI text is Italian. Routes, files and identifiers are English (e.g. `/incassi/new`).

## Development rules (from the project owner)

- Run every command inside the Docker containers (`docker compose exec <svc> …` or `docker compose run --rm <svc> …`), never on the host.
- The frontend runs on `localhost:4200` and the API on `localhost:8000`.
- Prefer simple data structures and simple code. Remove dead code. Don't chase unlikely edge cases.
- Write and run tests with pytest (backend) and Vitest (frontend) where possible.
- Make one commit per feature or bugfix. **Never add Claude as Co-Author** in commits.
- Backend: each feature gets its own "app" folder under `backend/`. Follow PEP8. Handle every error and report it in the response. Use `async` only where it's needed.
- Frontend: prefer a few larger, well-organized Angular components over many small fragments. Every component has its own three files, `name.ts`, `name.html` and `name.scss`, with the `.scss` included even when empty. No inline `template` or `styles`. Put shared actions such as HTTP calls in services, reuse existing structures, and write plain ES6+ code.

## Setup

```sh
ln -s common.yaml docker-compose.yaml
ln -s devel.yaml docker-compose.override.yaml
# copy .docker/*.example → .docker/*.env and fill them in (pg_conf, auth_opt, optional scanner)
cp backend/alembic.ini.example backend/alembic.ini
docker compose up -d
```

`common.yaml` is the base config. `devel.yaml` adds the port mappings and bind-mounts `./backend` and `./frontend/incassi` for live reload. `.docker/scanner.env` is optional: without it, the scan endpoint answers 503.

## Commands

Backend (service `fastapi`):

```sh
docker compose exec fastapi pytest                                   # all tests
docker compose exec fastapi pytest incasso/tests/test_api.py::test_create_incasso_requires_authentication  # one test
docker compose exec fastapi alembic upgrade head
docker compose exec fastapi alembic revision --autogenerate -m "msg"
```

Frontend (service `web`, in `frontend/incassi`):

```sh
docker compose exec web npm run ng test -- --no-watch                # Vitest via Angular builder
docker compose exec web npm run ng test -- --no-watch --include src/app/shared/utils.spec.ts
docker compose exec web npm run ng build
```

Lint and format run through pre-commit (`pre-commit run --all-files`): ruff for Python (`ruff check --fix` + `ruff format`, rules in `backend/ruff.toml`), and Biome for TS/JSON (`npx @biomejs/biome check --write` in `frontend/incassi`). CI (`.github/workflows/`) runs the same Docker commands: `alembic upgrade head` plus `pytest .`, and `ng build` plus `ng test --no-watch`. Renovate manages dependency bumps.

## How to build in this project

The rules below describe how code **must** be written here. Much of the existing code predates them. When you touch a file, bring the part you change in line with these rules. Never copy an old pattern only because it is already there, and never rewrite unrelated code in the same commit.

## Backend (`backend/`, FastAPI + SQLAlchemy 2.0 + PostgreSQL)

### Layout

```
core/
  main.py        # app, CORS, include_router: nothing else
  config.py      # Settings(BaseSettings): every env var, read once, checked at startup
  deps.py        # get_db, get_current_user, CurrentUser / DbSession aliases
  db/            # database.py (engine, SessionLocal, Base), models.py (ALL models)
<feature>/       # auth, client, incasso, scanner, …: one folder per feature
  api.py         # APIRouter: thin endpoints, HTTP in and out
  schema.py      # Pydantic request and response models
  services.py    # business logic and queries, when api.py would grow past thin
  tests/
```

`scanner/escl.py` is an eSCL/AirScan client for the Epson ET-4850, using `httpx` with a pinned cert from `backend/certs/`. Feature designs live in `docs/superpowers/specs/`: read the relevant one before changing a feature.

All models stay in `core/db/models.py`, because the project is small and Alembic needs them all in one place. Other modules in a feature, such as `pdf.py`, `images.py` and `escl.py`, are fine when they hold one clear concern.

### Endpoints

```python
@router.post(
    "/create", status_code=status.HTTP_201_CREATED, response_model=ClientCreated
)
def create_client(
    payload: Annotated[ClientFromForm, Form()], db: DbSession, user: CurrentUser
): ...
```

- **Use a plain `def`, not `async def`,** whenever the body uses the DB, WeasyPrint, pypdfium2 or any other blocking call. FastAPI runs a `def` endpoint in a threadpool, whereas a blocking call inside `async def` freezes the whole server. Use `async def` only when everything awaited is truly async, as with `httpx.AsyncClient` in `scanner/` or `UploadFile.read()`.
- **Inject everything with `Depends`:** the session (`DbSession`), the current user (`CurrentUser`) and settings. Never call `next(get_db())` and never open `SessionLocal()` inside application code, because the session would never be closed.
- **Declare responses.** Set `response_model` (or a return type annotation) and an explicit `status_code`, so OpenAPI stays truthful.
- **Keep endpoints thin.** Validate with Pydantic, call a service, return. When an endpoint passes about 30 lines or contains a loop over business data, move the logic to `services.py`.
- **Name routes RESTfully** in new routers: `GET /clients`, `GET /clients/{code}`, `POST /clients`, `PUT /clients/{code}`, `DELETE /clients/{code}`. Don't add verbs like `/create` or `/list` to new routes.

### Database

- **Write SQLAlchemy 2.0 style only:** `db.scalars(select(Model).where(...))`, `db.get(Model, pk)` and `Mapped[...]`/`mapped_column`. Don't write new `db.query(...)` code.
- **Make one transaction per request.** Do all the work, then call `db.commit()` once at the end. Use `db.flush()` when an id is needed mid-way. If anything fails, roll back, so no half-written incasso stays behind. Write files such as PDFs before the commit, and delete them if the commit fails.
- **Only Alembic changes the schema.** Create a migration with `alembic revision --autogenerate -m "…"`, then read it before committing. Never use `Base.metadata.create_all()`, and never generate revisions automatically at container start.
- **Protect ownership in the query itself:** for example `where(Incasso.id == id, Incasso.user_id == user.id)`. A row that belongs to someone else answers 404, not 403. The only exception is an administrator (`user.is_superuser`), who skips the ownership filter and sees every user's rows. Put the filter in one helper used by every query, never as a separate `if` in each endpoint.

### Configuration

- Read every env var once, through `core/config.py` (`pydantic-settings`). A missing required var such as `SECRET_KEY` or the DB URL must stop the app at startup, never fail on the first request. Don't call `os.getenv` anywhere else.
- Put constants that are not configuration (`API_PREFIX`, size limits) as module constants next to the code that uses them.
- Always run a code review (if installed with the skill `code-review`) before presenting the result, let me know when you are about to do it
- Add logs wherever it's more convenient

### Auth

- Authentication is a dependency, `get_current_user` in `core/deps.py`, never a middleware. Protect a whole router with `APIRouter(dependencies=[Depends(get_current_user)])`, or a single endpoint with `user: CurrentUser`. Public endpoints (login, register) simply don't use it.
- **Use one token mechanism:** an opaque random token (`secrets.token_urlsafe(32)`) stored on the user, with an expiry column. Logout clears the token. Don't keep a JWT that nobody decodes.
- The client sends the token as `Authorization: Token <token>`, never in the query string.
- **Hash passwords with `bcrypt`.** Store the hash as a `str` (`hashpw(...).decode()`) and drop the unused `passlib`.
- **Use one answer for every bad login:** an unknown email and a wrong password both give `401 "Invalid credentials"`, so the API never reveals which emails exist.

### Errors

- **Raise `HTTPException` with the right status:** 400/422 for bad input, 401 for missing or invalid auth, 404 for not found or not yours, 409 for a conflict (duplicate code, already registered), 503 for an external dependency that is down (the scanner).
- Let Pydantic validate input and let FastAPI answer 422. Don't re-validate by hand what a schema can express (email → `EmailStr`, ranges → `Field(ge=…)`).
- **Never send internals to the client:** no `detail=str(e)`, stack traces, SQL or paths. Log them with `logger.exception(...)` and answer with a short message.
- `detail` strings are English; the frontend maps status codes to Italian messages.

### Security

- Keep checking uploads by content, never by the client-declared type: JPEG and PNG only (`incasso/images.py`), with a count and size limit. SVG is never accepted, because WeasyPrint would fetch its external resources.
- Templates only get data from the DB or from checked uploads. Never build a filesystem path from user input: build it from DB ids.
- Business data (company name, address, tax codes) belongs in the DB or in settings, not hardcoded in templates.

### Documentation
- Write the documentation in rst format
- Always write the docstring for the methods you are modifying / creating

Example
```python
def add(x: int, y: int):
    """
    Function that make the sum of two numbers
    :param x: The first number
    :param y: The second number
    :raise ValueError if the params are not integers
    """
    return x + y
```

### Tests

- Each feature has `tests/` with pytest and `fastapi.testclient.TestClient`. Cover at least the happy path, auth required (401), not-yours (404) and invalid input (422/400).
- Tests must not leave data behind. Use dedicated rows (their own email and client code) and delete them in fixture teardown, even after a failure. File output goes to `tmp_path` (monkeypatch `PDF_BASE_PATH`).
- Override dependencies with `app.dependency_overrides` instead of monkeypatching internals.

## Frontend (`frontend/incassi/`, Angular 22 standalone + Optimus UI + Tailwind 4)

The general Angular rules are in `frontend/incassi/.gemini/GEMINI.md`, which `frontend/incassi/.claude/CLAUDE.md` links to. This section covers how they apply in this project.

### Layout

```
src/app/
  app.routes.ts   # lazy loadComponent per page, authGuard on everything but /login
  pages/          # one folder per route; the page owns its state and sub-components
  shared/         # components used by 2+ pages; utils.ts for shared helpers and constants
  services/       # one @Injectable({providedIn: 'root'}) per backend feature, HTTP only
  models/         # TS types mirroring backend schemas
```

### Components

- **Have few, larger, well-organized components,** each with three files: `name.ts`, `name.html` and `name.scss`, with the `.scss` included even when empty. Don't use inline `template` or `styles`. Split out a sub-component only when it is reused, or when it makes the parent clearly easier to read (as in `pages/new-incasso/incasso-form`). Don't split one only because it is "a different responsibility".
- Every component uses `changeDetection: ChangeDetectionStrategy.OnPush`, `inject()`, `input()`/`output()`, signals and `computed()`. Don't use `@Input`/`@Output`, constructor injection or `ngClass`/`ngStyle`.
- **Order members** in a component class: injected services → inputs/outputs → signals/state → computed → public handlers → private helpers.
- Use Optimus UI components first, then Tailwind utility classes in the template. Use `.scss` only for what Tailwind can't express.

### Services and data

- Services make the HTTP calls and expose data (signals/`httpResource` for reads, `async` methods with `firstValueFrom` for writes). Page state lives in the page, not in a service.
- The API base URL is written **once**, in `src/environments/environment.ts`, and each service builds its paths from it. Don't hardcode `http://localhost:8000` in a service.
- The auth token is attached only by `services/interceptor/auth-interceptor.ts`, and the session is cleared only through the `Auth` service.
- **Map errors by HTTP status to Italian messages** with the maps in `shared/utils.ts` (`CREATE_INCASSO_ERRORS`, `SCAN_ERRORS`, …). Don't show backend `detail` strings to the user.
- Reusable helpers and constants go in `shared/utils.ts`. Don't declare functions or constants at module level in a service or component file; keep them as class members.

### Tests

- Vitest with `TestBed`, `provideHttpClientTesting` and `HttpTestingController`. Put a spec next to every service and next to any component with logic beyond plain display.
