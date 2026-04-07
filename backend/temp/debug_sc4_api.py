from app.database import SessionLocal
from app import models
from app.routers.manual_upload import (
    get_upload_violations,
    _get_cached_upload_local_report,
    _get_sufficient_persisted_upload_report,
)

db = SessionLocal()
upload = db.query(models.ManualScheduleUpload).filter_by(upload_id=37).first()

# Check cache
cached = _get_cached_upload_local_report(37)
print(f"Cached report: {cached is not None}")
if cached:
    sc4_c = [v for v in cached.get("violations", []) if v.get("rule_code") == "SC4"]
    print(f"  SC4 in cache: {len(sc4_c)}")

# Check persisted report
persisted = _get_sufficient_persisted_upload_report(upload, db)
print(f"Persisted report: {persisted is not None}")
if persisted:
    sc4_p = [v for v in persisted.get("violations", []) if v.get("rule_code") == "SC4"]
    print(f"  SC4 in persisted: {len(sc4_p)}")

# Get violations via the main function
payload = get_upload_violations(37, db=db)
all_viols = payload.get("violations", [])
sc4_v = [v for v in all_viols if (v.get("rule_code") or "").upper() == "SC4"]
print(f"API SC4 count: {len(sc4_v)}")
for v in sc4_v:
    cc = v.get("course_code", "?")
    sec = v.get("section_id", "?")
    day = v.get("day_of_week", "?")
    st = v.get("start_time", "?")
    et = v.get("end_time", "?")
    print(f"  {cc} {sec} {day} {st}-{et}")

db.close()
