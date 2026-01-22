# Auto-Seed Setup Complete! 🎉

## What's Been Changed

Your Docker setup now automatically seeds the database with `final_seed_snapshot.json` when you run `docker-compose up -d --build`.

### Files Modified/Created:

1. **`backend/docker-entrypoint.sh`** (NEW)
   - Waits for database to be ready
   - Automatically applies `seed_data/final_seed_snapshot.json` with `--purge`
   - Starts the FastAPI server
   - Controlled by `AUTO_SEED_ON_STARTUP` environment variable (default: enabled)

2. **`backend/Dockerfile`** (MODIFIED)
   - Changed from CMD to ENTRYPOINT to use the new entrypoint script
   - Made the entrypoint script executable

3. **`docker-compose.yml`** (MODIFIED)
   - Added comment clarifying AUTO_SEED_ON_STARTUP applies final_seed_snapshot.json

4. **`.env.example`** (NEW)
   - Template for environment variables
   - Documents AUTO_SEED_ON_STARTUP and other settings

5. **`AUTO_SEED_GUIDE.md`** (NEW)
   - Complete guide on the auto-seed feature
   - Configuration options
   - Troubleshooting tips

## How to Use

### Simple Usage (Default)

Just run:
```bash
docker-compose up -d --build
```

The backend will automatically:
1. Wait for the database to be ready
2. Apply `backend/seed_data/final_seed_snapshot.json` (purge existing data)
3. Start the server

### Disable Auto-Seed

Create a `.env` file:
```bash
AUTO_SEED_ON_STARTUP=0
```

Then run:
```bash
docker-compose up -d --build
```

### Update the Seed Data

After making changes to your database, export a new snapshot:
```bash
# From repo root
python backend/seed_snapshot.py export --out backend/seed_data/final_seed_snapshot.json
```

Commit the updated snapshot, and it will be used on next startup.

## Verification

After running `docker-compose up -d --build`, check the logs:

```bash
docker logs sp-research-backend
```

You should see:
```
🚀 Starting backend container...
⏳ Waiting for database to be ready...
✅ Database is ready!
🌱 Auto-seeding database with final_seed_snapshot.json...
✅ Seeding completed successfully!
🚀 Starting FastAPI server...
```

## Next Steps

1. Test the setup:
   ```bash
   docker-compose down -v  # Remove volumes to start fresh
   docker-compose up -d --build
   ```

2. Access the API:
   - Backend: http://localhost:8000/docs
   - Frontend: http://localhost:5173

3. Verify the data is seeded correctly by checking the UI or API

## Troubleshooting

If something goes wrong:

```bash
# Check logs
docker logs sp-research-backend

# Enter the container
docker exec -it sp-research-backend bash

# Manual seed
docker exec -it sp-research-backend python seed_snapshot.py apply --in seed_data/final_seed_snapshot.json --purge
```

For more help, see [AUTO_SEED_GUIDE.md](AUTO_SEED_GUIDE.md)
