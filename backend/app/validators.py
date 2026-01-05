"""Helper utilities for constraint validation and conflict detection."""

from __future__ import annotations

from datetime import time
from typing import Dict, List, Tuple
from sqlalchemy import func
from sqlalchemy.orm import Session
from app.models import (
    GeneratedSchedule,
    Room,
    Professor,
    ProfessorTimeslot,
    Timeslot,
    CourseOffering,
    CourseTimeslot,
    CourseDepartment,
    ViolationRule,
    ScheduleViolation,
)

class ScheduleValidator:
    """Validates schedules against constraints"""
    
    def __init__(self, db: Session):
        self.db = db
        self.violations = []

    @staticmethod
    def _normalize_section_id(section_id: object | None) -> str:
        return str(section_id or "").strip().upper()
    
    def check_room_capacity(self, offering_id: int, room_id: int) -> Tuple[bool, str, str | None]:
        """Check if room capacity is sufficient for course"""
        offering = self.db.query(CourseOffering).filter(
            CourseOffering.offering_id == offering_id
        ).first()
        room = self.db.query(Room).filter(Room.room_id == room_id).first()
        
        if not offering or not room:
            return False, "Invalid offering or room", "HC1"
        
        if offering.expected_student_count and offering.expected_student_count > room.capacity:
            return False, f"Expected {offering.expected_student_count} students, room capacity is {room.capacity}", "HC4"
        
        return True, "OK", None
    
    def check_room_conflicts(
        self,
        room_id: int,
        day_of_week: str,
        start_time: time,
        end_time: time,
        exclude_schedule_id: int | None = None,
        solver_run_id: int | None = None,
    ) -> Tuple[bool, str, str | None]:
        """Check if room is double-booked"""
        query = self.db.query(GeneratedSchedule).filter(
            GeneratedSchedule.room_id == room_id,
            GeneratedSchedule.day_of_week == day_of_week
        )

        if solver_run_id is not None:
            query = query.filter(GeneratedSchedule.solver_run_id == solver_run_id)
        
        if exclude_schedule_id:
            query = query.filter(GeneratedSchedule.schedule_id != exclude_schedule_id)
        
        for schedule in query.all():
            if self._times_overlap(start_time, end_time, schedule.start_time, schedule.end_time):
                return False, f"Room conflict at {day_of_week} {start_time}-{end_time}", "HC3"
        
        return True, "OK", None
    
    def check_professor_conflicts(
        self,
        professor_id: int,
        day_of_week: str,
        start_time: time,
        end_time: time,
        exclude_schedule_id: int | None = None,
        solver_run_id: int | None = None,
    ) -> Tuple[bool, str, str | None]:
        """Check if professor is double-booked"""
        conflicting = self.db.query(GeneratedSchedule).join(
            CourseOffering, GeneratedSchedule.offering_id == CourseOffering.offering_id
        ).filter(
            CourseOffering.professor_id == professor_id,
            GeneratedSchedule.day_of_week == day_of_week
        )

        if solver_run_id is not None:
            conflicting = conflicting.filter(GeneratedSchedule.solver_run_id == solver_run_id)
        
        if exclude_schedule_id:
            conflicting = conflicting.filter(GeneratedSchedule.schedule_id != exclude_schedule_id)
        
        for schedule in conflicting.all():
            if self._times_overlap(start_time, end_time, schedule.start_time, schedule.end_time):
                return False, f"Professor conflict at {day_of_week} {start_time}-{end_time}", "HC2"
        
        return True, "OK", None

    def check_section_conflicts(
        self,
        section_id: str,
        day_of_week: str,
        start_time: time,
        end_time: time,
        exclude_schedule_id: int | None = None,
        solver_run_id: int | None = None,
    ) -> Tuple[bool, str, str | None]:
        """Hard constraint (HC18): a section cannot have two classes at the same time."""
        section_norm = self._normalize_section_id(section_id)
        if not section_norm:
            return False, "Missing section_id (cannot enforce section overlap constraint)", "HC18"

        conflicting = (
            self.db.query(GeneratedSchedule)
            .join(CourseOffering, GeneratedSchedule.offering_id == CourseOffering.offering_id)
            .filter(
                func.upper(func.trim(CourseOffering.section_id)) == section_norm,
                GeneratedSchedule.day_of_week == day_of_week,
            )
        )

        if solver_run_id is not None:
            conflicting = conflicting.filter(GeneratedSchedule.solver_run_id == solver_run_id)

        if exclude_schedule_id:
            conflicting = conflicting.filter(GeneratedSchedule.schedule_id != exclude_schedule_id)

        for schedule in conflicting.all():
            if self._times_overlap(start_time, end_time, schedule.start_time, schedule.end_time):
                return False, f"Section conflict at {day_of_week} {start_time}-{end_time}", "HC18"

        return True, "OK", None

    def _covered_timeslot_ids(
        self,
        timeslot_id: int,
        day_of_week: str,
        start_time: time,
        end_time: time,
    ) -> List[int]:
        """Return the list of timeslot_ids covered by a schedule entry.

        Supports multi-timeslot blocks where the schedule spans multiple consecutive timeslots
        on the same day (e.g., 3-hour lab occupying two 1.5-hour timeslots).
        """
        if not timeslot_id:
            return []

        ts0 = self.db.query(Timeslot).filter(Timeslot.timeslot_id == timeslot_id).first()
        if not ts0:
            return [timeslot_id]

        # Fast path: exact match to the referenced slot.
        if ts0.day_of_week == day_of_week and ts0.start_time == start_time and ts0.end_time == end_time:
            return [int(timeslot_id)]

        # Build covered set from the day grid.
        day_slots = (
            self.db.query(Timeslot)
            .filter(Timeslot.day_of_week == day_of_week)
            .order_by(Timeslot.start_time.asc())
            .all()
        )
        if not day_slots:
            return [int(timeslot_id)]

        # Select slots fully contained within [start_time, end_time]
        covered = [s for s in day_slots if s.start_time >= start_time and s.end_time <= end_time]
        if not covered:
            return [int(timeslot_id)]

        covered_sorted = sorted(covered, key=lambda s: (s.start_time, s.end_time, s.timeslot_id))
        if covered_sorted[0].start_time != start_time or covered_sorted[-1].end_time != end_time:
            return [int(timeslot_id)]

        # Require consecutiveness
        for i in range(len(covered_sorted) - 1):
            if covered_sorted[i].end_time != covered_sorted[i + 1].start_time:
                return [int(timeslot_id)]

        return [int(s.timeslot_id) for s in covered_sorted]
    
    def check_professor_timeslot_constraints(self, professor_id: int, timeslot_id: int) -> Tuple[bool, str, str | None]:
        """Hard constraint: professor forbidden/fixed timeslots.

        - forbidden: cannot teach here (HC13)
        - fixed: if any fixed rows exist for a professor, they may only teach in those fixed timeslots (also reported as HC13)
        """
        rows = (
            self.db.query(ProfessorTimeslot)
            .filter(ProfessorTimeslot.professor_id == professor_id)
            .all()
        )

        if not rows:
            return True, "OK", None

        forbidden_ids = {r.timeslot_id for r in rows if r.constraint_type == "forbidden"}
        fixed_ids = {r.timeslot_id for r in rows if r.constraint_type == "fixed"}

        if timeslot_id in forbidden_ids:
            return False, "Professor has forbidden timeslot", "HC13"

        if fixed_ids and timeslot_id not in fixed_ids:
            return False, "Professor scheduled outside fixed timeslot availability", "HC13"

        return True, "OK", None

    def check_professor_preference(self, professor_id: int, timeslot_id: int) -> Tuple[bool, str, str | None]:
        """Soft constraint (SC1): prefer professor's preferred timeslots when specified."""
        preferred = self.db.query(ProfessorTimeslot).filter(
            ProfessorTimeslot.professor_id == professor_id,
            ProfessorTimeslot.constraint_type == 'preferred',
        ).all()

        if not preferred:
            return True, "OK", None

        preferred_ids = {p.timeslot_id for p in preferred}
        if timeslot_id not in preferred_ids:
            return False, "Professor scheduled outside preferred timeslot", "SC1"

        return True, "OK", None
    
    def check_course_timeslot_requirement(self, course_id: int, timeslot_id: int, meeting_type: str) -> Tuple[bool, str, str | None]:
        """Hard constraint (HC16): enforce course-timeslot restrictions when specified.

        If the course has required timeslots for the meeting type, only those are allowed.
        Otherwise, if the course has any allowed rows for the meeting type, the timeslot must be in that allowed set.
        If there are no CourseTimeslot rows, treat as unconstrained.
        """
        if not timeslot_id or not meeting_type:
            return True, "OK", None

        rows = self.db.query(CourseTimeslot).filter(
            CourseTimeslot.course_id == course_id,
            CourseTimeslot.meeting_type == meeting_type,
        ).all()

        if not rows:
            return True, "OK", None

        required_ids = {r.timeslot_id for r in rows if r.is_required}
        allowed_ids = {r.timeslot_id for r in rows}

        if required_ids:
            if timeslot_id in required_ids:
                return True, "Required slot", None
            return False, f"Course {course_id} must be scheduled in a required timeslot for {meeting_type}", "HC16"

        if timeslot_id in allowed_ids:
            return True, "Allowed slot", None

        return False, f"Course {course_id} not allowed at timeslot {timeslot_id} for {meeting_type}", "HC16"

    def check_room_type(self, room_id: int, meeting_type: str) -> Tuple[bool, str, str | None]:
        """Hard constraint (HC5): lab meetings must use lab rooms."""
        if meeting_type != "lab":
            return True, "OK", None

        room = self.db.query(Room).filter(Room.room_id == room_id).first()
        if not room:
            return False, "Invalid room", "HC1"

        if not bool(getattr(room, "is_lab", False)):
            return False, "Lab meeting scheduled in non-lab room", "HC5"

        return True, "OK", None

    def check_timeslot_duration(self, timeslot_id: int, start_time: time, end_time: time) -> Tuple[bool, str, str | None]:
        """Hard constraint (HC6): scheduled duration must match the timeslot grid.

        Accepts either:
        - a single timeslot exact match, OR
        - a consecutive multi-timeslot block whose summed duration equals the scheduled duration.
        """
        ts = self.db.query(Timeslot).filter(Timeslot.timeslot_id == timeslot_id).first()
        if not ts:
            return False, "Invalid timeslot", "HC1"

        sched_minutes = (end_time.hour * 60 + end_time.minute) - (start_time.hour * 60 + start_time.minute)
        ts_minutes = int(round(float(getattr(ts, "duration_hours", 0) or 0) * 60))

        if ts_minutes <= 0:
            return True, "OK", None

        if sched_minutes != ts_minutes:
            # Try multi-slot block validation.
            ids = self._covered_timeslot_ids(int(timeslot_id), str(ts.day_of_week), start_time, end_time)
            if len(ids) <= 1:
                return False, f"Scheduled duration {sched_minutes}min does not match timeslot duration {ts_minutes}min", "HC6"

            slots = self.db.query(Timeslot).filter(Timeslot.timeslot_id.in_(ids)).all()
            slot_minutes = 0
            for s in slots:
                slot_minutes += int(round(float(getattr(s, "duration_hours", 0) or 0) * 60))

            if slot_minutes != sched_minutes:
                return False, f"Scheduled duration {sched_minutes}min does not match timeslot block duration {slot_minutes}min", "HC6"

        return True, "OK", None

    def check_activity_period(self, timeslot_id: int) -> Tuple[bool, str, str | None]:
        """Hard constraint (HC12): no classes during blocked/activity periods."""
        ts = self.db.query(Timeslot).filter(Timeslot.timeslot_id == timeslot_id).first()
        if not ts:
            return False, "Invalid timeslot", "HC1"

        if bool(getattr(ts, "is_blocked", False)):
            return False, "Timeslot is blocked (activity period)", "HC12"

        return True, "OK", None

    def check_professor_mastery(self, offering_id: int) -> Tuple[bool, str, str | None]:
        """Hard constraint (HC10): professor must only teach courses in their mastery.

                Current schema has no explicit mastery table.

                Department-centric interpretation (post-refactor):
                - If offering.department_id is set, professor.department_id must match offering.department_id,
                    OR professor.department_id must be in course_departments for offering.course_id (shared/general courses).
                - If offering.department_id is missing, fall back to the legacy heuristic:
                    professor.department_id must be one of the course_departments for offering.course_id.
        """
        offering = self.db.query(CourseOffering).filter(CourseOffering.offering_id == offering_id).first()
        if not offering:
            return False, "Invalid offering", "HC1"

        # Thesis-aligned schema: offerings may be unlocked from a fixed professor.
        # If there's no assigned professor, mastery is not checkable here.
        if offering.professor_id is None:
            if bool(getattr(offering, "is_professor_locked", True)):
                return False, "Offering is locked to a professor but professor_id is NULL", "HC14"
            return True, "OK", None

        prof = offering.professor
        if not prof:
            prof = self.db.query(Professor).filter(Professor.professor_id == offering.professor_id).first()
        if not prof:
            return False, "Invalid professor", "HC1"

        dept_rows = self.db.query(CourseDepartment).filter(CourseDepartment.course_id == offering.course_id).all()
        allowed_depts = {r.department_id for r in dept_rows}

        off_dept = getattr(offering, "department_id", None)
        if off_dept is not None:
            if str(prof.department_id) == str(off_dept):
                return True, "OK", None
            if allowed_depts and prof.department_id in allowed_depts:
                return True, "OK", None
            return False, "Professor not eligible for offering department/course mapping (mastery mismatch)", "HC10"

        # Legacy fallback: if offering.department_id is missing, require course_departments match (if any).
        if allowed_depts and prof.department_id not in allowed_depts:
            return False, "Professor department not in course_departments (mastery mismatch)", "HC10"

        return True, "OK", None

    def check_offering_room_timeslot_locks(
        self,
        offering_id: int,
        *,
        meeting_type: str | None,
        room_id: int,
        timeslot_id: int | None,
    ) -> List[Tuple[bool, str, str | None]]:
        """Hard constraint (HC15): enforce offering-level locked room/timeslot when specified."""
        offering = self.db.query(CourseOffering).filter(CourseOffering.offering_id == offering_id).first()
        if not offering or not meeting_type:
            return [(True, "OK", None)]

        checks: List[Tuple[bool, str, str | None]] = []

        if meeting_type == "lecture":
            locked_room_id = getattr(offering, "locked_lecture_room_id", None)
            locked_ts_id = getattr(offering, "locked_lecture_timeslot_id", None)
        elif meeting_type == "lab":
            locked_room_id = getattr(offering, "locked_lab_room_id", None)
            locked_ts_id = getattr(offering, "locked_lab_timeslot_id", None)
        else:
            locked_room_id = None
            locked_ts_id = None

        if locked_room_id is not None and int(room_id) != int(locked_room_id):
            checks.append((False, f"Offering is locked to room_id={locked_room_id} for {meeting_type}", "HC15"))

        if locked_ts_id is not None:
            if timeslot_id is None:
                checks.append((False, f"Offering is locked to timeslot_id={locked_ts_id} for {meeting_type} but no timeslot_id was provided", "HC15"))
            elif int(timeslot_id) != int(locked_ts_id):
                checks.append((False, f"Offering is locked to timeslot_id={locked_ts_id} for {meeting_type}", "HC15"))

        if not checks:
            return [(True, "OK", None)]
        return checks

    @staticmethod
    def _pattern_allowed_days(pattern: str) -> set[str] | None:
        """Parse meeting pattern to allowed day names.

        Supported tokens: M, T, W, Th, F, Sa, Su (case-insensitive).
        Examples: "MW", "TTh", "MWF", "FSa".
        """
        if not pattern:
            return None

        p = pattern.strip()
        if not p:
            return None

        # normalize common variants
        p = p.replace(" ", "")

        # Accept common institutional labels (paired days)
        p_norm = p.lower()
        if p_norm in {"mw", "m-w"}:
            return {"Monday", "Wednesday"}
        if p_norm in {"tth", "t-th", "tthu", "tueth", "tuethu"}:
            return {"Tuesday", "Thursday"}
        if p_norm in {"frisat", "fri-sat", "fris", "frisat."}:
            return {"Friday", "Saturday"}
        # Also accept legacy mixed-case labels
        if p in {"MW", "M-W"}:
            return {"Monday", "Wednesday"}
        if p in {"TTh", "TTH"}:
            return {"Tuesday", "Thursday"}
        if p in {"FriSat", "FRISAT", "FRI/SAT"}:
            return {"Friday", "Saturday"}

        # Accept "TTH" as "TTh" for token parsing
        p = p.replace("TTH", "TTh").replace("tth", "TTh")

        tokens: List[str] = []
        i = 0
        while i < len(p):
            two = p[i:i+2]
            if two.lower() in {"th", "sa", "su"}:
                tokens.append(two.lower())
                i += 2
                continue

            ch = p[i].lower()
            if ch in {"m", "t", "w", "f"}:
                tokens.append(ch)
                i += 1
                continue

            # Unknown token
            return None

        mapping = {
            "m": "Monday",
            "t": "Tuesday",
            "w": "Wednesday",
            "th": "Thursday",
            "f": "Friday",
            "sa": "Saturday",
            "su": "Sunday",
        }
        return {mapping[t] for t in tokens if t in mapping}

    def check_meeting_pattern(
        self,
        offering_id: int,
        *,
        meeting_type: str | None,
        day_of_week: str,
        meeting_pattern: str | None = None,
    ) -> Tuple[bool, str, str | None]:
        """Hard constraint (HC17): scheduled day must be compatible with offering's meeting pattern when specified."""
        if not meeting_type:
            return True, "OK", None

        if not meeting_pattern:
            offering = self.db.query(CourseOffering).filter(CourseOffering.offering_id == offering_id).first()
            if not offering:
                return False, "Invalid offering", "HC1"
            if meeting_type == "lecture":
                meeting_pattern = getattr(offering, "lecture_pattern", None)
            elif meeting_type == "lab":
                meeting_pattern = getattr(offering, "lab_pattern", None)

        if not meeting_pattern:
            return True, "OK", None

        allowed = self._pattern_allowed_days(str(meeting_pattern))
        if not allowed:
            return False, f"Unknown or unsupported meeting_pattern='{meeting_pattern}'", "HC17"

        if str(day_of_week) not in allowed:
            return False, f"Day {day_of_week} not allowed by meeting_pattern='{meeting_pattern}'", "HC17"

        return True, "OK", None

    def check_custodian_availability(self, room_id: int, start_time: time, end_time: time) -> Tuple[bool, str, str | None]:
        """Soft constraint (SC3): respect custodian working hours when room has a custodian."""
        room = self.db.query(Room).filter(Room.room_id == room_id).first()
        if not room or not room.custodian_id:
            return True, "OK", None

        cust = room.custodian
        if not cust:
            return True, "OK", None

        if start_time < cust.work_start_time or end_time > cust.work_end_time:
            return False, "Scheduled time outside custodian work hours", "SC3"

        return True, "OK", None
    
    @staticmethod
    def _times_overlap(start1: time, end1: time, start2: time, end2: time) -> bool:
        """Check if two time ranges overlap"""
        return not (end1 <= start2 or end2 <= start1)
    
    def validate_schedule_entry(
        self,
        offering_id: int,
        room_id: int,
        day_of_week: str,
        start_time: time,
        end_time: time,
        timeslot_id: int = None,
        meeting_type: str = None,
        solver_run_id: int = None,
        exclude_schedule_id: int | None = None,
    ) -> Dict:
        """Run all validation checks and return results"""
        results = {
            "is_valid": True,
            "violations": [],
            "warnings": []
        }
        
        # Room capacity check (HC4)
        valid, msg, code = self.check_room_capacity(offering_id, room_id)
        if not valid:
            results["violations"].append({"rule_code": code, "message": msg})
            results["is_valid"] = False
        
        # Room conflict check (HC3)
        valid, msg, code = self.check_room_conflicts(
            room_id,
            day_of_week,
            start_time,
            end_time,
            exclude_schedule_id=exclude_schedule_id,
            solver_run_id=solver_run_id,
        )
        if not valid:
            results["violations"].append({"rule_code": code, "message": msg})
            results["is_valid"] = False
        
        # Room type check (HC5)
        if meeting_type:
            valid, msg, code = self.check_room_type(room_id, meeting_type)
            if not valid:
                results["violations"].append({"rule_code": code, "message": msg})
                results["is_valid"] = False

        # Activity period check (HC12)
        if timeslot_id:
            covered_ids = self._covered_timeslot_ids(int(timeslot_id), str(day_of_week), start_time, end_time)
            for tid in covered_ids:
                valid, msg, code = self.check_activity_period(tid)
                if not valid:
                    results["violations"].append({"rule_code": code, "message": msg})
                    results["is_valid"] = False

        # Duration check (HC6)
        if timeslot_id:
            valid, msg, code = self.check_timeslot_duration(timeslot_id, start_time, end_time)
            if not valid:
                results["violations"].append({"rule_code": code, "message": msg})
                results["is_valid"] = False

        # Mastery check (HC10) + professor-lock check (HC14)
        valid, msg, code = self.check_professor_mastery(offering_id)
        if not valid:
            results["violations"].append({"rule_code": code, "message": msg})
            results["is_valid"] = False

        # Custodian availability (SC3)
        valid, msg, code = self.check_custodian_availability(room_id, start_time, end_time)
        if not valid:
            results["warnings"].append({"rule_code": code, "message": msg})

        # Get offering to get professor
        offering = self.db.query(CourseOffering).filter(
            CourseOffering.offering_id == offering_id
        ).first()
        
        if offering:
            # Section overlap (HC18)
            section_norm = self._normalize_section_id(getattr(offering, "section_id", None))
            valid, msg, code = self.check_section_conflicts(
                section_norm,
                day_of_week,
                start_time,
                end_time,
                exclude_schedule_id=exclude_schedule_id,
                solver_run_id=solver_run_id,
            )
            if not valid:
                results["violations"].append({"rule_code": code, "message": msg})
                results["is_valid"] = False

            # Offering-level locked room/timeslot (HC15)
            for valid, msg, code in self.check_offering_room_timeslot_locks(
                offering_id,
                meeting_type=meeting_type,
                room_id=room_id,
                timeslot_id=timeslot_id,
            ):
                if not valid:
                    results["violations"].append({"rule_code": code, "message": msg})
                    results["is_valid"] = False

            # Meeting pattern compatibility (HC17)
            if meeting_type:
                valid, msg, code = self.check_meeting_pattern(
                    offering_id,
                    meeting_type=meeting_type,
                    day_of_week=day_of_week,
                )
                if not valid:
                    results["violations"].append({"rule_code": code, "message": msg})
                    results["is_valid"] = False

            # Professor-related checks only apply when a professor is assigned.
            if offering.professor_id is not None:
                # Professor conflict check
                valid, msg, code = self.check_professor_conflicts(
                    offering.professor_id,
                    day_of_week,
                    start_time,
                    end_time,
                    exclude_schedule_id=exclude_schedule_id,
                    solver_run_id=solver_run_id,
                )
                if not valid:
                    results["violations"].append({"rule_code": code, "message": msg})
                    results["is_valid"] = False

                # Hard: professor forbidden/fixed timeslot constraints (HC13)
                if timeslot_id:
                    covered_ids = self._covered_timeslot_ids(int(timeslot_id), str(day_of_week), start_time, end_time)
                    for tid in covered_ids:
                        valid, msg, code = self.check_professor_timeslot_constraints(offering.professor_id, tid)
                        if not valid:
                            results["violations"].append({"rule_code": code, "message": msg})
                            results["is_valid"] = False

                    # Soft: professor preferred timeslot (SC1)
                    # Warn if any covered slot is not preferred.
                    for tid in covered_ids:
                        valid, msg, code = self.check_professor_preference(offering.professor_id, tid)
                        if not valid:
                            results["warnings"].append({"rule_code": code, "message": msg})

            # Course timeslot requirement check
            if meeting_type:
                if timeslot_id:
                    covered_ids = self._covered_timeslot_ids(int(timeslot_id), str(day_of_week), start_time, end_time)
                    # All covered timeslots must be allowed; if required slots exist, at least one covered slot must be required.
                    rows = self.db.query(CourseTimeslot).filter(
                        CourseTimeslot.course_id == offering.course_id,
                        CourseTimeslot.meeting_type == meeting_type,
                    ).all()
                    if rows:
                        required_ids = {int(r.timeslot_id) for r in rows if bool(r.is_required)}
                        allowed_ids = {int(r.timeslot_id) for r in rows}
                        if any(int(tid) not in allowed_ids for tid in covered_ids):
                            results["violations"].append({"rule_code": "HC16", "message": f"Course {offering.course_id} not allowed at one or more timeslots for {meeting_type}"})
                            results["is_valid"] = False
                        elif required_ids and not any(int(tid) in required_ids for tid in covered_ids):
                            results["violations"].append({"rule_code": "HC16", "message": f"Course {offering.course_id} must be scheduled in a required timeslot for {meeting_type}"})
                            results["is_valid"] = False
                else:
                    valid, msg, code = self.check_course_timeslot_requirement(offering.course_id, timeslot_id, meeting_type)
                    if not valid:
                        results["violations"].append({"rule_code": code, "message": msg})
                        results["is_valid"] = False
        
        return results

    def validate_run_constraints(self, solver_run_id: int) -> List[Dict[str, object]]:
        """Run-level constraints that require seeing the whole schedule.

        Returns a list of records: {schedule_id, rule_code, message}
        """
        schedules = (
            self.db.query(GeneratedSchedule)
            .filter(GeneratedSchedule.solver_run_id == solver_run_id)
            .all()
        )
        if not schedules:
            return []

        offerings = {s.offering_id for s in schedules}
        offering_rows = self.db.query(CourseOffering).filter(CourseOffering.offering_id.in_(offerings)).all()
        offering_by_id = {o.offering_id: o for o in offering_rows}

        results: List[Dict[str, object]] = []

        # HC1: offering should not be assigned to multiple rooms within the same run (same meeting_type).
        by_offering_meeting: Dict[Tuple[int, str], Dict[str, object]] = {}
        for s in schedules:
            k = (int(s.offering_id), str(s.meeting_type))
            b = by_offering_meeting.setdefault(k, {"room_ids": set(), "schedule_ids": set()})
            b["room_ids"].add(int(s.room_id))
            b["schedule_ids"].add(int(s.schedule_id))

        for (off_id, mtype), b in by_offering_meeting.items():
            room_ids = b["room_ids"]
            if len(room_ids) > 1:
                sched_ids = b["schedule_ids"]
                for sid in sched_ids:
                    results.append({
                        "schedule_id": sid,
                        "rule_code": "HC1",
                        "message": f"Offering {off_id} ({mtype}) is scheduled in multiple rooms in the same run: {sorted(room_ids)}",
                    })

        # HC14: locked professor must be present
        for s in schedules:
            off = offering_by_id.get(s.offering_id)
            if not off:
                continue
            if bool(getattr(off, "is_professor_locked", True)) and off.professor_id is None:
                results.append({
                    "schedule_id": s.schedule_id,
                    "rule_code": "HC14",
                    "message": "Offering is locked to a professor but professor_id is NULL",
                })

        # HC15: offering-level locked room/timeslot must match
        for s in schedules:
            for valid, msg, code in self.check_offering_room_timeslot_locks(
                s.offering_id,
                meeting_type=str(s.meeting_type),
                room_id=s.room_id,
                timeslot_id=s.timeslot_id,
            ):
                if not valid:
                    results.append({
                        "schedule_id": s.schedule_id,
                        "rule_code": code,
                        "message": msg,
                    })

        # HC17: meeting pattern day compatibility
        for s in schedules:
            valid, msg, code = self.check_meeting_pattern(
                s.offering_id,
                meeting_type=str(s.meeting_type),
                day_of_week=str(s.day_of_week),
                meeting_pattern=str(getattr(s, "meeting_pattern", "") or "") or None,
            )
            if not valid:
                results.append({
                    "schedule_id": s.schedule_id,
                    "rule_code": code,
                    "message": msg,
                })

        # HC7: professor must not have 3 consecutive timeslots scheduled
        # HC8: section must not have 3 consecutive timeslots scheduled
        #
        # Important: GeneratedSchedule may span multiple consecutive timeslots (e.g., 3-hour labs).
        # Validate consecutive streaks at the timeslot level, not by schedule row count.

        # day -> ordered day slots (by start time)
        day_slots_cache: Dict[str, List[Timeslot]] = {}

        def _day_slots(day: str) -> List[Timeslot]:
            if day in day_slots_cache:
                return day_slots_cache[day]
            slots = (
                self.db.query(Timeslot)
                .filter(Timeslot.day_of_week == day)
                .order_by(Timeslot.start_time.asc(), Timeslot.end_time.asc(), Timeslot.timeslot_id.asc())
                .all()
            )
            day_slots_cache[day] = slots
            return slots

        def _append_consecutive_violations(rule_code: str, message: str, schedule_ids: set[int]) -> None:
            for sid in schedule_ids:
                results.append({
                    "schedule_id": sid,
                    "rule_code": rule_code,
                    "message": message,
                })

        # Build prof/day -> timeslot occupancy -> schedule_id mapping
        prof_day_slot_to_scheds: Dict[Tuple[int, str], Dict[int, set[int]]] = {}
        section_day_slot_to_scheds: Dict[Tuple[str, str], Dict[int, set[int]]] = {}

        for s in schedules:
            off = offering_by_id.get(s.offering_id)
            if not off:
                continue

            day = str(s.day_of_week)
            covered_ids = self._covered_timeslot_ids(int(s.timeslot_id or 0), day, s.start_time, s.end_time)
            if not covered_ids:
                continue

            if off.professor_id is not None:
                key = (int(off.professor_id), day)
                m = prof_day_slot_to_scheds.setdefault(key, {})
                for tid in covered_ids:
                    m.setdefault(int(tid), set()).add(int(s.schedule_id))

            skey = (self._normalize_section_id(getattr(off, "section_id", None)), day)
            m2 = section_day_slot_to_scheds.setdefault(skey, {})
            for tid in covered_ids:
                m2.setdefault(int(tid), set()).add(int(s.schedule_id))

        # Scan runs for professors
        for (prof_id, day), slot_map in prof_day_slot_to_scheds.items():
            slots = _day_slots(day)
            if not slots:
                continue
            slot_ids = [int(t.timeslot_id) for t in slots]
            run_len = 0
            run_scheds: set[int] = set()
            for tid in slot_ids:
                if tid in slot_map:
                    run_len += 1
                    run_scheds |= slot_map[tid]
                else:
                    if run_len >= 3:
                        _append_consecutive_violations(
                            "HC7",
                            f"Professor has {run_len} consecutive timeslots on {day}",
                            set(run_scheds),
                        )
                    run_len = 0
                    run_scheds = set()
            if run_len >= 3:
                _append_consecutive_violations(
                    "HC7",
                    f"Professor has {run_len} consecutive timeslots on {day}",
                    set(run_scheds),
                )

        # Scan runs for sections
        for (section, day), slot_map in section_day_slot_to_scheds.items():
            slots = _day_slots(day)
            if not slots:
                continue
            slot_ids = [int(t.timeslot_id) for t in slots]
            run_len = 0
            run_scheds: set[int] = set()
            for tid in slot_ids:
                if tid in slot_map:
                    run_len += 1
                    run_scheds |= slot_map[tid]
                else:
                    if run_len >= 3:
                        _append_consecutive_violations(
                            "HC8",
                            f"Section {section} has {run_len} consecutive timeslots on {day}",
                            set(run_scheds),
                        )
                    run_len = 0
                    run_scheds = set()
            if run_len >= 3:
                _append_consecutive_violations(
                    "HC8",
                    f"Section {section} has {run_len} consecutive timeslots on {day}",
                    set(run_scheds),
                )

        # Build schedule lists by professor/day and section/day for HC9 checks.
        by_prof_day = {}
        by_section_day = {}
        for s in schedules:
            off = offering_by_id.get(s.offering_id)
            if not off:
                continue
            day = str(s.day_of_week)
            if off.professor_id is not None:
                by_prof_day.setdefault((int(off.professor_id), day), []).append(s)
            by_section_day.setdefault((self._normalize_section_id(getattr(off, "section_id", None)), day), []).append(s)

        # HC9: two consecutive laboratory classes not allowed (professor + section)
        def _add_consecutive_lab_violations(group_key: str, group_val: str, day: str, a: GeneratedSchedule, b: GeneratedSchedule) -> None:
            results.append({
                "schedule_id": a.schedule_id,
                "rule_code": "HC9",
                "message": f"Two consecutive lab classes for {group_key}={group_val} on {day}",
            })
            results.append({
                "schedule_id": b.schedule_id,
                "rule_code": "HC9",
                "message": f"Two consecutive lab classes for {group_key}={group_val} on {day}",
            })

        for (prof_id, day), items in by_prof_day.items():
            items_sorted = sorted(items, key=lambda x: (x.start_time, x.end_time, x.schedule_id))
            for i in range(len(items_sorted) - 1):
                a = items_sorted[i]
                b = items_sorted[i + 1]
                if a.end_time == b.start_time and a.meeting_type == "lab" and b.meeting_type == "lab":
                    _add_consecutive_lab_violations("professor_id", str(prof_id), day, a, b)

        for (section, day), items in by_section_day.items():
            items_sorted = sorted(items, key=lambda x: (x.start_time, x.end_time, x.schedule_id))
            for i in range(len(items_sorted) - 1):
                a = items_sorted[i]
                b = items_sorted[i + 1]
                if a.end_time == b.start_time and a.meeting_type == "lab" and b.meeting_type == "lab":
                    _add_consecutive_lab_violations("section_id", str(section), day, a, b)

        # SC2: professor should not exceed their max_teaching_units per semester
        # Gather professor max_teaching_units from database
        prof_ids_in_run = {off.professor_id for off in offering_rows if off.professor_id is not None}
        professors_by_id: Dict[int, Professor] = {}
        if prof_ids_in_run:
            profs = self.db.query(Professor).filter(Professor.professor_id.in_(prof_ids_in_run)).all()
            professors_by_id = {p.professor_id: p for p in profs}

        # total units per professor based on distinct offerings
        by_prof_offs: Dict[int, set[int]] = {}
        for s in schedules:
            off = offering_by_id.get(s.offering_id)
            if not off:
                continue
            if off.professor_id is None:
                continue
            by_prof_offs.setdefault(off.professor_id, set()).add(off.offering_id)

        for prof_id, off_ids in by_prof_offs.items():
            total_units = 0
            for off_id in off_ids:
                off = offering_by_id.get(off_id)
                if not off or not off.course:
                    continue
                total_units += int(getattr(off.course, "units", 0) or 0)

            # Use professor's max_teaching_units (default 27 if not set)
            prof = professors_by_id.get(prof_id)
            max_units = int(getattr(prof, "max_teaching_units", 27) or 27) if prof else 27

            if total_units <= max_units:
                continue

            # Attach SC2 to all schedules for that professor (within this run)
            for s in schedules:
                off = offering_by_id.get(s.offering_id)
                if off and off.professor_id == prof_id:
                    results.append({
                        "schedule_id": s.schedule_id,
                        "rule_code": "SC2",
                        "message": f"Professor total teaching units {total_units} exceeds {max_units}",
                    })

        return results


class ViolationScorer:
    """Scores and categorizes violations"""
    
    def __init__(self, db: Session):
        self.db = db
    
    def get_violation_rule(self, rule_code: str) -> ViolationRule:
        """Get rule by code"""
        return self.db.query(ViolationRule).filter(
            ViolationRule.rule_code == rule_code
        ).first()
    
    def get_penalty_points(self, rule_id: int) -> int:
        """Get penalty points for a rule"""
        rule = self.db.query(ViolationRule).filter(
            ViolationRule.rule_id == rule_id
        ).first()
        return rule.penalty_points if rule else 0
    
    def calculate_total_penalty(self, violation_ids: List[int]) -> int:
        """Calculate total penalty for multiple violations"""
        total = 0
        for violation_id in violation_ids:
            total += self.get_penalty_points(violation_id)
        return total
    
    def get_violations_by_schedule(self, schedule_id: int) -> Dict:
        """Get all violations for a schedule"""
        violations = self.db.query(ScheduleViolation).filter(
            ScheduleViolation.schedule_id == schedule_id
        ).all()
        
        hard_violations = []
        soft_violations = []
        total_penalty = 0
        
        for violation in violations:
            rule = violation.rule
            penalty = rule.penalty_points if rule else 0
            total_penalty += penalty
            
            violation_data = {
                "violation_id": violation.violation_id,
                "rule_code": rule.rule_code if rule else None,
                "rule_name": rule.rule_name if rule else None,
                "details": violation.violation_details,
                "penalty": penalty
            }
            
            if rule and rule.constraint_type == 'hard':
                hard_violations.append(violation_data)
            else:
                soft_violations.append(violation_data)
        
        return {
            "hard_violations": hard_violations,
            "soft_violations": soft_violations,
            "total_penalty": total_penalty
        }


class ConflictDetector:
    """Detects various types of conflicts"""
    
    def __init__(self, db: Session):
        self.db = db
    
    def find_professor_schedule(self, professor_id: int, academic_year: int, 
                               semester: int) -> List[GeneratedSchedule]:
        """Get all schedule entries for a professor"""
        return self.db.query(GeneratedSchedule).join(
            CourseOffering, GeneratedSchedule.offering_id == CourseOffering.offering_id
        ).filter(
            CourseOffering.professor_id == professor_id,
            CourseOffering.academic_year == academic_year,
            CourseOffering.semester == semester
        ).all()
    
    def find_room_schedule(self, room_id: int, academic_year: int, 
                          semester: int) -> List[GeneratedSchedule]:
        """Get all schedule entries for a room"""
        return self.db.query(GeneratedSchedule).join(
            CourseOffering, GeneratedSchedule.offering_id == CourseOffering.offering_id
        ).filter(
            GeneratedSchedule.room_id == room_id,
            CourseOffering.academic_year == academic_year,
            CourseOffering.semester == semester
        ).all()
    
    def detect_professor_conflicts(self, professor_schedule: List[GeneratedSchedule]) -> List[Dict]:
        """Detect if professor has conflicting schedules"""
        conflicts = []
        for i, schedule1 in enumerate(professor_schedule):
            for schedule2 in professor_schedule[i+1:]:
                if (schedule1.day_of_week == schedule2.day_of_week and
                    self._times_overlap(schedule1.start_time, schedule1.end_time,
                                      schedule2.start_time, schedule2.end_time)):
                    conflicts.append({
                        "schedule1_id": schedule1.schedule_id,
                        "schedule2_id": schedule2.schedule_id,
                        "conflict_type": "professor_double_booked",
                        "day": schedule1.day_of_week,
                        "time": f"{schedule1.start_time}-{schedule1.end_time}"
                    })
        return conflicts
    
    def detect_room_conflicts(self, room_schedule: List[GeneratedSchedule]) -> List[Dict]:
        """Detect if room is double-booked"""
        conflicts = []
        for i, schedule1 in enumerate(room_schedule):
            for schedule2 in room_schedule[i+1:]:
                if (schedule1.day_of_week == schedule2.day_of_week and
                    self._times_overlap(schedule1.start_time, schedule1.end_time,
                                      schedule2.start_time, schedule2.end_time)):
                    conflicts.append({
                        "schedule1_id": schedule1.schedule_id,
                        "schedule2_id": schedule2.schedule_id,
                        "conflict_type": "room_double_booked",
                        "day": schedule1.day_of_week,
                        "time": f"{schedule1.start_time}-{schedule1.end_time}"
                    })
        return conflicts
    
    @staticmethod
    def _times_overlap(start1: time, end1: time, start2: time, end2: time) -> bool:
        """Check if two time ranges overlap"""
        return not (end1 <= start2 or end2 <= start1)
