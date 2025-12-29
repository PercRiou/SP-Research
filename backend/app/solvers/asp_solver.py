"""ASP (clingo) scheduling solver implementation.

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


def run_asp_solver_from_db(
    db: Session,
    *,
    academic_year: int,
    semester: int,
    solver_run: models.SolverRun,
    time_limit_seconds: int = 60,
) -> models.SolverRun:
    import time as _time
    import shutil as _shutil

    start = _time.time()

    def _abort_if_cancelled() -> bool:
        try:
            fresh = db.query(models.SolverRun.status).filter(models.SolverRun.solver_run_id == solver_run.solver_run_id).first()
            if not fresh:
                return False
            if fresh[0] != "running":
                return True
        except Exception:
            return False
        return False

    # Prefer the clingo CLI. Do not require Python bindings.
    # (In some environments the clingo binary exists without the `clingo` Python module.)
    clingo_exe = _shutil.which("clingo")

    if _abort_if_cancelled():
        return solver_run

    offerings = _query_offerings_for_term(db, academic_year=academic_year, semester=semester)
    created_sections = _auto_fix_expected_and_split_oversize_offerings(db, offerings=offerings)
    if created_sections:
        offerings = _query_offerings_for_term(db, academic_year=academic_year, semester=semester)
    if not offerings:
        solver_run.status = "failed"
        solver_run.error_message = "No course offerings found for this academic year/semester"
        db.commit()
        db.refresh(solver_run)
        return solver_run

    if _abort_if_cancelled():
        return solver_run

    rooms = db.query(models.Room).all()
    timeslots = db.query(models.Timeslot).filter(models.Timeslot.is_blocked == False).all()  # noqa: E712
    if not rooms or not timeslots:
        solver_run.status = "failed"
        solver_run.error_message = "Missing rooms or available timeslots to schedule."
        db.commit()
        db.refresh(solver_run)
        return solver_run

    if _abort_if_cancelled():
        return solver_run

    overlap_pairs = _build_overlapping_timeslot_pairs(timeslots)
    adjacent_pairs = _build_adjacent_timeslot_pairs(timeslots)
    triplets = _build_consecutive_triplets(timeslots)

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

    section_to_key: dict[str, int] = {}
    next_section_key = 1

    facts: list[str] = []
    meeting_keys: list[tuple[int, str]] = []

    base_slot_hours = float(getattr(timeslots[0], "duration_hours", 0) or 1.5) if timeslots else 1.5

    for off in offerings:
        if not off.course:
            continue

        prof_key = int(off.professor_id) if off.professor_id is not None else (1_000_000 + int(off.offering_id))

        students = int(getattr(off, "expected_student_count", 0) or 0)
        section_id = str(getattr(off, "section_id", "") or "").strip().upper()
        if section_id not in section_to_key:
            section_to_key[section_id] = next_section_key
            next_section_key += 1
        section_key = section_to_key[section_id]

        lecture_hours = int(getattr(off.course, "lecture_hours", 0) or 0)
        lab_hours = int(getattr(off.course, "lab_hours", 0) or 0)

        if lecture_hours > 0:
            meeting_keys.append((off.offering_id, "lecture"))
            facts.append(f"meeting({off.offering_id},lecture,{prof_key},{students},{section_key},0).")

            if getattr(off, "locked_lecture_room_id", None):
                facts.append(f"locked_room({off.offering_id},lecture,{int(off.locked_lecture_room_id)}).")
            if getattr(off, "locked_lecture_timeslot_id", None):
                facts.append(f"locked_ts({off.offering_id},lecture,{int(off.locked_lecture_timeslot_id)}).")

        if lab_hours > 0:
            meeting_keys.append((off.offering_id, "lab"))
            facts.append(f"meeting({off.offering_id},lab,{prof_key},{students},{section_key},0).")

            lab_slots = 1
            try:
                lab_slots = 2 if float(lab_hours) >= (2.0 * float(base_slot_hours) - 1e-6) else 1
            except Exception:
                lab_slots = 1
            facts.append(f"lab_slots({off.offering_id},{lab_slots}).")

            if getattr(off, "locked_lab_room_id", None):
                facts.append(f"locked_room({off.offering_id},lab,{int(off.locked_lab_room_id)}).")
            if getattr(off, "locked_lab_timeslot_id", None):
                facts.append(f"locked_ts({off.offering_id},lab,{int(off.locked_lab_timeslot_id)}).")

        if lecture_hours == 0 and lab_hours == 0:
            meeting_keys.append((off.offering_id, "lecture"))
            facts.append(f"meeting({off.offering_id},lecture,{prof_key},{students},{section_key},0).")

            if getattr(off, "locked_lecture_room_id", None):
                facts.append(f"locked_room({off.offering_id},lecture,{int(off.locked_lecture_room_id)}).")
            if getattr(off, "locked_lecture_timeslot_id", None):
                facts.append(f"locked_ts({off.offering_id},lecture,{int(off.locked_lecture_timeslot_id)}).")

        for mtype in ("lecture", "lab"):
            ts_rows = course_ts_map.get((off.course_id, mtype), [])
            if not ts_rows:
                continue
            required_ids = {r.timeslot_id for r in ts_rows if r.is_required}
            allowed_ids = required_ids if required_ids else {r.timeslot_id for r in ts_rows}
            for ts_id in allowed_ids:
                facts.append(f"allowed_ts({off.offering_id},{mtype},{ts_id}).")

    for room in rooms:
        has_cust = 1 if room.custodian_id else 0
        cust_st = 0
        cust_et = 24 * 60
        if room.custodian_id and room.custodian:
            cust_st = int(room.custodian.work_start_time.hour) * 60 + int(room.custodian.work_start_time.minute)
            cust_et = int(room.custodian.work_end_time.hour) * 60 + int(room.custodian.work_end_time.minute)
        facts.append(f"room({room.room_id},{int(room.capacity or 0)},{1 if bool(room.is_lab) else 0},{has_cust},{cust_st},{cust_et}).")

    for ts in timeslots:
        st = int(ts.start_time.hour) * 60 + int(ts.start_time.minute)
        et = int(ts.end_time.hour) * 60 + int(ts.end_time.minute)
        dur = int(round(float(ts.duration_hours) * 60))
        day = str(ts.day_of_week)
        facts.append(f'ts({ts.timeslot_id},"{day}",{st},{et},{dur}).')

    for t1_id, t2_id in overlap_pairs:
        facts.append(f"overlap({t1_id},{t2_id}).")
        facts.append(f"overlap({t2_id},{t1_id}).")

    for t1_id, t2_id in adjacent_pairs:
        facts.append(f"adj({t1_id},{t2_id}).")

    for t1_id, t2_id, t3_id in triplets:
        facts.append(f"triple({t1_id},{t2_id},{t3_id}).")

    for prof_id, ts_id in forbidden_set:
        facts.append(f"forbidden({prof_id},{ts_id}).")

    for prof_id, fixed_ids in fixed_map.items():
        for ts_id in fixed_ids:
            facts.append(f"fixed({prof_id},{ts_id}).")

    for prof_id, prefs in preferred_map.items():
        for ts_id in prefs:
            facts.append(f"pref({prof_id},{ts_id}).")

    if _abort_if_cancelled():
        return solver_run

    all_ts_ids = {ts.timeslot_id for ts in timeslots}
    offering_by_id_pre: dict[int, models.CourseOffering] = {o.offering_id: o for o in offerings}
    zero_option_meetings: list[str] = []

    for off_id, mtype in meeting_keys:
        off = offering_by_id_pre.get(off_id)
        if not off or not off.course:
            continue

        students = int(getattr(off, "expected_student_count", 0) or 0)
        prof_id = off.professor_id

        ts_rows = course_ts_map.get((off.course_id, mtype), [])
        if not ts_rows:
            allowed_ts_ids = set(all_ts_ids)
        else:
            required_ids = {int(r.timeslot_id) for r in ts_rows if bool(r.is_required)}
            allowed_ids = {int(r.timeslot_id) for r in ts_rows}
            allowed_ts_ids = required_ids if required_ids else allowed_ids

        fixed_allowed = fixed_map.get(prof_id) if prof_id is not None else None
        if fixed_allowed:
            allowed_ts_ids = allowed_ts_ids.intersection(fixed_allowed)

        locked_ts = None
        if mtype == "lecture":
            locked_ts = getattr(off, "locked_lecture_timeslot_id", None)
        elif mtype == "lab":
            locked_ts = getattr(off, "locked_lab_timeslot_id", None)
        if locked_ts:
            allowed_ts_ids = allowed_ts_ids.intersection({int(locked_ts)})

        locked_room = None
        if mtype == "lecture":
            locked_room = getattr(off, "locked_lecture_room_id", None)
        elif mtype == "lab":
            locked_room = getattr(off, "locked_lab_room_id", None)

        candidate_rooms = []
        for r in rooms:
            if locked_room and r.room_id != int(locked_room):
                continue
            if mtype == "lab" and not bool(r.is_lab):
                continue
            if students and int(r.capacity or 0) < students:
                continue
            candidate_rooms.append(r)

        feasible_ts_ids = []
        for ts_id in allowed_ts_ids:
            if prof_id is not None and (prof_id, int(ts_id)) in forbidden_set:
                continue
            feasible_ts_ids.append(int(ts_id))

        if not candidate_rooms or not feasible_ts_ids:
            course_code = getattr(off.course, "course_code", None) or f"course_id={off.course_id}"
            section = getattr(off, "section_id", "") or ""
            room_reason = "no valid rooms" if not candidate_rooms else ""
            ts_reason = "no valid timeslots" if not feasible_ts_ids else ""
            reason = " and ".join(filter(None, [room_reason, ts_reason]))
            zero_option_meetings.append(f"- {course_code} [{mtype}] section={section}: {reason}")

    if zero_option_meetings:
        solver_run.status = "failed"
        solver_run.error_message = (
            f"Pre-check failed: {len(zero_option_meetings)} meeting(s) have no feasible options.\n"
            + "\n".join(zero_option_meetings[:20])
            + ("\n..." if len(zero_option_meetings) > 20 else "")
            + "\n\nCheck room capacities, lab room availability, professor availability, and course-timeslot restrictions."
        )
        db.commit()
        db.refresh(solver_run)
        return solver_run

    # Precompute day-pair mappings for lecture pairing to avoid quadratic grounding.
    # Monday<->Wednesday, Tuesday<->Thursday, Friday<->Saturday (directional from the first day).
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
    timeslot_key_to_id: dict[tuple[str, dt_time, dt_time], int] = {
        (str(t.day_of_week), t.start_time, t.end_time): int(t.timeslot_id) for t in timeslots
    }

    all_ts_ids = {int(ts.timeslot_id) for ts in timeslots}
    for (off_id, mtype) in meeting_keys:
        off = offering_by_id_pre.get(off_id)
        if not off or not off.course:
            continue

        students = int(getattr(off, "expected_student_count", 0) or 0)
        prof_id = off.professor_id

        ts_rows = course_ts_map.get((off.course_id, mtype), [])
        if not ts_rows:
            allowed_ts_ids = set(all_ts_ids)
        else:
            required_ids = {int(r.timeslot_id) for r in ts_rows if bool(r.is_required)}
            allowed_ids = {int(r.timeslot_id) for r in ts_rows}
            allowed_ts_ids = required_ids if required_ids else allowed_ids

        fixed_allowed = fixed_map.get(prof_id) if prof_id is not None else None
        if fixed_allowed:
            allowed_ts_ids = allowed_ts_ids.intersection(fixed_allowed)

        locked_ts = None
        if mtype == "lecture":
            locked_ts = getattr(off, "locked_lecture_timeslot_id", None)
        elif mtype == "lab":
            locked_ts = getattr(off, "locked_lab_timeslot_id", None)
        if locked_ts:
            allowed_ts_ids = allowed_ts_ids.intersection({int(locked_ts)})

        feasible_ts_ids: list[int] = []
        for ts_id in allowed_ts_ids:
            if prof_id is not None and (int(prof_id), int(ts_id)) in forbidden_set:
                continue
            feasible_ts_ids.append(int(ts_id))
        feasible_ts_set = set(feasible_ts_ids)
        for ts_id in feasible_ts_ids:
            facts.append(f"cand_time({off_id},{mtype},{int(ts_id)}).")

        # Precompute lecture pairing candidates (directional) to avoid grounding cand_time x cand_time.
        if mtype == "lecture":
            for ts_id in feasible_ts_ids:
                ts = next((t for t in timeslots if int(t.timeslot_id) == int(ts_id)), None)
                if not ts:
                    continue
                start_day = str(ts.day_of_week)
                other_day = pair_start_to_other_day.get(start_day)
                if not other_day:
                    continue
                partner_id = timeslot_key_to_id.get((other_day, ts.start_time, ts.end_time))
                if not partner_id:
                    continue
                if int(partner_id) not in feasible_ts_set:
                    continue
                patt = pair_pattern_by_start_day[start_day]
                facts.append(f'cand_lect_pair({off_id},{int(ts_id)},{int(partner_id)},"{patt}").')

        locked_room = None
        if mtype == "lecture":
            locked_room = getattr(off, "locked_lecture_room_id", None)
        elif mtype == "lab":
            locked_room = getattr(off, "locked_lab_room_id", None)

        for r in rooms:
            if locked_room and int(r.room_id) != int(locked_room):
                continue
            if mtype == "lab" and not bool(r.is_lab):
                continue
            if students and int(r.capacity or 0) < students:
                continue
            facts.append(f"cand_room({off_id},{mtype},{int(r.room_id)}).")

        # Precompute 2-slot lab candidates to avoid quadratic grounding.
        if mtype == "lab":
            try:
                lab_hours = float(getattr(off.course, "lab_hours", 0) or 0)
            except Exception:
                lab_hours = 0.0
            needs_two = bool(lab_hours >= (2.0 * float(base_slot_hours) - 1e-6))
            if needs_two:
                adjacent_next: dict[int, int] = {int(a): int(b) for a, b in adjacent_pairs}
                for t1 in feasible_ts_ids:
                    t2 = adjacent_next.get(int(t1))
                    if not t2:
                        continue
                    if int(t2) not in feasible_ts_set:
                        continue
                    facts.append(f"cand_lab2_time({off_id},{int(t1)},{int(t2)}).")

    # Basic program size stats for diagnostics (especially timeouts).
    cand_time_count = sum(1 for f in facts if f.startswith("cand_time("))
    cand_room_count = sum(1 for f in facts if f.startswith("cand_room("))
    cand_pair_count = sum(1 for f in facts if f.startswith("cand_lect_pair("))
    cand_lab2_count = sum(1 for f in facts if f.startswith("cand_lab2_time("))
    diag_stats = (
        f"meetings={len(meeting_keys)}, rooms={len(rooms)}, timeslots={len(timeslots)}, "
        f"cand_time={cand_time_count}, cand_room={cand_room_count}, cand_lect_pair={cand_pair_count}, "
        f"cand_lab2_time={cand_lab2_count}, overlap_pairs={len(overlap_pairs)}, triplets={len(triplets)}"
    )

    program = "\n".join(
        facts
        + [
            "pair_possible(O) :- cand_lect_pair(O,_,_,_).",
            "1 { choose_room(O,M,R) : cand_room(O,M,R) } 1 :- meeting(O,M,_,_,_,_).",
            "1 { choose_lect_single(O,T) : cand_time(O,lecture,T); choose_lect_pair(O,T1,T2,P) : cand_lect_pair(O,T1,T2,P) } 1 :- meeting(O,lecture,_,_,_,_).",
            "lab_slots(O,1) :- meeting(O,lab,_,_,_,_), not lab_slots(O,_).",
            "has_lab2_time(O) :- cand_lab2_time(O,_,_).",
            "1 { choose_lab2_time(O,T1,T2) : cand_lab2_time(O,T1,T2) } 1 :- meeting(O,lab,_,_,_,_), lab_slots(O,2), has_lab2_time(O).",
            "1 { choose_lab_single(O,T) : cand_time(O,lab,T) } 1 :- meeting(O,lab,_,_,_,_), lab_slots(O,2), not has_lab2_time(O).",
            "1 { choose_lab_single(O,T) : cand_time(O,lab,T) } 1 :- meeting(O,lab,_,_,_,_), lab_slots(O,1).",
            "assign(O,lecture,T,R) :- choose_room(O,lecture,R), choose_lect_single(O,T).",
            "assign(O,lecture,T1,R) :- choose_room(O,lecture,R), choose_lect_pair(O,T1,T2,_).",
            "assign(O,lecture,T2,R) :- choose_room(O,lecture,R), choose_lect_pair(O,T1,T2,_).",
            "assign(O,lab,T,R) :- choose_room(O,lab,R), choose_lab_single(O,T).",
            "assign(O,lab,T1,R) :- choose_room(O,lab,R), choose_lab2_time(O,T1,T2).",
            "assign(O,lab,T2,R) :- choose_room(O,lab,R), choose_lab2_time(O,T1,T2).",

            # Conflicts: room/professor/section overlap constraints
            ":- assign(O1,M1,T,R), assign(O2,M2,T,R), O1 < O2.",
            ":- assign(O,M1,T,R), assign(O,M2,T,R), M1 < M2.",
            ":- assign(O1,M1,T1,R), assign(O2,M2,T2,R), overlap(T1,T2), O1 < O2.",
            ":- assign(O,M1,T1,R), assign(O,M2,T2,R), overlap(T1,T2), M1 < M2.",
            ":- meeting(O1,M1,P,_,_,_), meeting(O2,M2,P,_,_,_), assign(O1,M1,T,_), assign(O2,M2,T,_), O1 < O2.",
            ":- meeting(O,M1,P,_,_,_), meeting(O,M2,P,_,_,_), assign(O,M1,T,_), assign(O,M2,T,_), M1 < M2.",
            ":- meeting(O1,M1,P,_,_,_), meeting(O2,M2,P,_,_,_), assign(O1,M1,T1,_), assign(O2,M2,T2,_), overlap(T1,T2), O1 < O2.",
            ":- meeting(O,M1,P,_,_,_), meeting(O,M2,P,_,_,_), assign(O,M1,T1,_), assign(O,M2,T2,_), overlap(T1,T2), M1 < M2.",
            ":- meeting(O1,M1,_,_,S,_), meeting(O2,M2,_,_,S,_), assign(O1,M1,T,_), assign(O2,M2,T,_), O1 < O2.",
            ":- meeting(O,M1,_,_,S,_), meeting(O,M2,_,_,S,_), assign(O,M1,T,_), assign(O,M2,T,_), M1 < M2.",
            ":- meeting(O1,M1,_,_,S,_), meeting(O2,M2,_,_,S,_), assign(O1,M1,T1,_), assign(O2,M2,T2,_), overlap(T1,T2), O1 < O2.",
            ":- meeting(O,M1,_,_,S,_), meeting(O,M2,_,_,S,_), assign(O,M1,T1,_), assign(O,M2,T2,_), overlap(T1,T2), M1 < M2.",

            # HC7/HC8: no three consecutive classes (aggregate form to reduce grounding blow-up)
            "prof(P) :- meeting(_,_,P,_,_,_).",
            "sect(S) :- meeting(_,_,_,_,S,_).",
            ":- triple(T1,T2,T3), prof(P), 3 { assign(O,M,T1,_) : meeting(O,M,P,_,_,_); assign(O,M,T2,_) : meeting(O,M,P,_,_,_); assign(O,M,T3,_) : meeting(O,M,P,_,_,_) }.",
            ":- triple(T1,T2,T3), sect(S), 3 { assign(O,M,T1,_) : meeting(O,M,_,_,S,_); assign(O,M,T2,_) : meeting(O,M,_,_,S,_); assign(O,M,T3,_) : meeting(O,M,_,_,S,_) }.",

            # HC9: no two consecutive labs (professor + section), excluding adjacency within same lab block
            ":- adj(T1,T2), assign(O1,lab,T1,_), assign(O2,lab,T2,_), meeting(O1,lab,P,_,_,_), meeting(O2,lab,P,_,_,_), O1 != O2.",
            ":- adj(T1,T2), assign(O1,lab,T1,_), assign(O2,lab,T2,_), meeting(O1,lab,_,_,S,_), meeting(O2,lab,_,_,S,_), O1 != O2.",

            # Soft constraints
            ":~ assign(O,M,T,_), meeting(O,M,P,_,_,_), pref(P,_), not pref(P,T). [10@1,O,M,T]",
            "cust_bad(R,T) :- room(R,_,_,1,CS,CE), ts(T,_,ST,ET,_), ST < CS.",
            "cust_bad(R,T) :- room(R,_,_,1,CS,CE), ts(T,_,ST,ET,_), ET > CE.",
            ":~ assign(_,_,T,R), cust_bad(R,T). [10@1,R,T]",
            ":~ choose_lect_single(O,_), pair_possible(O). [2@1,O]",
            "#show assign/4.",
        ]
    )

    import json as _json
    import re as _re
    import subprocess as _subprocess
    import sys as _sys

    if _abort_if_cancelled():
        return solver_run

    model_atoms: list[tuple[int, str, int, int]] = []
    clingo_stats_summary: str = ""
    clingo_result: str = ""

    try:
        base_args = ["--warn=none", "--outf=2", "--opt-mode=opt", "--stats=2", f"--time-limit={int(time_limit_seconds)}", "-"]
        cmd = ([clingo_exe] + base_args) if clingo_exe else ([_sys.executable, "-m", "clingo"] + base_args)
        completed = _subprocess.run(
            cmd,
            input=program,
            text=True,
            capture_output=True,
            # Give clingo a small grace period to emit JSON after hitting its own time limit.
            timeout=float(time_limit_seconds) + 30.0,
        )
    except _subprocess.TimeoutExpired:
        solver_run.status = "failed"
        solver_run.error_message = (
            f"ASP solver exceeded time limit of {int(time_limit_seconds)} seconds (killed by runner).\n"
            f"Input stats: {diag_stats}"
        )
        db.commit()
        db.refresh(solver_run)
        return solver_run
    except Exception as e:
        solver_run.status = "failed"
        solver_run.error_message = f"ASP solver execution failed: {e}\nInput stats: {diag_stats}"
        db.commit()
        db.refresh(solver_run)
        return solver_run

    stdout_preview = (completed.stdout or "").strip()
    stderr_preview = (completed.stderr or "").strip()
    if len(stdout_preview) > 800:
        stdout_preview = stdout_preview[:800] + "..."
    if len(stderr_preview) > 800:
        stderr_preview = stderr_preview[:800] + "..."

    if completed.returncode not in (0, None):
        # Best-effort: clingo sometimes emits JSON even with a non-zero code.
        try:
            data_nonzero = _json.loads(completed.stdout or "{}")

            def _fmt_num(v: object) -> str:
                try:
                    if isinstance(v, (int, float)):
                        return f"{float(v):.3f}".rstrip("0").rstrip(".")
                except Exception:
                    pass
                return str(v)

            def _find_problem_stats(stats: object) -> dict:
                if not isinstance(stats, dict):
                    return {}
                direct = stats.get("Problem")
                if isinstance(direct, dict):
                    return direct
                for v in stats.values():
                    if isinstance(v, dict) and any(k in v for k in ("Atoms", "Rules", "Bodies", "Variables", "Constraints")):
                        return v
                return {}

            if isinstance(data_nonzero, dict):
                clingo_result = str(data_nonzero.get("Result") or "").strip()
                time_obj = data_nonzero.get("Time") if isinstance(data_nonzero.get("Time"), dict) else {}
                total = time_obj.get("Total")
                solve = time_obj.get("Solve")
                cpu = time_obj.get("CPU")
                models_num = None
                models_obj = data_nonzero.get("Models")
                if isinstance(models_obj, dict):
                    models_num = models_obj.get("Number")

                prob = _find_problem_stats(data_nonzero.get("Stats"))
                rules = prob.get("Rules") if isinstance(prob, dict) else None
                atoms = prob.get("Atoms") if isinstance(prob, dict) else None
                bodies = prob.get("Bodies") if isinstance(prob, dict) else None

                parts: list[str] = []
                if clingo_result:
                    parts.append(f"Result={clingo_result}")
                if total is not None:
                    parts.append(f"Time.Total={_fmt_num(total)}")
                if solve is not None:
                    parts.append(f"Time.Solve={_fmt_num(solve)}")
                if cpu is not None:
                    parts.append(f"Time.CPU={_fmt_num(cpu)}")
                if models_num is not None:
                    parts.append(f"Models={_fmt_num(models_num)}")
                if any(v is not None for v in (rules, atoms, bodies)):
                    parts.append(
                        "Problem:" + ",".join(
                            [
                                f"Rules={_fmt_num(rules)}" if rules is not None else "",
                                f"Atoms={_fmt_num(atoms)}" if atoms is not None else "",
                                f"Bodies={_fmt_num(bodies)}" if bodies is not None else "",
                            ]
                        ).strip(",")
                    )

                if parts:
                    clingo_stats_summary = "clingo stats: " + "; ".join(parts)
        except Exception:
            pass

        solver_run.status = "failed"
        solver_run.error_message = (
            f"ASP solver (clingo) exited with code {int(completed.returncode)}."
            + (f"\nclingo stderr: {stderr_preview}" if stderr_preview else "")
            + (f"\nclingo stdout: {stdout_preview}" if (stdout_preview and not stderr_preview) else "")
            + (f"\n{clingo_stats_summary}" if clingo_stats_summary else "")
        )
        db.commit()
        db.refresh(solver_run)
        return solver_run

    if not stdout_preview:
        solver_run.status = "failed"
        solver_run.error_message = (
            "ASP solver (clingo) produced no stdout output."
            + (f"\nclingo returncode: {int(completed.returncode)}" if completed.returncode is not None else "")
            + (f"\nclingo stderr: {stderr_preview}" if stderr_preview else "")
        )
        db.commit()
        db.refresh(solver_run)
        return solver_run

    try:
        data = _json.loads(completed.stdout or "{}")

        def _fmt_num(v: object) -> str:
            try:
                if isinstance(v, (int, float)):
                    return f"{float(v):.3f}".rstrip("0").rstrip(".")
            except Exception:
                pass
            return str(v)

        def _find_problem_stats(stats: object) -> dict:
            if not isinstance(stats, dict):
                return {}
            direct = stats.get("Problem")
            if isinstance(direct, dict):
                return direct
            for v in stats.values():
                if isinstance(v, dict) and any(k in v for k in ("Atoms", "Rules", "Bodies", "Variables", "Constraints")):
                    return v
            return {}

        if isinstance(data, dict):
            clingo_result = str(data.get("Result") or "").strip()
            time_obj = data.get("Time") if isinstance(data.get("Time"), dict) else {}
            total = time_obj.get("Total")
            solve = time_obj.get("Solve")
            cpu = time_obj.get("CPU")
            models_num = None
            models_obj = data.get("Models")
            if isinstance(models_obj, dict):
                models_num = models_obj.get("Number")

            prob = _find_problem_stats(data.get("Stats"))
            rules = prob.get("Rules") if isinstance(prob, dict) else None
            atoms = prob.get("Atoms") if isinstance(prob, dict) else None
            bodies = prob.get("Bodies") if isinstance(prob, dict) else None

            parts: list[str] = []
            if clingo_result:
                parts.append(f"Result={clingo_result}")
            if total is not None:
                parts.append(f"Time.Total={_fmt_num(total)}")
            if solve is not None:
                parts.append(f"Time.Solve={_fmt_num(solve)}")
            if cpu is not None:
                parts.append(f"Time.CPU={_fmt_num(cpu)}")
            if models_num is not None:
                parts.append(f"Models={_fmt_num(models_num)}")
            if any(v is not None for v in (rules, atoms, bodies)):
                parts.append(
                    "Problem:" + ",".join(
                        [
                            f"Rules={_fmt_num(rules)}" if rules is not None else "",
                            f"Atoms={_fmt_num(atoms)}" if atoms is not None else "",
                            f"Bodies={_fmt_num(bodies)}" if bodies is not None else "",
                        ]
                    ).strip(",")
                )

            if parts:
                clingo_stats_summary = "clingo stats: " + "; ".join(parts)

        calls = data.get("Call") or []
        witnesses = []
        if calls and isinstance(calls[0], dict):
            witnesses = calls[0].get("Witnesses") or []

        if witnesses and isinstance(witnesses[-1], dict):
            atoms = witnesses[-1].get("Value") or []
            pat = _re.compile(r"^assign\((\d+),(lecture|lab),(\d+),(\d+)\)$")
            for a in atoms:
                m = pat.match(str(a))
                if not m:
                    continue
                model_atoms.append((int(m.group(1)), str(m.group(2)), int(m.group(3)), int(m.group(4))))
    except Exception as e:
        stderr_preview = (completed.stderr or "").strip()
        if len(stderr_preview) > 500:
            stderr_preview = stderr_preview[:500] + "..."
        solver_run.status = "failed"
        solver_run.error_message = f"ASP solver produced unparseable output: {e}" + (f"\nclingo stderr: {stderr_preview}" if stderr_preview else "")
        db.commit()
        db.refresh(solver_run)
        return solver_run

    if not model_atoms:
        solver_run.status = "failed"
        offering_by_id: dict[int, models.CourseOffering] = {o.offering_id: o for o in offerings}
        meeting_candidates: dict[tuple[int, str], int] = {}

        for (off_id, mtype) in meeting_keys:
            off = offering_by_id.get(off_id)
            if not off or not off.course:
                continue

            students = int(getattr(off, "expected_student_count", 0) or 0)
            prof_id = off.professor_id

            ts_rows = course_ts_map.get((off.course_id, mtype), [])
            if not ts_rows:
                allowed_ts_ids = {t.timeslot_id for t in timeslots}
            else:
                required_ids = {int(r.timeslot_id) for r in ts_rows if bool(r.is_required)}
                allowed_ids = {int(r.timeslot_id) for r in ts_rows}
                allowed_ts_ids = required_ids if required_ids else allowed_ids

            fixed_allowed = fixed_map.get(prof_id) if prof_id is not None else None
            if fixed_allowed:
                allowed_ts_ids = allowed_ts_ids.intersection(fixed_allowed)

            locked_ts = None
            if mtype == "lecture":
                locked_ts = getattr(off, "locked_lecture_timeslot_id", None)
            elif mtype == "lab":
                locked_ts = getattr(off, "locked_lab_timeslot_id", None)
            if locked_ts:
                allowed_ts_ids = allowed_ts_ids.intersection({int(locked_ts)})

            locked_room = None
            if mtype == "lecture":
                locked_room = getattr(off, "locked_lecture_room_id", None)
            elif mtype == "lab":
                locked_room = getattr(off, "locked_lab_room_id", None)

            candidate_rooms = []
            for r in rooms:
                if locked_room and r.room_id != int(locked_room):
                    continue
                if mtype == "lab" and not bool(r.is_lab):
                    continue
                if students and int(r.capacity or 0) < students:
                    continue
                candidate_rooms.append(r)

            feasible_ts_ids = []
            for ts_id in allowed_ts_ids:
                if prof_id is not None and (prof_id, int(ts_id)) in forbidden_set:
                    continue
                feasible_ts_ids.append(int(ts_id))

            meeting_candidates[(off_id, mtype)] = len(candidate_rooms) * len(feasible_ts_ids)

        constrained = sorted(meeting_candidates.items(), key=lambda kv: kv[1])[:10]
        details = ""
        if constrained:
            lines = ["Most constrained meetings (fewest options):"]
            for (off_id, mtype), n in constrained:
                off = offering_by_id.get(off_id)
                lines.append(f"- {_fmt_meeting_name(off, mtype)}: {int(n)} option(s)")
            details = "\n" + "\n".join(lines)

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
            return int(n - (n // 3)) if n > 0 else 0

        def _max_no_two_consecutive(n: int) -> int:
            return int((n + 1) // 2) if n > 0 else 0

        by_day: dict[str, list[models.Timeslot]] = {}
        for ts in timeslots:
            by_day.setdefault(str(ts.day_of_week), []).append(ts)

        hc7_capacity_week = 0
        hc9_lab_capacity_week = 0
        chains_debug: list[str] = []
        for day, day_ts in sorted(by_day.items(), key=lambda kv: kv[0]):
            chains = _day_chains(day_ts)
            if not chains:
                continue
            hc7_day = sum(_max_no_three_consecutive(n) for n in chains)
            hc9_day = sum(_max_no_two_consecutive(n) for n in chains)
            hc7_capacity_week += hc7_day
            hc9_lab_capacity_week += hc9_day
            chains_debug.append(f"- {day}: timeslots={len(day_ts)}, chains={chains}, HC7max={hc7_day}, HC9labmax={hc9_day}")

        prof_meeting_counts: dict[int, int] = {}
        prof_lab_counts: dict[int, int] = {}
        prof_lecture_counts: dict[int, int] = {}
        section_meeting_counts: dict[str, int] = {}
        section_lab_counts: dict[str, int] = {}
        section_lecture_counts: dict[str, int] = {}
        for off_id, mtype in meeting_keys:
            off = offering_by_id.get(off_id)
            if not off:
                continue
            prof_id = getattr(off, "professor_id", None)
            section_id = (str(getattr(off, "section_id", "")) or "").strip()
            if prof_id is not None:
                pid = int(prof_id)
                prof_meeting_counts[pid] = prof_meeting_counts.get(pid, 0) + 1
                if str(mtype) == "lab":
                    prof_lab_counts[pid] = prof_lab_counts.get(pid, 0) + 1
                elif str(mtype) == "lecture":
                    prof_lecture_counts[pid] = prof_lecture_counts.get(pid, 0) + 1
            if section_id:
                section_meeting_counts[section_id] = section_meeting_counts.get(section_id, 0) + 1
                if str(mtype) == "lab":
                    section_lab_counts[section_id] = section_lab_counts.get(section_id, 0) + 1
                elif str(mtype) == "lecture":
                    section_lecture_counts[section_id] = section_lecture_counts.get(section_id, 0) + 1

        prof_required_slots_if_lab_double: dict[int, int] = {
            pid: int(prof_lecture_counts.get(pid, 0) + 2 * prof_lab_counts.get(pid, 0)) for pid in prof_meeting_counts.keys()
        }
        section_required_slots_if_lab_double: dict[str, int] = {
            sid: int(section_lecture_counts.get(sid, 0) + 2 * section_lab_counts.get(sid, 0)) for sid in section_meeting_counts.keys()
        }

        def _top_over_capacity(items: list[tuple[str, int, int]], header: str, limit: int = 10) -> list[str]:
            over = [it for it in items if it[1] > it[2]]
            if not over:
                return []
            over.sort(key=lambda x: (x[1] - x[2]), reverse=True)
            out = [header]
            for label, cnt, cap in over[:limit]:
                out.append(f"- {label}: meetings={cnt} > capacity={cap}")
            return out

        capacity_lines = [
            "Consecutive-constraint capacity diagnostics (necessary conditions):",
            f"- HC7/HC8 theoretical weekly capacity (no 3 consecutive)={hc7_capacity_week}",
            f"- HC9 theoretical weekly lab capacity (no consecutive labs)={hc9_lab_capacity_week}",
        ]
        if chains_debug:
            capacity_lines.append("Timeslot chains by day:")
            capacity_lines += chains_debug

        capacity_lines += _top_over_capacity(
            [(f"professor_id={pid}", cnt, hc7_capacity_week) for pid, cnt in prof_meeting_counts.items()],
            "Necessary infeasibility: professor meetings exceed HC7/HC8 capacity",
        )
        capacity_lines += _top_over_capacity(
            [(f"section_id={sid}", cnt, hc7_capacity_week) for sid, cnt in section_meeting_counts.items()],
            "Necessary infeasibility: section meetings exceed HC7/HC8 capacity",
        )
        capacity_lines += _top_over_capacity(
            [(f"professor_id={pid}", cnt, hc7_capacity_week) for pid, cnt in prof_required_slots_if_lab_double.items()],
            "Necessary infeasibility (if labs are double-slot): professor minimum required occupied slots (lecture=1, lab=2) exceed HC7/HC8 capacity",
        )
        capacity_lines += _top_over_capacity(
            [(f"section_id={sid}", cnt, hc7_capacity_week) for sid, cnt in section_required_slots_if_lab_double.items()],
            "Necessary infeasibility (if labs are double-slot): section minimum required occupied slots (lecture=1, lab=2) exceed HC7/HC8 capacity",
        )
        capacity_lines += _top_over_capacity(
            [(f"professor_id={pid}", cnt, hc9_lab_capacity_week) for pid, cnt in prof_lab_counts.items()],
            "Necessary infeasibility: professor lab meetings exceed HC9 capacity",
        )
        capacity_lines += _top_over_capacity(
            [(f"section_id={sid}", cnt, hc9_lab_capacity_week) for sid, cnt in section_lab_counts.items()],
            "Necessary infeasibility: section lab meetings exceed HC9 capacity",
        )

        details += "\n" + "\n".join(capacity_lines)

        if clingo_result:
            extra = ""
            try:
                models_info = data.get("Models") if isinstance(data, dict) else None
                solve_info = data.get("Solve") if isinstance(data, dict) else None
                if models_info is not None:
                    extra += f"\nclingo Models: {models_info}"
                if solve_info is not None:
                    extra += f"\nclingo Solve: {solve_info}"
            except Exception:
                pass

            if clingo_stats_summary:
                extra += f"\n{clingo_stats_summary}"

            if stderr_preview:
                extra += f"\nclingo stderr preview: {stderr_preview[:500]}" if len(stderr_preview) > 500 else f"\nclingo stderr preview: {stderr_preview}"
            if stdout_preview:
                sp = stdout_preview[:500] + "..." if len(stdout_preview) > 500 else stdout_preview
                extra += f"\nclingo stdout preview: {sp}"

            solver_run.error_message = f"ASP solver returned {clingo_result} for the given inputs." + extra + details
        else:
            if len(stdout_preview) > 500:
                stdout_preview = stdout_preview[:500] + "..."
            stderr_preview_local = stderr_preview
            if len(stderr_preview_local) > 500:
                stderr_preview_local = stderr_preview_local[:500] + "..."
            try:
                keys = sorted([str(k) for k in data.keys()]) if isinstance(data, dict) else []
            except Exception:
                keys = []

            extra = ""
            if keys:
                extra += f"\nclingo JSON keys: {', '.join(keys)}"
            if stdout_preview:
                extra += f"\nclingo stdout preview: {stdout_preview}"
            if stderr_preview_local:
                extra += f"\nclingo stderr preview: {stderr_preview_local}"

            solver_run.error_message = "ASP solver produced no satisfiable schedule for the given inputs." + extra + details
        db.commit()
        db.refresh(solver_run)
        return solver_run

    validator = ScheduleValidator(db)
    total_violations = 0
    total_penalty = 0

    timeslot_by_id = {ts.timeslot_id: ts for ts in timeslots}
    room_by_id = {r.room_id: r for r in rooms}

    created: list[models.GeneratedSchedule] = []

    day_order = {
        "Monday": 1,
        "Tuesday": 2,
        "Wednesday": 3,
        "Thursday": 4,
        "Friday": 5,
        "Saturday": 6,
        "Sunday": 7,
    }
    pair_pattern_by_days = {
        frozenset(["Monday", "Wednesday"]): "MW",
        frozenset(["Tuesday", "Thursday"]): "TTh",
        frozenset(["Friday", "Saturday"]): "FriSat",
    }

    base_slot_hours = float(getattr(timeslots[0], "duration_hours", 0) or 1.5) if timeslots else 1.5
    lab_slots_by_offering_id: dict[int, int] = {}
    for off in offerings:
        try:
            lh = float(getattr(off.course, "lab_hours", 0) or 0) if off and off.course else 0.0
        except Exception:
            lh = 0.0
        if lh <= 0:
            continue
        lab_slots_by_offering_id[int(off.offering_id)] = 2 if lh >= (2.0 * float(base_slot_hours) - 1e-6) else 1

    grouped: dict[tuple[int, str, int, dt_time, dt_time], list[tuple[int, models.Timeslot]]] = {}
    grouped_lab2: dict[tuple[int, int, str], list[tuple[int, models.Timeslot]]] = {}
    for off_id, mtype, ts_id, room_id in model_atoms:
        ts = timeslot_by_id.get(ts_id)
        room = room_by_id.get(room_id)
        if not ts or not room:
            continue
        if str(mtype) == "lab" and int(lab_slots_by_offering_id.get(int(off_id), 1)) == 2:
            key2 = (int(off_id), int(room_id), str(ts.day_of_week))
            grouped_lab2.setdefault(key2, []).append((int(ts_id), ts))
        else:
            key = (int(off_id), str(mtype), int(room_id), ts.start_time, ts.end_time)
            grouped.setdefault(key, []).append((int(ts_id), ts))

    for (off_id, mtype, room_id, st, et), entries in grouped.items():
        entries_sorted = sorted(entries, key=lambda it: day_order.get(str(it[1].day_of_week), 999))
        days = [str(ts.day_of_week) for _, ts in entries_sorted]
        pattern = None
        if str(mtype) == "lecture" and len(entries_sorted) == 2:
            pattern = pair_pattern_by_days.get(frozenset(days))

        for idx, (ts_id, ts) in enumerate(entries_sorted, start=1):
            sched = models.GeneratedSchedule(
                offering_id=off_id,
                room_id=room_id,
                day_of_week=ts.day_of_week,
                start_time=st,
                end_time=et,
                timeslot_id=ts_id,
                meeting_type=mtype,
                meeting_pattern=pattern,
                meeting_instance=(idx if (pattern and len(entries_sorted) > 1) else 1),
                schedule_source="automated",
                solver_run_id=solver_run.solver_run_id,
            )
            db.add(sched)
            created.append(sched)

    for (off_id, room_id, day), entries in grouped_lab2.items():
        entries_sorted = sorted(entries, key=lambda it: (it[1].start_time, it[1].end_time, it[0]))
        if len(entries_sorted) < 2:
            for ts_id, ts in entries_sorted:
                sched = models.GeneratedSchedule(
                    offering_id=off_id,
                    room_id=room_id,
                    day_of_week=ts.day_of_week,
                    start_time=ts.start_time,
                    end_time=ts.end_time,
                    timeslot_id=ts_id,
                    meeting_type="lab",
                    meeting_pattern=None,
                    meeting_instance=1,
                    schedule_source="automated",
                    solver_run_id=solver_run.solver_run_id,
                )
                db.add(sched)
                created.append(sched)
            continue

        ts1_id, ts1 = entries_sorted[0]
        ts2_id, ts2 = entries_sorted[-1]
        sched = models.GeneratedSchedule(
            offering_id=off_id,
            room_id=room_id,
            day_of_week=ts1.day_of_week,
            start_time=ts1.start_time,
            end_time=ts2.end_time,
            timeslot_id=int(ts1_id),
            meeting_type="lab",
            meeting_pattern=None,
            meeting_instance=1,
            schedule_source="automated",
            solver_run_id=solver_run.solver_run_id,
        )
        db.add(sched)
        created.append(sched)

    db.commit()
    for sched in created:
        db.refresh(sched)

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

        db.commit()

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
        solver_run.total_violations = total_violations
        solver_run.total_penalty_points = total_penalty
        db.commit()
        db.refresh(solver_run)
        return solver_run

    solver_run.status = "completed"
    db.commit()
    db.refresh(solver_run)
    return solver_run
