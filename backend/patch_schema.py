from app.database import SessionLocal, Base, engine
from sqlalchemy import text

db = SessionLocal()
try:
    db.execute(text("ALTER TABLE manual_schedule_uploads ADD COLUMN evaluation_mode ENUM('partial', 'full') NOT NULL DEFAULT 'partial'"))
    db.execute(text("ALTER TABLE manual_schedule_uploads ADD COLUMN completeness_score FLOAT DEFAULT 0.0"))
    db.execute(text("ALTER TABLE manual_schedule_uploads ADD COLUMN total_raw_rows INT DEFAULT 0"))
    db.commit()
    print("Successfully altered manual_schedule_uploads")
except Exception as e:
    print(f"Error altering manual_schedule_uploads (maybe columns already added): {e}")
finally:
    db.close()

try:
    # Importing models registers them with Base.metadata
    from app import models
    Base.metadata.create_all(bind=engine)
    print("Successfully created missing tables (like manual_schedule_raw_rows).")
except Exception as e:
    print(f"Error creating tables: {e}")
