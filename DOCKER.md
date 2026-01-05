# Docker (Step-by-step)

Run the full stack (MySQL + FastAPI backend + React frontend) using Docker Compose.

This is the recommended path if you don’t want to install Python/Node/MySQL locally.

---

## What you get

- Frontend: http://localhost:5173
- Backend docs: http://localhost:8000/docs
- MySQL exposed on host: `localhost:3307` (container is 3306)

---

## Prerequisites

If you pulled this repo on a new machine, you must install Docker first.

### Install Docker

- **Windows (recommended)**: Install Docker Desktop
	- Download: https://www.docker.com/products/docker-desktop/
	- Make sure virtualization is enabled in BIOS/UEFI
	- Docker Desktop will prompt you to enable WSL2 if needed
- **macOS**: Install Docker Desktop
	- Download: https://www.docker.com/products/docker-desktop/
- **Linux**: Install Docker Engine + Docker Compose
	- Docs: https://docs.docker.com/engine/install/

Then make sure Docker is running (Docker Desktop “Engine running”).

Verify:
```bash
docker --version
docker compose version
```

---

## 1) Start the app (build + run)

From the repo root:

```bash
docker compose up -d --build
```

Check containers:
```bash
docker compose ps
```

Open in browser:
- UI: http://localhost:5173
- API docs: http://localhost:8000/docs

---

## 2) Seed sample data (recommended)

Seeding is not automatic.

Option A (recommended): run seed inside the running backend container:
```bash
docker compose exec -T backend python seed_cpe_ece_sample.py --purge
```

Option B: run the one-shot seed service (profile-based):
```bash
docker compose --profile seed run --rm --build seed
```

If your Docker Compose version does not support `--profile`, use the environment variable form:
```bash
COMPOSE_PROFILES=seed docker compose run --rm --build seed
```

This seeds the **CPE/ECE dataset from CSVs** (from `backend/seed_cpe_ece_sample.py`).
It purges existing non-system data first, then recreates only **ECE + CPE** departments, rooms, professors, courses, course↔department links, and offerings.

Note: when running in Docker, the seed script uses the bundled CSVs under `backend/seed_data/cpe_ece_department/` (unless you set `CPE_ECE_DATA_DIR`).

The seed script uses the legacy **"old"** and **"new"** curriculum CSV files as *inputs* (to support multiple cohorts), but **`curriculum_versions` is no longer a database table**.
Offerings are generated using a rollout mapping by year level (so multiple cohorts can coexist in one database).

---

## 3) Quick verification

Backend health:
```bash
curl http://localhost:8000/health
```

List a few tables:
```bash
curl http://localhost:8000/api/departments
curl http://localhost:8000/api/timeslots
curl http://localhost:8000/api/rooms
curl http://localhost:8000/api/professors
```

On Windows PowerShell, you can use:
```powershell
Invoke-RestMethod http://localhost:8000/api/departments
```

---

## 4) Stop / restart

Stop containers:
```bash
docker compose down
```

Start again:
```bash
docker compose up -d
```

If you pulled new code or changed backend/frontend source files, you must rebuild the images (this repo does not bind-mount source code into containers):
```bash
docker compose up -d --build
```

---

## 5) Reset the database (wipe all data)

Warning: this deletes the MySQL volume (all DB data).

```bash
docker compose down -v
docker compose up -d --build
docker compose --profile seed run --rm seed
```

---

## Troubleshooting

### Course Offerings page shows error / 500

If you updated/pulled new code while keeping the existing MySQL Docker volume, the DB schema may be older than the backend models.

If backend logs show a schema mismatch (example):
`Unknown column 'course_offerings.department_id' in 'field list'`

This usually means your existing MySQL volume was initialized with an older schema. Choose one:

Option A (preserve data): apply the migration
```bash
docker compose exec -T db mysql -uroot -ppassword < database/migrations/001_curriculum_versions_to_department_id.sql
docker compose restart backend
```

On Windows PowerShell, if input redirection is problematic:
```powershell
Get-Content -Raw .\database\migrations\001_curriculum_versions_to_department_id.sql |
	docker compose exec -T db mysql -uroot -ppassword
docker compose restart backend
```

Option B (destructive): wipe/recreate the DB volume
```bash
docker compose down -v
docker compose up -d --build
```

### I pulled new code but behavior didn’t change

The backend/frontend containers are built from images (no live code mount). If an API change (e.g. `DELETE /api/offerings/{id}?force=true`) isn’t taking effect, rebuild and restart:
```bash
docker compose up -d --build backend frontend
```

### Port conflicts

- Backend uses `8000` and frontend uses `5173`.
- MySQL is mapped to host `3307` (to avoid common conflicts with an existing local MySQL on `3306`).

If `8000` or `5173` is in use, change the left side of the port mapping in `docker-compose.yml`.

### Connect to MySQL from your host

Defaults are in `docker-compose.yml`:
- user: `root`
- password: `password` (or `MYSQL_ROOT_PASSWORD`)
- database: `scheduling_system` (or `MYSQL_DATABASE`)
- host port: `3307`

Example:
```bash
mysql -h 127.0.0.1 -P 3307 -u root -p
```

### Frontend can’t reach backend

The UI uses `VITE_API_BASE_URL`.

- When using the UI on the same machine: `http://localhost:8000/api`
- From another device on the network: use your PC’s LAN IP, e.g. `http://192.168.1.10:8000/api`

After changing it, rebuild:
```bash
docker compose up -d --build
```
