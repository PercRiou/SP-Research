import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'backend'))
os.environ.setdefault('DB_HOST', 'localhost')
os.environ.setdefault('DB_PORT', '3306')
os.environ.setdefault('DATABASE_URL', 'mysql+pymysql://root:@automatedscheduling2024@localhost:3306/scheduling_system')

from app.database import SessionLocal
from app import models
from app.routers.manual_upload import _compute_upload_local_report

db = SessionLocal()
upload = db.query(models.ManualScheduleUpload).filter_by(upload_id=37).first()
rows = db.query(models.ManualScheduleRawRow).filter_by(upload_id=37).order_by(models.ManualScheduleRawRow.row_index).all()
print(f"Total raw rows: {len(rows)}")
report = _compute_upload_local_report(upload, rows, db)
sc4 = [v for v in report.get('violations', []) if v.get('rule_code') == 'SC4']
print(f"SC4 count: {len(sc4)}")
for v in sc4:
    ri = v.get('row_index')
    det = v.get('violation_details')
    print(f"  row={ri}: {det}")

# Check what raw rows have night classes for year 1-2
print("\n--- Night class rows for year 1-2 ---")
for r in rows:
    yl = r.year_level
    tf = r.time_from or ''
    code = r.subject_code or ''
    sec = r.section or ''
    prog = r.program or ''
    if yl in ('1', '2') and 'PM' in tf.upper():
        from app.routers.manual_upload import _parse_time_value
        try:
            from datetime import time
            st = _parse_time_value(tf)
            if st >= time(18, 0):
                print(f"  row={r.row_index} {prog} yr={yl} {code} {sec} {tf}-{r.time_to}")
        except:
            pass

db.close()
