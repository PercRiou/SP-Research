"""LP (PuLP) scheduling solver implementation.

This module is intentionally solver-only: it accepts a SQLAlchemy Session and a SolverRun
record and writes results back to the DB. It imports shared helper utilities from
`app.solvers.shared` to avoid importing FastAPI router code (and thus avoid circular imports).
"""

from __future__ import annotations

from datetime import time as dt_time

from sqlalchemy.orm import Session

from app import models
from app.validators import ScheduleValidator

from .shared import (
    _auto_fix_expected_and_split_oversize_offerings,
    _build_adjacent_timeslot_pairs,
    _build_consecutive_triplets,
    _build_overlapping_timeslot_pairs,
    _fmt_meeting_name,
    _query_offerings_for_term,
    _summarize_hard_violations_for_run,
)


def run_lp_solver_from_db(
    db: Session,
    *,
    academic_year: int,
    semester: int,
    solver_run: models.SolverRun,
    time_limit_seconds: int = 1200,
) -> models.SolverRun:
    import time as _time
    import pulp as lp

    start = _time.time()

    offerings = _query_offerings_for_term(db, academic_year=academic_year, semester=semester)
    # Defensive: split oversize offerings into multiple sections before building room candidates.
    # This prevents failures like: "No compatible rooms ... students=178" when max room capacity is smaller.
    created_sections = _auto_fix_expected_and_split_oversize_offerings(db, offerings=offerings)
    if created_sections:
        offerings = _query_offerings_for_term(db, academic_year=academic_year, semester=semester)
    if not offerings:
        solver_run.status = "failed"
        solver_run.error_message = "No course offerings found for this academic year/semester"
        db.commit()
        db.refresh(solver_run)
        return solver_run

    # HC14 (schema-backed): offerings may be unlocked from a fixed professor.
    # The current LP model assumes professor is fixed per offering, so we do a minimal
    # deterministic assignment for unlocked offerings with professor_id=NULL.
    any_missing_professor = any(o.professor_id is None for o in offerings)
    if any_missing_professor:
        all_professors = db.query(models.Professor).all()
        if not all_professors:
            solver_run.status = "failed"
            solver_run.error_message = "No professors found to assign to unlocked offerings."
            db.commit()
            db.refresh(solver_run)
            return solver_run

        for off in offerings:
            if off.professor_id is not None:
                continue
            if bool(getattr(off, "is_professor_locked", True)):
                solver_run.status = "failed"
                solver_run.error_message = (
                    f"{_fmt_meeting_name(off, 'lecture')}: offering is locked to a professor but professor is not assigned."
                )
                db.commit()
                db.refresh(solver_run)
                return solver_run

            off_dept = getattr(off, "department_id", None)
            if off_dept is not None:
                candidates = [p for p in all_professors if str(p.department_id) == str(off_dept)]
            else:
                course_depts = (
                    db.query(models.CourseDepartment)
                    .filter(models.CourseDepartment.course_id == off.course_id)
                    .all()
                )
                allowed_dept_ids = {cd.department_id for cd in course_depts}
                if allowed_dept_ids:
                    candidates = [p for p in all_professors if p.department_id in allowed_dept_ids]
                else:
                    candidates = list(all_professors)

            if not candidates:
                solver_run.status = "failed"
                solver_run.error_message = (
                    f"{_fmt_meeting_name(off, 'lecture')}: no eligible professors found (mastery mismatch / no matching departments)."
                )
                db.commit()
                db.refresh(solver_run)
                return solver_run

            candidates.sort(key=lambda p: p.professor_id)
            off.professor_id = candidates[0].professor_id
            db.add(off)

        db.commit()

    rooms = db.query(models.Room).all()
    timeslots = db.query(models.Timeslot).filter(models.Timeslot.is_blocked == False).all()  # noqa: E712
    if not rooms or not timeslots:
        solver_run.status = "failed"
        solver_run.error_message = "Missing rooms or available timeslots to schedule."
        db.commit()
        db.refresh(solver_run)
        return solver_run

    overlap_pairs = _build_overlapping_timeslot_pairs(timeslots)

    # Day-pairing patterns: prefer MW / TTh / FriSat when possible.
    # Standalone meetings are still allowed on any day.
    timeslot_by_id: dict[int, models.Timeslot] = {int(t.timeslot_id): t for t in timeslots}
    timeslot_key_to_id: dict[tuple[str, dt_time, dt_time], int] = {
        (str(t.day_of_week), t.start_time, t.end_time): int(t.timeslot_id) for t in timeslots
    }
    pair_start_to_other_day: dict[str, str] = {
        "Monday": "Wednesday",
        "Tuesday": "Thursday",
        "Friday": "Saturday",
    }
    pair_pattern_by_start_day: dict[str, str] = {
        "Monday": "MW",
        "Tuesday": "TTh",
        "Friday": "FriSat",
    }

    # Preload restrictions/preferences
    course_ids = {o.course_id for o in offerings}
    professor_ids = {o.professor_id for o in offerings if o.professor_id is not None}

    course_timeslots = db.query(models.CourseTimeslot).filter(models.CourseTimeslot.course_id.in_(course_ids)).all()
    course_ts_map: dict[tuple[int, str], list[models.CourseTimeslot]] = {}
    for row in course_timeslots:
        course_ts_map.setdefault((row.course_id, str(row.meeting_type)), []).append(row)

    prof_ts = db.query(models.ProfessorTimeslot).filter(models.ProfessorTimeslot.professor_id.in_(professor_ids)).all()
    forbidden_set = {(pt.professor_id, pt.timeslot_id) for pt in prof_ts if pt.constraint_type == "forbidden"}
    fixed_map: dict[int, set[int]] = {}
    preferred_map: dict[int, set[int]] = {}
    for pt in prof_ts:
        if pt.constraint_type == "preferred":
            preferred_map.setdefault(pt.professor_id, set()).add(pt.timeslot_id)
        elif pt.constraint_type == "fixed":
            fixed_map.setdefault(pt.professor_id, set()).add(pt.timeslot_id)

    # Note: room primary-owner preference is intentionally not modeled here because the thesis soft constraints
    # list only SC1–SC3.

    # Build candidate assignments per meeting component
    # meeting_key = (offering_id, meeting_type)
    meeting_keys: list[tuple[int, str]] = []
    meeting_required_hours: dict[tuple[int, str], float] = {}
    meeting_professor: dict[tuple[int, str], int] = {}
    meeting_section: dict[tuple[int, str], str] = {}
    meeting_locked_room: dict[tuple[int, str], int | None] = {}
    meeting_locked_timeslot: dict[tuple[int, str], int | None] = {}

    for off in offerings:
        course = off.course
        if not course:
            continue

        prof_id = off.professor_id
        section_id = str(getattr(off, "section_id", "") or "").strip().upper()

        # Model lecture + lab as separate meetings when hours > 0
        if int(getattr(course, "lecture_hours", 0) or 0) > 0:
            mk = (off.offering_id, "lecture")
            meeting_keys.append(mk)
            meeting_required_hours[mk] = float(course.lecture_hours)
            meeting_professor[mk] = prof_id
            meeting_section[mk] = section_id

        if int(getattr(course, "lab_hours", 0) or 0) > 0:
            mk = (off.offering_id, "lab")
            meeting_keys.append(mk)
            meeting_required_hours[mk] = float(course.lab_hours)
            meeting_professor[mk] = prof_id
            meeting_section[mk] = section_id

        # If no explicit hours, fall back to a single lecture meeting (keeps legacy seed data working)
        if int(getattr(course, "lecture_hours", 0) or 0) == 0 and int(getattr(course, "lab_hours", 0) or 0) == 0:
            mk = (off.offering_id, "lecture")
            meeting_keys.append(mk)
            meeting_required_hours[mk] = float(getattr(course, "units", 1) or 1)
            meeting_professor[mk] = prof_id
            meeting_section[mk] = section_id

    if not meeting_keys:
        solver_run.status = "failed"
        solver_run.error_message = "No schedulable meeting components found for offerings (missing lecture_hours/lab_hours)."
        db.commit()
        db.refresh(solver_run)
        return solver_run

    adjacent_pairs = _build_adjacent_timeslot_pairs(timeslots)
    triplets = _build_consecutive_triplets(timeslots)

    # candidates[(offering_id, meeting_type)] -> list[(room_id, timeslot_id)]
    candidates: dict[tuple[int, str], list[tuple[int, int]]] = {}
    # soft penalties per assignment
    penalty_nonpreferred: dict[tuple[int, str, int, int], int] = {}
    penalty_custodian: dict[tuple[int, str, int, int], int] = {}

    offering_by_id: dict[int, models.CourseOffering] = {o.offering_id: o for o in offerings}

    def _constrained_meetings_summary(limit: int = 10) -> str:
        items = sorted(((k, len(v)) for k, v in candidates.items()), key=lambda x: x[1])
        items = items[:limit]
        if not items:
            return ""
        lines = ["Most constrained meetings (fewest options):"]
        for (off_id, mtype), n in items:
            off = offering_by_id.get(off_id)
            lines.append(f"- {_fmt_meeting_name(off, mtype)}: {int(n)} option(s)")
        return "\n".join(lines)

    def _diagnose_infeasibility(limit: int = 10) -> str:
        """Best-effort diagnostics for LP infeasibility.

        This is intentionally heuristic (necessary-but-not-sufficient checks) but aims to surface
        obvious hard conflicts like forced timeslot collisions for a professor/section or locked
        room+timeslot clashes.
        """

        def mk_label(mk: tuple[int, str]) -> str:
            off_id, mtype = mk
            return _fmt_meeting_name(offering_by_id.get(off_id), mtype)

        if not candidates:
            return ""

        def fmt_time(t: dt_time) -> str:
            try:
                return t.strftime("%H:%M")
            except Exception:
                return str(t)

        timeslot_label_by_id: dict[int, str] = {}
        for ts in timeslots:
            timeslot_label_by_id[int(ts.timeslot_id)] = f"{ts.day_of_week} {fmt_time(ts.start_time)}-{fmt_time(ts.end_time)}"

        room_label_by_id: dict[int, str] = {int(r.room_id): str(getattr(r, "room_code", r.room_id)) for r in rooms}

        def ts_label(ts_id: int) -> str:
            return timeslot_label_by_id.get(int(ts_id), f"timeslot_id={int(ts_id)}")

        total_pairs = sum(len(v) for v in candidates.values())
        meeting_count = len(candidates)
        avg_options = (total_pairs / meeting_count) if meeting_count else 0

        lecture_meetings = sum(1 for _off_id, mt in candidates.keys() if str(mt) == "lecture")
        lab_meetings = sum(1 for _off_id, mt in candidates.keys() if str(mt) == "lab")
        required_occupied_slots_min = int(lecture_meetings + 2 * lab_meetings)
        room_timeslot_capacity = int(len(rooms) * len(timeslots))

        def _day_chains(day_ts: list[models.Timeslot]) -> list[int]:
            if not day_ts:
                return []
            ordered = sorted(day_ts, key=lambda t: (t.start_time, t.end_time, int(t.timeslot_id)))
            chains: list[int] = []
            current = 1
            for i in range(len(ordered) - 1):
                if ordered[i].end_time == ordered[i + 1].start_time:
                    current += 1
                else:
                    chains.append(current)
                    current = 1
            chains.append(current)
            return chains

        def _max_no_three_consecutive(n: int) -> int:
            if n <= 0:
                return 0
            return int(n - (n // 3))

        def _max_no_two_consecutive(n: int) -> int:
            if n <= 0:
                return 0
            return int((n + 1) // 2)

        by_day: dict[str, list[models.Timeslot]] = {}
        for ts in timeslots:
            by_day.setdefault(str(ts.day_of_week), []).append(ts)

        hc7_capacity_week = 0
        hc9_lab_capacity_week = 0
        lab_double_block_slots_per_week = 0
        chains_debug: list[str] = []
        for day, day_ts in sorted(by_day.items(), key=lambda kv: kv[0]):
            chains = _day_chains(day_ts)
            if not chains:
                continue
            hc7_day = sum(_max_no_three_consecutive(n) for n in chains)
            hc9_day = sum(_max_no_two_consecutive(n) for n in chains)
            lab_blocks_day = sum(int(n // 2) for n in chains)
            hc7_capacity_week += hc7_day
            hc9_lab_capacity_week += hc9_day
            lab_double_block_slots_per_week += lab_blocks_day
            chains_debug.append(
                f"- {day}: timeslots={len(day_ts)}, chains={chains}, HC7max={hc7_day}, HC9labmax={hc9_day}, Lab2SlotBlocksMax={lab_blocks_day}"
            )

        prof_meeting_counts: dict[int, int] = {}
        prof_lab_counts: dict[int, int] = {}
        prof_lecture_counts: dict[int, int] = {}
        section_meeting_counts: dict[str, int] = {}
        section_lab_counts: dict[str, int] = {}
        section_lecture_counts: dict[str, int] = {}
        for mk in candidates.keys():
            _, mtype = mk
            prof_id = meeting_professor.get(mk)
            section_id = meeting_section.get(mk)
            if prof_id is not None:
                pid = int(prof_id)
                prof_meeting_counts[pid] = prof_meeting_counts.get(pid, 0) + 1
                if str(mtype) == "lab":
                    prof_lab_counts[pid] = prof_lab_counts.get(pid, 0) + 1
                elif str(mtype) == "lecture":
                    prof_lecture_counts[pid] = prof_lecture_counts.get(pid, 0) + 1
            if section_id is not None:
                sid = str(section_id)
                section_meeting_counts[sid] = section_meeting_counts.get(sid, 0) + 1
                if str(mtype) == "lab":
                    section_lab_counts[sid] = section_lab_counts.get(sid, 0) + 1
                elif str(mtype) == "lecture":
                    section_lecture_counts[sid] = section_lecture_counts.get(sid, 0) + 1

        prof_required_slots: dict[int, int] = {}
        for pid in prof_meeting_counts.keys():
            prof_required_slots[pid] = int(prof_lecture_counts.get(pid, 0) + 2 * prof_lab_counts.get(pid, 0))

        section_required_slots: dict[str, int] = {}
        for sid in section_meeting_counts.keys():
            section_required_slots[sid] = int(section_lecture_counts.get(sid, 0) + 2 * section_lab_counts.get(sid, 0))

        def _top_over_capacity(items: list[tuple[str, int, int]], header: str) -> list[str]:
            over = [it for it in items if it[1] > it[2]]
            if not over:
                return []
            over.sort(key=lambda x: (x[1] - x[2]), reverse=True)
            lines = [header]
            for label, cnt, cap in over[:limit]:
                lines.append(f"- {label}: meetings={cnt} > capacity={cap}")
            return lines

        ts_options: dict[tuple[int, str], set[int]] = {}
        for mk, pairs in candidates.items():
            ts_options[mk] = {int(ts_id) for _, ts_id in pairs}

        forced_ts_meetings = [mk for mk, ts_set in ts_options.items() if len(ts_set) == 1]
        forced_pair_meetings = [mk for mk, pairs in candidates.items() if len(pairs) == 1]
        locked_ts_meetings = [mk for mk, ts_id in meeting_locked_timeslot.items() if ts_id is not None]
        locked_room_meetings = [mk for mk, room_id in meeting_locked_room.items() if room_id is not None]

        prof_forced: dict[str, list[tuple[int, str]]] = {}
        sect_forced: dict[str, list[tuple[int, str]]] = {}
        for mk in forced_ts_meetings:
            ts_id = next(iter(ts_options[mk]))
            prof_id = meeting_professor.get(mk)
            section_id = meeting_section.get(mk)
            if prof_id is not None:
                prof_forced.setdefault(f"professor_id={int(prof_id)}, timeslot={ts_label(int(ts_id))}", []).append(mk)
            if section_id is not None:
                sect_forced.setdefault(f"section_id={str(section_id)}, timeslot={ts_label(int(ts_id))}", []).append(mk)

        room_forced: dict[str, list[tuple[int, str]]] = {}
        for mk in forced_pair_meetings:
            room_id, ts_id = candidates[mk][0]
            room_forced.setdefault(
                f"room={room_label_by_id.get(int(room_id), int(room_id))}, timeslot={ts_label(int(ts_id))}",
                [],
            ).append(mk)

        def _top_conflicts(conflicts: dict[object, list[tuple[int, str]]], header: str) -> list[str]:
            items = [(k, v) for k, v in conflicts.items() if len(v) > 1]
            if not items:
                return []
            items.sort(key=lambda kv: len(kv[1]), reverse=True)
            lines = [header]
            for k, v in items[:limit]:
                names = ", ".join(mk_label(mk) for mk in v[:5])
                extra = f" (+{len(v) - 5} more)" if len(v) > 5 else ""
                lines.append(f"- {k}: {len(v)} forced clash(es): {names}{extra}")
            return lines

        prof_meetings: dict[int, list[tuple[int, str]]] = {}
        prof_ts_union: dict[int, set[int]] = {}
        for mk in candidates.keys():
            prof_id = meeting_professor.get(mk)
            if prof_id is None:
                continue
            pid = int(prof_id)
            prof_meetings.setdefault(pid, []).append(mk)
            prof_ts_union.setdefault(pid, set()).update(ts_options.get(mk, set()))

        scarce_profs = []
        for pid, mks in prof_meetings.items():
            ts_cnt = len(prof_ts_union.get(pid, set()))
            scarce_profs.append((pid, len(mks), ts_cnt))
        scarce_profs.sort(key=lambda x: (x[2] - x[1], x[2]), reverse=False)

        lab_room_count = sum(1 for r in rooms if bool(getattr(r, "is_lab", False)))
        lab_2slot_block_capacity_total = int(lab_room_count * lab_double_block_slots_per_week)

        lines = [
            "Infeasibility diagnostics (heuristics):",
            f"- meetings={meeting_count}, total_candidate_pairs={total_pairs}, avg_options_per_meeting={avg_options:.1f}",
            f"- lecture_meetings={lecture_meetings}, lab_meetings={lab_meetings}, required_occupied_slots_min(lecture=1,lab=2)={required_occupied_slots_min}",
            f"- total_room_timeslot_capacity={room_timeslot_capacity} (=rooms*timeslots)",
            f"- lab_rooms={lab_room_count}, lab_2slot_block_capacity_total={lab_2slot_block_capacity_total} (=lab_rooms*sum_floor(chain/2))",
            f"- forced_timeslot_meetings={len(forced_ts_meetings)}, forced_single_pair_meetings={len(forced_pair_meetings)}",
            f"- locked_timeslot_meetings={len(locked_ts_meetings)}, locked_room_meetings={len(locked_room_meetings)}",
            f"- HC7/HC8 theoretical weekly capacity (no 3 consecutive)={hc7_capacity_week}",
            f"- HC9 theoretical weekly lab capacity (no consecutive labs)={hc9_lab_capacity_week}",
        ]

        if lab_meetings and lab_2slot_block_capacity_total and lab_meetings > lab_2slot_block_capacity_total:
            lines.append(
                f"Necessary infeasibility (lab room capacity, lab=2-slot): lab_meetings={lab_meetings} > lab_2slot_block_capacity_total={lab_2slot_block_capacity_total}"
            )

        if chains_debug:
            lines.append("Timeslot chains by day (for consecutive constraints):")
            lines += chains_debug[: min(len(chains_debug), limit)]

        lines += _top_conflicts(prof_forced, "Potential hard conflicts: professor forced-timeslot collisions")
        lines += _top_conflicts(sect_forced, "Potential hard conflicts: section forced-timeslot collisions")
        lines += _top_conflicts(room_forced, "Potential hard conflicts: room forced (room,timeslot) collisions")

        lines += _top_over_capacity(
            [(f"professor_id={pid}", cnt, hc7_capacity_week) for pid, cnt in prof_meeting_counts.items()],
            "Necessary infeasibility: professor meetings exceed HC7/HC8 capacity",
        )
        lines += _top_over_capacity(
            [(f"section_id={sid}", cnt, hc7_capacity_week) for sid, cnt in section_meeting_counts.items()],
            "Necessary infeasibility: section meetings exceed HC7/HC8 capacity",
        )
        lines += _top_over_capacity(
            [(f"professor_id={pid}", cnt, hc7_capacity_week) for pid, cnt in prof_required_slots.items()],
            "Necessary infeasibility: professor minimum required occupied slots (lecture=1, lab=2) exceed HC7/HC8 capacity",
        )
        lines += _top_over_capacity(
            [(f"section_id={sid}", cnt, hc7_capacity_week) for sid, cnt in section_required_slots.items()],
            "Necessary infeasibility: section minimum required occupied slots (lecture=1, lab=2) exceed HC7/HC8 capacity",
        )
        lines += _top_over_capacity(
            [(f"professor_id={pid}", cnt, hc9_lab_capacity_week) for pid, cnt in prof_lab_counts.items()],
            "Necessary infeasibility: professor lab meetings exceed HC9 capacity",
        )
        lines += _top_over_capacity(
            [(f"section_id={sid}", cnt, hc9_lab_capacity_week) for sid, cnt in section_lab_counts.items()],
            "Necessary infeasibility: section lab meetings exceed HC9 capacity",
        )

        scarcity_lines = []
        for pid, m_cnt, ts_cnt in [x for x in scarce_profs if x[1] > 1][:limit]:
            if ts_cnt == 0:
                continue
            if m_cnt > ts_cnt:
                scarcity_lines.append(
                    f"- professor_id={pid}: meetings={m_cnt} > unique_timeslots_available={ts_cnt} (necessary infeasibility condition)"
                )
        if scarcity_lines:
            lines.append("Scarcity warnings: professors with fewer unique timeslots than meetings")
            lines += scarcity_lines

        return "\n".join(lines)

    for mk in meeting_keys:
        off_id, meeting_type = mk
        off = offering_by_id.get(off_id)
        if not off or not off.course:
            continue

        prof_id = meeting_professor[mk]
        required_hours = meeting_required_hours.get(mk, 0.0)
        _ = required_hours
        expected_students = int(getattr(off, "expected_student_count", 0) or 0)

        locked_room_id = None
        locked_timeslot_id = None
        if meeting_type == "lecture":
            locked_room_id = getattr(off, "locked_lecture_room_id", None)
            locked_timeslot_id = getattr(off, "locked_lecture_timeslot_id", None)
        elif meeting_type == "lab":
            locked_room_id = getattr(off, "locked_lab_room_id", None)
            locked_timeslot_id = getattr(off, "locked_lab_timeslot_id", None)

        meeting_locked_room[mk] = int(locked_room_id) if locked_room_id else None
        meeting_locked_timeslot[mk] = int(locked_timeslot_id) if locked_timeslot_id else None

        ts_rows = course_ts_map.get((off.course_id, meeting_type), [])
        required_ids: set[int] = set()
        allowed_ids: set[int] = set()
        if not ts_rows:
            allowed_ts_ids = {t.timeslot_id for t in timeslots}
            allowed_ids = set(allowed_ts_ids)
        else:
            required_ids = {int(r.timeslot_id) for r in ts_rows if bool(r.is_required)}
            allowed_ids = {int(r.timeslot_id) for r in ts_rows}
            allowed_ts_ids = required_ids if required_ids else allowed_ids

        fixed_allowed = fixed_map.get(prof_id)
        if fixed_allowed:
            before_fixed = set(allowed_ts_ids)
            allowed_ts_ids = allowed_ts_ids.intersection(fixed_allowed)
            if not allowed_ts_ids:
                allowed_ts_ids = before_fixed

        if locked_timeslot_id:
            allowed_ts_ids = allowed_ts_ids.intersection({int(locked_timeslot_id)})

        room_candidates: list[models.Room] = []
        for room in rooms:
            if locked_room_id and room.room_id != int(locked_room_id):
                continue
            if meeting_type == "lab" and not room.is_lab:
                continue
            if expected_students and room.capacity < expected_students:
                continue
            room_candidates.append(room)

        if not room_candidates:
            max_lecture_cap = max((int(r.capacity or 0) for r in rooms if not bool(r.is_lab)), default=0)
            max_lab_cap = max((int(r.capacity or 0) for r in rooms if bool(r.is_lab)), default=0)
            max_cap = max_lab_cap if meeting_type == "lab" else max_lecture_cap
            solver_run.status = "failed"
            solver_run.error_message = (
                f"No compatible rooms for {_fmt_meeting_name(off, meeting_type)}.\n"
                f"Details: expected_students={expected_students}, requires_lab_room={meeting_type == 'lab'}, max_compatible_room_capacity={max_cap}."
            )
            db.commit()
            db.refresh(solver_run)
            return solver_run

        pairs: list[tuple[int, int]] = []
        total_timeslots = len(timeslots)
        allowed_count = len(allowed_ts_ids)
        forbidden_within_allowed = sum(1 for ts_id in allowed_ts_ids if (prof_id, ts_id) in forbidden_set)
        fixed_allowed = fixed_map.get(prof_id)
        fixed_count = len(fixed_allowed) if fixed_allowed else 0
        locked_ts_part = f", locked_timeslot_id={int(locked_timeslot_id)}" if locked_timeslot_id else ""
        for room in room_candidates:
            for ts in timeslots:
                if ts.timeslot_id not in allowed_ts_ids:
                    continue
                if (prof_id, ts.timeslot_id) in forbidden_set:
                    continue
                pairs.append((room.room_id, ts.timeslot_id))

                preferred = preferred_map.get(prof_id)
                if preferred and ts.timeslot_id not in preferred:
                    penalty_nonpreferred[(off_id, meeting_type, room.room_id, ts.timeslot_id)] = 10

                if room.custodian_id and room.custodian:
                    if ts.start_time < room.custodian.work_start_time or ts.end_time > room.custodian.work_end_time:
                        penalty_custodian[(off_id, meeting_type, room.room_id, ts.timeslot_id)] = 10

        if not pairs and required_ids and allowed_ids:
            pairs = []
            for room in room_candidates:
                for ts in timeslots:
                    if ts.timeslot_id not in allowed_ids:
                        continue
                    if (prof_id, ts.timeslot_id) in forbidden_set:
                        continue
                    pairs.append((room.room_id, ts.timeslot_id))

                    preferred = preferred_map.get(prof_id)
                    if preferred and ts.timeslot_id not in preferred:
                        penalty_nonpreferred[(off_id, meeting_type, room.room_id, ts.timeslot_id)] = 10

                    if room.custodian_id and room.custodian:
                        if ts.start_time < room.custodian.work_start_time or ts.end_time > room.custodian.work_end_time:
                            penalty_custodian[(off_id, meeting_type, room.room_id, ts.timeslot_id)] = 10

        if not pairs:
            solver_run.status = "failed"
            solver_run.error_message = (
                f"No feasible (room, timeslot) options for {_fmt_meeting_name(off, meeting_type)} after applying hard constraints.\n"
                f"Details: rooms={len(room_candidates)}, timeslots_total={total_timeslots}, timeslots_allowed_by_course={allowed_count}, "
                f"prof_fixed_timeslots={fixed_count}, forbidden_timeslots_within_allowed={forbidden_within_allowed}{locked_ts_part}."
            )
            db.commit()
            db.refresh(solver_run)
            return solver_run

        candidates[mk] = pairs

    model = lp.LpProblem("Scheduling_DB_LP", sense=lp.LpMinimize)
    x: dict[tuple[int, str, int, int], lp.LpVariable] = {}

    y: dict[tuple[int, str, int, int, int], lp.LpVariable] = {}
    y_pattern: dict[tuple[int, str, int, int, int], str] = {}

    z: dict[tuple[int, str, int, int, int], lp.LpVariable] = {}

    meeting_x_vars: dict[tuple[int, str], list[lp.LpVariable]] = {}
    meeting_y_vars: dict[tuple[int, str], list[lp.LpVariable]] = {}
    meeting_z_vars: dict[tuple[int, str], list[lp.LpVariable]] = {}

    x_by_room_ts: dict[tuple[int, int], list[lp.LpVariable]] = {}
    y_by_room_ts: dict[tuple[int, int], list[lp.LpVariable]] = {}
    z_by_room_ts: dict[tuple[int, int], list[lp.LpVariable]] = {}
    x_by_prof_ts: dict[tuple[int, int], list[lp.LpVariable]] = {}
    y_by_prof_ts: dict[tuple[int, int], list[lp.LpVariable]] = {}
    z_by_prof_ts: dict[tuple[int, int], list[lp.LpVariable]] = {}
    x_by_section_ts: dict[tuple[str, int], list[lp.LpVariable]] = {}
    y_by_section_ts: dict[tuple[str, int], list[lp.LpVariable]] = {}
    z_by_section_ts: dict[tuple[str, int], list[lp.LpVariable]] = {}

    x_lab_by_prof_ts: dict[tuple[int, int], list[lp.LpVariable]] = {}
    y_lab_by_prof_ts: dict[tuple[int, int], list[lp.LpVariable]] = {}
    z_lab_by_prof_ts: dict[tuple[int, int], list[lp.LpVariable]] = {}
    x_lab_by_section_ts: dict[tuple[str, int], list[lp.LpVariable]] = {}
    y_lab_by_section_ts: dict[tuple[str, int], list[lp.LpVariable]] = {}
    z_lab_by_section_ts: dict[tuple[str, int], list[lp.LpVariable]] = {}

    base_slot_hours = float(getattr(timeslots[0], "duration_hours", 0) or 1.5) if timeslots else 1.5

    meeting_needs_consecutive_double: dict[tuple[int, str], bool] = {}
    for mk in meeting_keys:
        if mk[1] != "lab":
            meeting_needs_consecutive_double[mk] = False
            continue

        off = offering_by_id.get(int(mk[0]))
        lab_hours = 0.0
        try:
            if off and off.course and getattr(off.course, "lab_hours", None) is not None:
                lab_hours = float(off.course.lab_hours or 0)
        except Exception:
            lab_hours = 0.0

        meeting_needs_consecutive_double[mk] = bool(lab_hours >= (2.0 * float(base_slot_hours) - 1e-6))

    adjacent_next: dict[int, int] = {int(a): int(b) for a, b in adjacent_pairs}

    def _dedupe_vars(vars_list: list[lp.LpVariable]) -> list[lp.LpVariable]:
        return list(dict.fromkeys(vars_list))

    pair_candidates: dict[tuple[int, str], list[tuple[int, int, int, str]]] = {}
    for mk, pairs in candidates.items():
        if mk[1] != "lecture":
            continue
        pair_set = set(pairs)
        for room_id, ts1_id in pairs:
            ts1 = timeslot_by_id.get(int(ts1_id))
            if not ts1:
                continue
            start_day = str(ts1.day_of_week)
            other_day = pair_start_to_other_day.get(start_day)
            if not other_day:
                continue
            ts2_id = timeslot_key_to_id.get((other_day, ts1.start_time, ts1.end_time))
            if not ts2_id:
                continue
            if (int(room_id), int(ts2_id)) not in pair_set:
                continue
            pattern = pair_pattern_by_start_day[start_day]
            pair_candidates.setdefault(mk, []).append((int(room_id), int(ts1_id), int(ts2_id), pattern))

    for (off_id, mtype), pairs in candidates.items():
        mk = (off_id, mtype)
        prof_id = int(meeting_professor.get(mk) or 0)
        section_id = str(meeting_section.get(mk) or "")
        if meeting_needs_consecutive_double.get(mk, False):
            continue
        for room_id, timeslot_id in pairs:
            key = (off_id, mtype, room_id, timeslot_id)
            var = lp.LpVariable(f"x_{off_id}_{mtype}_{room_id}_{timeslot_id}", cat=lp.LpBinary)
            x[key] = var
            meeting_x_vars.setdefault(mk, []).append(var)
            x_by_room_ts.setdefault((int(room_id), int(timeslot_id)), []).append(var)
            if prof_id:
                x_by_prof_ts.setdefault((prof_id, int(timeslot_id)), []).append(var)
            if section_id:
                x_by_section_ts.setdefault((section_id, int(timeslot_id)), []).append(var)
            if mtype == "lab":
                if prof_id:
                    x_lab_by_prof_ts.setdefault((prof_id, int(timeslot_id)), []).append(var)
                if section_id:
                    x_lab_by_section_ts.setdefault((section_id, int(timeslot_id)), []).append(var)

    for mk, pcands in pair_candidates.items():
        off_id, mtype = mk
        prof_id = int(meeting_professor.get(mk) or 0)
        section_id = str(meeting_section.get(mk) or "")
        for room_id, ts1_id, ts2_id, pattern in pcands:
            key = (off_id, mtype, int(room_id), int(ts1_id), int(ts2_id))
            var = lp.LpVariable(f"y_{off_id}_{mtype}_{room_id}_{ts1_id}_{ts2_id}", cat=lp.LpBinary)
            y[key] = var
            y_pattern[key] = str(pattern)
            meeting_y_vars.setdefault(mk, []).append(var)
            y_by_room_ts.setdefault((int(room_id), int(ts1_id)), []).append(var)
            y_by_room_ts.setdefault((int(room_id), int(ts2_id)), []).append(var)
            if prof_id:
                y_by_prof_ts.setdefault((prof_id, int(ts1_id)), []).append(var)
                y_by_prof_ts.setdefault((prof_id, int(ts2_id)), []).append(var)
            if section_id:
                y_by_section_ts.setdefault((section_id, int(ts1_id)), []).append(var)
                y_by_section_ts.setdefault((section_id, int(ts2_id)), []).append(var)

    for mk in meeting_keys:
        if not meeting_needs_consecutive_double.get(mk, False):
            continue
        off_id, mtype = mk
        off = offering_by_id.get(int(off_id))
        if not off:
            continue
        prof_id = int(meeting_professor.get(mk) or 0)
        section_id = str(meeting_section.get(mk) or "")
        allowed_pairs = candidates.get(mk, []) or []
        allowed_set = {(int(rid), int(tid)) for rid, tid in allowed_pairs}

        for room_id, ts1_id in list(allowed_set):
            ts2_id = adjacent_next.get(int(ts1_id))
            if not ts2_id:
                continue
            if (int(room_id), int(ts2_id)) not in allowed_set:
                continue
            if prof_id and ((prof_id, int(ts2_id)) in forbidden_set):
                continue
            key = (int(off_id), str(mtype), int(room_id), int(ts1_id), int(ts2_id))
            var = lp.LpVariable(f"z_{off_id}_{mtype}_{room_id}_{ts1_id}_{ts2_id}", cat=lp.LpBinary)
            z[key] = var
            meeting_z_vars.setdefault(mk, []).append(var)
            z_by_room_ts.setdefault((int(room_id), int(ts1_id)), []).append(var)
            z_by_room_ts.setdefault((int(room_id), int(ts2_id)), []).append(var)
            if prof_id:
                z_by_prof_ts.setdefault((prof_id, int(ts1_id)), []).append(var)
                z_by_prof_ts.setdefault((prof_id, int(ts2_id)), []).append(var)
            if section_id:
                z_by_section_ts.setdefault((section_id, int(ts1_id)), []).append(var)
                z_by_section_ts.setdefault((section_id, int(ts2_id)), []).append(var)
            if mtype == "lab":
                if prof_id:
                    z_lab_by_prof_ts.setdefault((prof_id, int(ts1_id)), []).append(var)
                    z_lab_by_prof_ts.setdefault((prof_id, int(ts2_id)), []).append(var)
                if section_id:
                    z_lab_by_section_ts.setdefault((section_id, int(ts1_id)), []).append(var)
                    z_lab_by_section_ts.setdefault((section_id, int(ts2_id)), []).append(var)

    for mk in meeting_keys:
        vars_for_meeting = (meeting_x_vars.get(mk, []) or []) + (meeting_y_vars.get(mk, []) or []) + (meeting_z_vars.get(mk, []) or [])
        if not vars_for_meeting:
            solver_run.status = "failed"
            solver_run.error_message = f"No feasible assignment variables were generated for meeting {mk}."
            db.commit()
            db.refresh(solver_run)
            return solver_run
        model += lp.lpSum(vars_for_meeting) == 1

    for room in rooms:
        rid = int(room.room_id)
        for ts in timeslots:
            tid = int(ts.timeslot_id)
            vars_for_room_ts = (x_by_room_ts.get((rid, tid), []) or []) + (y_by_room_ts.get((rid, tid), []) or []) + (z_by_room_ts.get((rid, tid), []) or [])
            if vars_for_room_ts:
                model += lp.lpSum(vars_for_room_ts) <= 1
        for t1_id, t2_id in overlap_pairs:
            vars_for_room_overlap = (x_by_room_ts.get((rid, int(t1_id)), []) or []) + (x_by_room_ts.get((rid, int(t2_id)), []) or [])
            vars_for_room_overlap += (y_by_room_ts.get((rid, int(t1_id)), []) or []) + (y_by_room_ts.get((rid, int(t2_id)), []) or [])
            vars_for_room_overlap += (z_by_room_ts.get((rid, int(t1_id)), []) or []) + (z_by_room_ts.get((rid, int(t2_id)), []) or [])
            vars_for_room_overlap = _dedupe_vars(vars_for_room_overlap)
            if vars_for_room_overlap:
                model += lp.lpSum(vars_for_room_overlap) <= 1

    prof_ids = {int(pid) for pid in meeting_professor.values() if pid is not None}
    for prof_id in prof_ids:
        for ts in timeslots:
            tid = int(ts.timeslot_id)
            vars_for_prof_ts = (x_by_prof_ts.get((prof_id, tid), []) or []) + (y_by_prof_ts.get((prof_id, tid), []) or []) + (z_by_prof_ts.get((prof_id, tid), []) or [])
            if vars_for_prof_ts:
                model += lp.lpSum(vars_for_prof_ts) <= 1
        for t1_id, t2_id in overlap_pairs:
            vars_for_prof_overlap = (x_by_prof_ts.get((prof_id, int(t1_id)), []) or []) + (x_by_prof_ts.get((prof_id, int(t2_id)), []) or [])
            vars_for_prof_overlap += (y_by_prof_ts.get((prof_id, int(t1_id)), []) or []) + (y_by_prof_ts.get((prof_id, int(t2_id)), []) or [])
            vars_for_prof_overlap += (z_by_prof_ts.get((prof_id, int(t1_id)), []) or []) + (z_by_prof_ts.get((prof_id, int(t2_id)), []) or [])
            vars_for_prof_overlap = _dedupe_vars(vars_for_prof_overlap)
            if vars_for_prof_overlap:
                model += lp.lpSum(vars_for_prof_overlap) <= 1

    sections = {str(s) for s in meeting_section.values() if str(s).strip()}
    for section_id in sections:
        sid = str(section_id)
        for ts in timeslots:
            tid = int(ts.timeslot_id)
            vars_for_section_ts = (x_by_section_ts.get((sid, tid), []) or [])
            vars_for_section_ts += (y_by_section_ts.get((sid, tid), []) or [])
            vars_for_section_ts += (z_by_section_ts.get((sid, tid), []) or [])
            if vars_for_section_ts:
                model += lp.lpSum(vars_for_section_ts) <= 1
        for t1_id, t2_id in overlap_pairs:
            vars_for_section_overlap = (x_by_section_ts.get((sid, int(t1_id)), []) or []) + (x_by_section_ts.get((sid, int(t2_id)), []) or [])
            vars_for_section_overlap += (y_by_section_ts.get((sid, int(t1_id)), []) or []) + (y_by_section_ts.get((sid, int(t2_id)), []) or [])
            vars_for_section_overlap += (z_by_section_ts.get((sid, int(t1_id)), []) or []) + (z_by_section_ts.get((sid, int(t2_id)), []) or [])
            vars_for_section_overlap = _dedupe_vars(vars_for_section_overlap)
            if vars_for_section_overlap:
                model += lp.lpSum(vars_for_section_overlap) <= 1

    for prof_id in prof_ids:
        for t1_id, t2_id, t3_id in triplets:
            vars_for_prof_triplet = (x_by_prof_ts.get((prof_id, int(t1_id)), []) or [])
            vars_for_prof_triplet += (x_by_prof_ts.get((prof_id, int(t2_id)), []) or [])
            vars_for_prof_triplet += (x_by_prof_ts.get((prof_id, int(t3_id)), []) or [])
            vars_for_prof_triplet += (y_by_prof_ts.get((prof_id, int(t1_id)), []) or [])
            vars_for_prof_triplet += (y_by_prof_ts.get((prof_id, int(t2_id)), []) or [])
            vars_for_prof_triplet += (y_by_prof_ts.get((prof_id, int(t3_id)), []) or [])
            vars_for_prof_triplet += (z_by_prof_ts.get((prof_id, int(t1_id)), []) or [])
            vars_for_prof_triplet += (z_by_prof_ts.get((prof_id, int(t2_id)), []) or [])
            vars_for_prof_triplet += (z_by_prof_ts.get((prof_id, int(t3_id)), []) or [])
            if vars_for_prof_triplet:
                model += lp.lpSum(vars_for_prof_triplet) <= 2

    for section_id in sections:
        for t1_id, t2_id, t3_id in triplets:
            sid = str(section_id)
            vars_for_section_triplet = (x_by_section_ts.get((sid, int(t1_id)), []) or [])
            vars_for_section_triplet += (x_by_section_ts.get((sid, int(t2_id)), []) or [])
            vars_for_section_triplet += (x_by_section_ts.get((sid, int(t3_id)), []) or [])
            vars_for_section_triplet += (y_by_section_ts.get((sid, int(t1_id)), []) or [])
            vars_for_section_triplet += (y_by_section_ts.get((sid, int(t2_id)), []) or [])
            vars_for_section_triplet += (y_by_section_ts.get((sid, int(t3_id)), []) or [])
            vars_for_section_triplet += (z_by_section_ts.get((sid, int(t1_id)), []) or [])
            vars_for_section_triplet += (z_by_section_ts.get((sid, int(t2_id)), []) or [])
            vars_for_section_triplet += (z_by_section_ts.get((sid, int(t3_id)), []) or [])
            if vars_for_section_triplet:
                model += lp.lpSum(vars_for_section_triplet) <= 2

    for prof_id in prof_ids:
        for t1_id, t2_id in adjacent_pairs:
            vars_for_lab_pair = (x_lab_by_prof_ts.get((prof_id, int(t1_id)), []) or [])
            vars_for_lab_pair += (x_lab_by_prof_ts.get((prof_id, int(t2_id)), []) or [])
            vars_for_lab_pair += (y_lab_by_prof_ts.get((prof_id, int(t1_id)), []) or [])
            vars_for_lab_pair += (y_lab_by_prof_ts.get((prof_id, int(t2_id)), []) or [])
            vars_for_lab_pair += (z_lab_by_prof_ts.get((prof_id, int(t1_id)), []) or [])
            vars_for_lab_pair += (z_lab_by_prof_ts.get((prof_id, int(t2_id)), []) or [])
            vars_for_lab_pair = _dedupe_vars(vars_for_lab_pair)
            if vars_for_lab_pair:
                model += lp.lpSum(vars_for_lab_pair) <= 1

    for section_id in sections:
        for t1_id, t2_id in adjacent_pairs:
            sid = str(section_id)
            vars_for_lab_pair = (x_lab_by_section_ts.get((sid, int(t1_id)), []) or [])
            vars_for_lab_pair += (x_lab_by_section_ts.get((sid, int(t2_id)), []) or [])
            vars_for_lab_pair += (y_lab_by_section_ts.get((sid, int(t1_id)), []) or [])
            vars_for_lab_pair += (y_lab_by_section_ts.get((sid, int(t2_id)), []) or [])
            vars_for_lab_pair += (z_lab_by_section_ts.get((sid, int(t1_id)), []) or [])
            vars_for_lab_pair += (z_lab_by_section_ts.get((sid, int(t2_id)), []) or [])
            vars_for_lab_pair = _dedupe_vars(vars_for_lab_pair)
            if vars_for_lab_pair:
                model += lp.lpSum(vars_for_lab_pair) <= 1

    soft_terms: list = []
    for key, var in x.items():
        soft_terms.append(int(penalty_nonpreferred.get(key, 0)) * var)
        soft_terms.append(int(penalty_custodian.get(key, 0)) * var)

    for (off_id, mtype, room_id, ts1_id, ts2_id), var in y.items():
        k1 = (off_id, mtype, room_id, ts1_id)
        k2 = (off_id, mtype, room_id, ts2_id)
        soft_terms.append(int(penalty_nonpreferred.get(k1, 0) + penalty_nonpreferred.get(k2, 0)) * var)
        soft_terms.append(int(penalty_custodian.get(k1, 0) + penalty_custodian.get(k2, 0)) * var)

    PAIRING_STANDALONE_PENALTY = 2
    for mk, pcands in pair_candidates.items():
        off_id, mtype = mk
        if mtype != "lecture":
            continue
        if not pcands:
            continue
        for var in meeting_x_vars.get(mk, []) or []:
            soft_terms.append(int(PAIRING_STANDALONE_PENALTY) * var)

    model += lp.lpSum(soft_terms) if soft_terms else 0

    try:
        solver = lp.PULP_CBC_CMD(msg=False, timeLimit=float(time_limit_seconds))
        status = model.solve(solver)
    except Exception as e:
        solver_run.status = "failed"
        solver_run.error_message = f"LP solve failed to run: {e}"
        db.commit()
        db.refresh(solver_run)
        return solver_run

    if lp.LpStatus[status] not in ("Optimal", "Feasible"):
        solver_run.status = "failed"
        solver_run.error_message = (
            f"No feasible schedule found (status={lp.LpStatus[status]}).\n"
            "All meetings had at least one option, so infeasibility is caused by global conflicts "
            "(e.g., room/professor overlap constraints and consecutive-class constraints).\n"
            + _constrained_meetings_summary(limit=10)
            + "\n\n"
            + _diagnose_infeasibility(limit=10)
        )
        db.commit()
        db.refresh(solver_run)
        return solver_run

    try:
        offering_by_id = {o.offering_id: o for o in offerings}
        created = []
        for (off_id, mtype, room_id, timeslot_id), var in x.items():
            if var.value() == 1:
                ts = next((t for t in timeslots if t.timeslot_id == timeslot_id), None)
                if not ts:
                    continue
                off_obj = offering_by_id.get(off_id)
                schedule = models.GeneratedSchedule(
                    offering_id=off_id,
                    room_id=room_id,
                    day_of_week=ts.day_of_week,
                    start_time=ts.start_time,
                    end_time=ts.end_time,
                    timeslot_id=ts.timeslot_id,
                    meeting_type=mtype,
                    meeting_pattern=(
                        getattr(off_obj, "lecture_pattern", None)
                        if (off_obj is not None and mtype == "lecture")
                        else getattr(off_obj, "lab_pattern", None)
                        if (off_obj is not None and mtype == "lab")
                        else None
                    ),
                    meeting_instance=1,
                    schedule_source="automated",
                    solver_run_id=solver_run.solver_run_id,
                )
                db.add(schedule)
                created.append(schedule)

        for (off_id, mtype, room_id, ts1_id, ts2_id), var in y.items():
            if var.value() == 1:
                ts1 = timeslot_by_id.get(int(ts1_id))
                ts2 = timeslot_by_id.get(int(ts2_id))
                if not ts1 or not ts2:
                    continue
                pattern = y_pattern.get((off_id, mtype, room_id, ts1_id, ts2_id))
                off_obj = offering_by_id.get(off_id)

                schedule1 = models.GeneratedSchedule(
                    offering_id=off_id,
                    room_id=room_id,
                    day_of_week=ts1.day_of_week,
                    start_time=ts1.start_time,
                    end_time=ts1.end_time,
                    timeslot_id=ts1.timeslot_id,
                    meeting_type=mtype,
                    meeting_pattern=pattern,
                    meeting_instance=1,
                    schedule_source="automated",
                    solver_run_id=solver_run.solver_run_id,
                )
                schedule2 = models.GeneratedSchedule(
                    offering_id=off_id,
                    room_id=room_id,
                    day_of_week=ts2.day_of_week,
                    start_time=ts2.start_time,
                    end_time=ts2.end_time,
                    timeslot_id=ts2.timeslot_id,
                    meeting_type=mtype,
                    meeting_pattern=pattern,
                    meeting_instance=2,
                    schedule_source="automated",
                    solver_run_id=solver_run.solver_run_id,
                )

                _ = off_obj

                db.add(schedule1)
                db.add(schedule2)
                created.append(schedule1)
                created.append(schedule2)

        for (off_id, mtype, room_id, ts1_id, ts2_id), var in z.items():
            if var.value() == 1:
                ts1 = timeslot_by_id.get(int(ts1_id))
                ts2 = timeslot_by_id.get(int(ts2_id))
                if not ts1 or not ts2:
                    continue
                schedule = models.GeneratedSchedule(
                    offering_id=off_id,
                    room_id=room_id,
                    day_of_week=ts1.day_of_week,
                    start_time=ts1.start_time,
                    end_time=ts2.end_time,
                    timeslot_id=ts1.timeslot_id,
                    meeting_type=mtype,
                    meeting_pattern=(
                        getattr(offering_by_id.get(off_id), "lab_pattern", None)
                        if mtype == "lab"
                        else getattr(offering_by_id.get(off_id), "lecture_pattern", None)
                    ),
                    meeting_instance=1,
                    schedule_source="automated",
                    solver_run_id=solver_run.solver_run_id,
                )
                db.add(schedule)
                created.append(schedule)

        db.commit()

        validator = ScheduleValidator(db)
        total_violations = 0
        total_penalty = 0

        for sched in created:
            val = validator.validate_schedule_entry(
                sched.offering_id,
                sched.room_id,
                sched.day_of_week,
                sched.start_time,
                sched.end_time,
                sched.timeslot_id,
                sched.meeting_type,
                solver_run_id=solver_run.solver_run_id,
                exclude_schedule_id=sched.schedule_id,
            )
            for v in val.get("violations", []):
                rule_code = v.get("rule_code") if isinstance(v, dict) else None
                message = v.get("message") if isinstance(v, dict) else str(v)
                if not rule_code:
                    continue
                rule = db.query(models.ViolationRule).filter(models.ViolationRule.rule_code == rule_code).first()
                if not rule:
                    continue
                db.add(models.ScheduleViolation(schedule_id=sched.schedule_id, rule_id=rule.rule_id, violation_details=message))
                total_violations += 1
                total_penalty += int(rule.penalty_points or 0)

            for w in val.get("warnings", []):
                rule_code = w.get("rule_code") if isinstance(w, dict) else None
                message = w.get("message") if isinstance(w, dict) else str(w)
                if not rule_code:
                    continue
                rule = db.query(models.ViolationRule).filter(models.ViolationRule.rule_code == rule_code).first()
                if not rule:
                    continue
                db.add(models.ScheduleViolation(schedule_id=sched.schedule_id, rule_id=rule.rule_id, violation_details=message))
                total_violations += 1
                total_penalty += int(rule.penalty_points or 0)

        run_level = validator.validate_run_constraints(solver_run.solver_run_id)
        for rec in run_level:
            schedule_id = int(rec.get("schedule_id"))
            rule_code = str(rec.get("rule_code"))
            message = str(rec.get("message"))
            rule = db.query(models.ViolationRule).filter(models.ViolationRule.rule_code == rule_code).first()
            if not rule:
                continue
            db.add(models.ScheduleViolation(schedule_id=schedule_id, rule_id=rule.rule_id, violation_details=message))
            total_violations += 1
            total_penalty += int(rule.penalty_points or 0)

        db.commit()

        hard_count = (
            db.query(models.ScheduleViolation)
            .join(models.ViolationRule, models.ScheduleViolation.rule_id == models.ViolationRule.rule_id)
            .join(models.GeneratedSchedule, models.ScheduleViolation.schedule_id == models.GeneratedSchedule.schedule_id)
            .filter(
                models.GeneratedSchedule.solver_run_id == solver_run.solver_run_id,
                models.ViolationRule.constraint_type == "hard",
            )
            .count()
        )

        duration = _time.time() - start
        solver_run.solver_time_seconds = round(duration, 2)
        solver_run.total_violations = total_violations
        solver_run.total_penalty_points = total_penalty

        if hard_count > 0:
            hard_summary = _summarize_hard_violations_for_run(db, solver_run.solver_run_id)
            db.query(models.GeneratedSchedule).filter(models.GeneratedSchedule.solver_run_id == solver_run.solver_run_id).delete(synchronize_session=False)
            solver_run.status = "failed"
            solver_run.error_message = (
                f"Invalid schedule: {hard_count} hard constraint violation(s) detected. Schedules were discarded."
                + ("\n" + hard_summary if hard_summary else "")
            )
            db.commit()
            db.refresh(solver_run)
            return solver_run

        solver_run.status = "completed"
        db.commit()
        db.refresh(solver_run)
        return solver_run
    except Exception as e:
        try:
            db.rollback()
        except Exception:
            pass
        solver_run.status = "failed"
        solver_run.error_message = f"Failed to persist LP schedules: {e}"
        db.commit()
        db.refresh(solver_run)
        return solver_run
