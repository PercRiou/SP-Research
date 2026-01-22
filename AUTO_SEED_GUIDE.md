# Auto-Seed Configuration

## Overview

The backend Docker container now automatically seeds the database with `final_seed_snapshot.json` when it starts up. This ensures a consistent, reproducible database state without manual intervention.

## How It Works

1. When you run `docker-compose up -d --build`, the backend container:
   - Waits for the database to be ready
   - If `AUTO_SEED_ON_STARTUP=1` (enabled by default), it seeds only when the DB appears empty
   - Applies `backend/seed_data/final_seed_snapshot.json` using `seed_snapshot.py apply --purge`
   - Starts the FastAPI server

2. The seeding process:
   - Purges existing data (clean slate)
   - Loads all master data, offerings, and constraints from the snapshot
   - Ensures deterministic, reproducible state

## Configuration

### Enable/Disable Auto-Seed

Set the environment variable in your `.env` file or docker-compose.yml:

```bash
# Enable auto-seed (default)
AUTO_SEED_ON_STARTUP=1

# Disable auto-seed
AUTO_SEED_ON_STARTUP=0
```

### Force re-seed (destructive)

If you want to re-apply the snapshot even when the DB already has data (this purges), set:

```bash
AUTO_SEED_FORCE=1
```

### When to Disable

Disable auto-seeding if:
- You want to preserve existing database data
- You're in production and don't want automatic resets
- You're debugging and need to keep current state

### Updating the Seed Data

To update the `final_seed_snapshot.json`:

1. Make your changes in the running system (via API or database)
2. Export a new snapshot:
   ```bash
   python backend/seed_snapshot.py export --out backend/seed_data/final_seed_snapshot.json
   ```
3. Rebuild and restart containers:
   ```bash
   docker-compose up -d --build
   ```

## Manual Seeding

If you disabled auto-seed but want to seed manually:

```bash
# Option 1: Use the seed service profile
docker-compose --profile seed up seed

# Option 2: Run inside the backend container
docker exec -it sp-research-backend python seed_snapshot.py apply --in seed_data/final_seed_snapshot.json --purge

# Option 3: From host (if database is exposed on port 3307)
cd backend
DB_PORT=3307 python seed_snapshot.py apply --in seed_data/final_seed_snapshot.json --purge
```

## Troubleshooting

### Seed file not found
```
⚠️  Warning: seed_data/final_seed_snapshot.json not found, skipping seed
```
**Solution**: Ensure `backend/seed_data/final_seed_snapshot.json` exists in your repository.

### Database connection timeout
```
❌ Database did not become ready in time
```
**Solution**: The database health check may be failing. Check:
- Database container is running: `docker ps`
- Database logs: `docker logs sp-research-db`
- Increase retry count in `backend/docker-entrypoint.sh` if needed

### Seeding errors
**Solution**: Check backend logs:
```bash
docker logs sp-research-backend
```

## Quick Start

1. Clone the repository
2. Copy `.env.example` to `.env` (optional, defaults work)
3. Run:
   ```bash
   docker-compose up -d --build
   ```
4. Wait for auto-seed to complete (~10-30 seconds)
5. Access the API at `http://localhost:8000`

The database will be automatically seeded with the final snapshot!
