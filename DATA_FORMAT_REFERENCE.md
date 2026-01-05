# Data Format Reference (CPE/ECE-compatible)

This project works best when you upload *one folder* containing a few CSVs with consistent headers.

The backend seeder already supports these filenames:
- Rooms: `ECE-CPE Department - Rooms _ Custodians.csv` (fallback: `room.csv`)
- Course lists (legacy filenames):
  - `new ece curriculum.csv`
  - `old ece curriculum.csv`
  - `new cpe curriculum.csv`
  - `old cpe curriculum.csv`

If you keep your future uploads close to the **canonical formats** below, you can avoid manual per-record uploads and reduce parsing issues.

---

## 1) Rooms CSV (optimized)

**Filename (recommended):** `ECE-CPE Department - Rooms _ Custodians.csv`

**Recommended canonical headers (use these going forward)**
- `room_name` (string, required): display name; can include aliases like `AL211A/CSLAB1`.
- `is_lab` (Yes/No or True/False, optional): whether the room is a lab.
- `capacity` (int, optional): defaults can be applied by the seeder if missing.
- `custodian_employee_id` (string, optional): if you want to map rooms to custodians.

**Backward compatible (currently supported by the seeder)**
- `Room Name`
- `Lab?`
- `Custodian id`

**Rules**
- `room_name` must be unique (case-insensitive is safest).
- `is_lab` should be `Yes` / `No` (or `True` / `False`).

Example header (optimized):
```
room_name,is_lab,capacity,custodian_employee_id
```

Example header (legacy-compatible):
```
Room Name,Lab?,Custodian id
```

---

## 2) Course List CSV (legacy “curriculum” files)

You will typically have *one CSV per department per cohort tag* (ex: ECE-old, ECE-new, CPE-old, CPE-new).

Note: `curriculum_versions` is **not** a DB table anymore. These files are still used as inputs to create **courses**, link them to a **department** (`course_departments`), and generate **offerings**.

### Canonical headers (use these going forward)

These are the minimum fields the system needs to create **courses**, link them to a **department**, and create **offerings**.

**Required columns**
- `course_code` (string): unique identifier (max 20 chars recommended). Example: `NSCS101`.
- `course_name` (string)
- `year_level` (int): `1`–`4`
- `semester` (int): `1` or `2` (see note below)
- `units` (int): total units
- `is_lab` (Yes/No or True/False)

**Optional columns**
- `curriculum_year` (int): still accepted from older CSVs (e.g. `2018`, `2024`, `2025`), but it is not stored as a separate table.

**Optional columns (strongly recommended)**
- `lecture_units` (int)
- `lab_units` (int)

**Optional columns**
- `professor_name` (string)
- `room_hint` (string)

**Rules that avoid import problems**
- `year_level` must be numeric. Avoid non-numeric values like `Elective` if you want it imported.
- `semester` should be `1` or `2` if you want *offerings* created.
  - `Summer` (or any non-1/2) can be used to import the **course**, but it will not create offerings.
- Keep `course_code` stable across versions; the DB uses a single `courses` table with globally-unique `course_code`.

Example header (optimized):
```
course_code,course_name,year_level,semester,units,lecture_units,lab_units,is_lab,professor_name,room_hint
```

### Backward compatible headers (currently supported)

Your existing CSVs are still accepted. The seeder recognizes common variants like:
- `Course Code`, `Course Name`, `Year Level`, `Semester`, `Curriculum version`
- `Credit Unit`, `Credit Units Lec`, `Credit Units Lab`
- `Professor Name` / `Teacher Name`

If you can, prefer the optimized headers to keep everything consistent.

---

## 3) Optional: Sections CSV (optimized)

The course list files define **what subjects exist**. A separate offerings/sections file defines **what sections you are scheduling** (and expected student counts).

**Filename (suggested):** `sections.csv`

**Recommended canonical headers**
- `academic_year` (int): e.g. `2025`
- `semester` (int): `1` or `2`
- `department_id` (string): `ECE` or `CPE`
- `year_level` (int): `1`–`4`
- `section_id` (string): e.g. `ECE1A`
- `expected_student_count` (int)

Example header (optimized):
```
academic_year,semester,department_id,year_level,section_id,expected_student_count
```

**Why this helps**
- You can add/remove sections without touching course definitions.
- It matches how scheduling is usually requested: *department + year level + section size*.

---

## Recommended “upload folder” layout

Put these files together in one folder and upload/mount that folder:

```
my_upload_batch/
  ECE-CPE Department - Rooms _ Custodians.csv
  new ece curriculum.csv
  old ece curriculum.csv
  new cpe curriculum.csv
  old cpe curriculum.csv
  sections.csv   (optional)
```

---

## CSV hygiene checklist

- Encoding: UTF-8
- Separator: comma `,`
- Quote fields containing commas (e.g., course names)
- Avoid merged cells / Excel artifacts; export to CSV
- Keep headers exactly as shown (or at least consistent)

If you want, tell me whether you plan to upload via **frontend UI**, **API**, or **Docker volume**, and I can tailor the folder+endpoint steps to that workflow.
