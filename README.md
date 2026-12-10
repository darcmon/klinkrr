# klinkrr

Permanent, human-readable links to files and redirects that you can update without changing the URL. Admins submit a new version of a location such as `/employee-handbook`, it's approved (or published immediately, depending on the location's setting), and the same link serves the new content.

This README describes the current app. See [architecture direction](docs/architecture.md) for agreed plans around organization and personal namespaces, multi-organization permissions, and integrations.

## Prerequisites

- Python 3.11+
- Node.js 20+ and npm
- Docker with Docker Compose

## Setup

Once you've done the one-time setup below, `make up` starts the database/storage and `make dev` runs backend + frontend together in one terminal (Ctrl-C stops both). Run `make install` after cloning to create the venv and install frontend deps.

### 1. Environment

```bash
cp .env.example .env
```

Set the first owner's email in `.env`:

```dotenv
ADMIN_EMAIL=you@example.com
```

This is only used to create the first owner when the database has no users. Use an email you can sign in with at Google or Microsoft, and set up sign-in below. The other defaults work for local development.

### 2. Database and file storage

```bash
docker compose up -d
```

This starts PostgreSQL on `localhost:5432` and MinIO (S3-compatible storage) on `localhost:9000`.

Create the storage bucket: open the MinIO console at http://localhost:9001, sign in with `minioadmin` / `minioadmin`, and create a bucket named after `S3_BUCKET` in `.env` (`file-approval` by default).

### 3. Backend

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
alembic upgrade head
uvicorn backend.main:app --reload --port 8000
```

On first start this creates the owner from `ADMIN_EMAIL`. Check with http://localhost:8000/health.

### 4. Frontend

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173 and sign in with Google or Microsoft using `ADMIN_EMAIL`. That first sign-in claims the owner account.

## Sign-in setup (required)

klinkrr has no passwords. Register an OAuth app with at least one provider using these redirect URLs:

```text
http://localhost:8000/admin/auth/microsoft/callback
http://localhost:8000/admin/auth/google/callback
```

Then set `MICROSOFT_CLIENT_ID`, `MICROSOFT_CLIENT_SECRET`, `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in `.env` and restart the backend.

Sign-up is off by default: only people already added as members can sign in (**Settings → Members**). Their first sign-in claims the account when the provider has verified the email: Google always does; Microsoft work or school accounts need the `xms_edov` optional claim turned on in the app registration's token configuration, and personal accounts must use an outlook.com, hotmail.com, live.com or msn.com address.

`GOOGLE_SELF_SERVE_ENABLED` and `MICROSOFT_SELF_SERVE_ENABLED` open sign-up per provider: a new person with a provider-verified email gets an account with no memberships and publishes as themselves. Set either back to `false` to close sign-up again; existing accounts keep working.

## Optional

### Test accounts

Without invitations, add local accounts with the dev-only seed script (it refuses to run in production):

```bash
python -m backend.scripts.seed_user someone@example.com --org acme --role uploader
```

The account's first verified Google or Microsoft sign-in with that email claims it. Leave out `--google-sub` and `--microsoft-sub` when testing that: an account that already has a provider id can't be claimed by email.

### Redirect links

Submitting redirect links runs a URL safety check through Google Web Risk. Set `WEB_RISK_API_KEY` in `.env`; without it, link submissions are refused. File uploads work without it.

## Tests

```bash
pytest                      # backend
cd frontend && npm test     # frontend
```

Tests that need a real database are skipped unless `PHASE1_TEST_DATABASE_URL` points at a disposable, migrated PostgreSQL database. They create and delete data, so never point it at a database you care about.

## Updating an existing checkout

After pulling, run `pip install -e '.[dev]'` and `alembic upgrade head`. Two things these don't do:

- Remove packages dropped from `pyproject.toml`. Uninstall them yourself (`python -m pip uninstall bcrypt passlib` after passwords were removed).
- Clean up `.env`. The backend refuses to start when `.env` has a key it no longer reads (`Extra inputs are not permitted`), so delete removed settings such as `ADMIN_PASSWORD`.

## Local data

Treat everything in the local database and MinIO as disposable. `docker compose down -v` deletes both.

## Deploying

`render.yaml` is a Render Blueprint for the API, admin app, database and a daily audit-log cleanup job. Set `ENVIRONMENT=production` in any deployment: the API then refuses to start with unsafe settings such as a placeholder `SECRET_KEY` or non-https origins, and lists what to fix.

- `preDeployCommand` runs `alembic upgrade head` while the previous version is still serving. A migration that drops a column breaks the running version until the new one starts, so drop columns one deploy after the code stops using them.
- Removing a `sync: false` key from `render.yaml` doesn't delete the value already set on Render. Delete it in the dashboard too.

### Shutting down an account

```bash
python -m backend.scripts.deactivate_user someone@example.com
python -m backend.scripts.deactivate_user someone@example.com --reactivate
```

Run it from the API service's shell on Render. The account is refused on its next request and its `/@username/` links stop within seconds. Nothing is deleted, and the change is audited.
