# Google Cloud VM Deployment Guide

This guide describes the recommended deployment shape for this repository for a short internal rollout of about 2 weeks for 3 department chairs and 4 researchers.

## Recommended Deployment Shape

Use a single Google Cloud VM and run the full stack on that machine:

- frontend
- backend
- MySQL
- reverse proxy

This is the best fit for the current codebase because the backend runs long solver jobs and the existing local topology already matches a 3-service deployment in `docker-compose.yml`.

## Why This Shape

- Lowest cost for a 2-week internal deployment
- Minimal changes from the current Docker Compose setup
- Easier to debug than splitting frontend, backend, and DB across managed services
- Better fit for ASP and LP solver workloads that can run for minutes and use subprocesses

## Current Blockers Before Deployment

The frontend is not production-ready yet. These items should be fixed before deploying:

1. `frontend/Dockerfile` currently runs the Vite dev server instead of building and serving production assets.
2. `frontend/src/api/client.ts` contains a fallback that forces API calls to port `8000`, which will break when the app is served behind one reverse proxy on ports `80` or `443`.
3. `frontend/src/api/client.ts` assumes token auth and redirects `401` responses to `/login`, but the app does not expose a matching login route and the backend does not appear to enforce auth consistently.
4. Production should use same-origin `/api` routing instead of the dev proxy behavior in `frontend/vite.config.ts`.

## Target Production Topology

- Browser requests `https://your-host/`
- Reverse proxy serves frontend static files at `/`
- Reverse proxy forwards `/api/*` to the FastAPI backend
- Backend connects to local MySQL
- Backend runs ASP and LP solver jobs inside the VM environment

## Deployment Steps

### 1. Provision the VM

Recommended baseline VM for this rollout:

- 2 to 4 vCPU
- 4 to 8 GB RAM
- Ubuntu LTS
- 30 to 50 GB standard persistent disk

If solver runs are frequent, prefer 4 vCPU and 8 GB RAM.

### 2. Install runtime dependencies

Install on the VM:

- Docker Engine
- Docker Compose plugin
- Git
- optional: Nginx or Caddy if you want the reverse proxy outside Docker

### 3. Clone the repository

Clone the repo onto the VM and enter the repo root.

### 4. Prepare environment configuration

Set production values for at least:

- `MYSQL_ROOT_PASSWORD`
- `MYSQL_DATABASE`
- `CORS_ORIGINS`
- `VITE_API_BASE_URL`
- any solver tuning variables you want to keep from local Docker

For same-host deployment behind a reverse proxy, the frontend should prefer `/api` instead of a hardcoded host and port.

### 5. Fix frontend production serving

Before deployment, update the frontend so it can be built and served in production:

- replace dev-server container behavior in `frontend/Dockerfile`
- remove or neutralize the `:8000` fallback in `frontend/src/api/client.ts`
- remove or neutralize the broken `/login` redirect behavior in `frontend/src/api/client.ts`

### 6. Build and run the stack

Run the stack with Docker Compose and verify:

- DB starts and becomes healthy
- backend waits for DB and starts correctly
- auto-seeding behavior is correct for your intended dataset
- frontend can reach backend successfully

### 7. Put a reverse proxy in front

Use a reverse proxy so the browser sees one host:

- `/` -> frontend
- `/api` -> backend

This avoids CORS and host/port mismatch issues and is the correct production shape for this repo.

### 8. Lock down access

Because full app auth is deferred for this short rollout, add protection at the edge:

- restrict firewall ingress where possible
- optionally add basic auth at the reverse proxy
- do not expose MySQL publicly
- only expose web ports needed by users

### 9. Apply light API controls

Target the expensive endpoints rather than limiting everything heavily:

- strict limit on `POST /api/scheduler/runs`
- strict limit on `POST /api/manual-upload/upload`
- moderate limit on write-heavy CRUD endpoints
- loose or no limit on read-heavy endpoints for this small user group

### 10. Verify end-to-end behavior

Test these flows before handing the app to users:

- landing page and role picker
- dashboard load
- CRUD operations on at least one master-data page
- trigger solver run
- poll solver status
- inspect generated schedules
- manual upload flow

## Security Notes

For this 2-week deployment, role selection in the frontend is not security. It is only a UI mode switch.

Do not rely on `RolePicker` as authorization.

If real authentication is required later, it should be added in the backend and enforced on the API, not only in the frontend.

## Operational Notes

- Keep the deployment in one region
- Stop or delete the VM immediately after the 2-week usage window to stop billing
- Keep a DB backup or seed snapshot before major reseeding or destructive testing
- Monitor CPU during solver runs; solver workload is the main operational risk for this app

## Minimum Fixes Required Before Launch

1. Make the frontend production-buildable and serve static assets.
2. Fix API base URL handling for same-host deployment.
3. Remove broken frontend-only auth redirects.
4. Set production CORS correctly.
5. Put the app behind a reverse proxy.

## Suggested Verification Checklist

- Frontend production build succeeds
- Backend health endpoint responds successfully
- Frontend uses same-origin `/api`
- No request attempts go to forced port `8000` from the browser
- Solver run can be created and completed from the deployed VM
- Reverse proxy routing works for both frontend and backend
- Only intended users can access the site

## Out of Scope For This Short Rollout

- full backend authentication and role-based authorization
- multi-VM scaling
- Cloud SQL migration
- Cloud Run or managed worker refactor
- high availability deployment