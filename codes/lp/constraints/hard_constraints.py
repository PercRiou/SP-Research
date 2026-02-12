"""
Hard Constraints for Class Scheduling
These are non-negotiable rules that must be strictly enforced.

Based on paper Section 3.4.8: Hard Constraint Equations
"""

import pulp as lp
import os
from constraint_helpers import (
    find_conflicting_timeslots,
    find_consecutive_pairs, find_triple_consecutive,
    check_room_capacity, check_room_type, get_timeslot_duration_minutes, is_three_hour_course
)


def add_hard_constraints(model, x, courses, professors, rooms, timeslots):
    """
    Add all hard constraints to the LP model.
    
    Args:
        model: LpProblem instance
        x: decision variables dict {(c, p, r, t): LpVariable}
        courses, professors, rooms, timeslots: data lists
    """
    
    # HC1: Each course must be assigned to exactly one (professor, room, timeslot)
    print("Adding HC1: Each course assigned to exactly one (professor, room, timeslot)...")
    for c in courses:
        model += (
            lp.lpSum(x[(c['id'], p['id'], r['id'], t['id'])] 
                     for p in professors 
                     for r in rooms 
                     for t in timeslots) == 1,
            f"HC1_course_{c['id']}"
        )
    
    # HC2: Professor cannot teach two classes at the same time
    print("Adding HC2: No professor teaches two classes at same time...")
    conflicting_timeslots = find_conflicting_timeslots(timeslots)
    for p in professors:
        for t1_id, t2_id in conflicting_timeslots:
            model += (
                lp.lpSum(x[(c['id'], p['id'], r['id'], t1_id)] 
                         for c in courses 
                         for r in rooms) +
                lp.lpSum(x[(c['id'], p['id'], r['id'], t2_id)] 
                         for c in courses 
                         for r in rooms) <= 1,
                f"HC2_prof_{p['id']}_time_{t1_id}_{t2_id}"
            )
        
        # Also: Professor can't teach two courses in the same timeslot
        for t in timeslots:
            model += (
                lp.lpSum(x[(c['id'], p['id'], r['id'], t['id'])] 
                         for c in courses 
                         for r in rooms) <= 1,
                f"HC2_prof_{p['id']}_same_slot_{t['id']}"
            )
    
    # HC3: Room cannot handle two classes at the same time
    print("Adding HC3: No room handles two classes at same time...")
    for r in rooms:
        for t1_id, t2_id in conflicting_timeslots:
            model += (
                lp.lpSum(x[(c['id'], p['id'], r['id'], t1_id)] 
                         for c in courses 
                         for p in professors) +
                lp.lpSum(x[(c['id'], p['id'], r['id'], t2_id)] 
                         for c in courses 
                         for p in professors) <= 1,
                f"HC3_room_{r['id']}_time_{t1_id}_{t2_id}"
            )
        
        # Also: Room can't host two courses in the same timeslot
        for t in timeslots:
            model += (
                lp.lpSum(x[(c['id'], p['id'], r['id'], t['id'])] 
                         for c in courses 
                         for p in professors) <= 1,
                f"HC3_room_{r['id']}_same_slot_{t['id']}"
            )
    
    # HC4: Room capacity must be respected
    print("Adding HC4: Room capacity respected...")
    for c in courses:
        for r in rooms:
            capacity_ok = check_room_capacity(c, r)
            if capacity_ok == 0:
                # This room is too small for this course - forbid assignment
                model += (
                    lp.lpSum(x[(c['id'], p['id'], r['id'], t['id'])] 
                             for p in professors 
                             for t in timeslots) == 0,
                    f"HC4_capacity_{c['id']}_{r['id']}"
                )
    
    # HC5: Room type must be respected (if specified)
    print("Adding HC5: Room type respected...")
    for c in courses:
        for r in rooms:
            type_ok = check_room_type(c, r)
            if type_ok == 0:
                model += (
                    lp.lpSum(x[(c['id'], p['id'], r['id'], t['id'])] 
                             for p in professors 
                             for t in timeslots) == 0,
                    f"HC5_type_{c['id']}_{r['id']}"
                )
    
    # HC7: Professor cannot have three consecutive classes
    print("Adding HC7: No professor has three consecutive classes...")
    triple_consecutive = find_triple_consecutive(timeslots)
    for p in professors:
        for t1_id, t2_id, t3_id in triple_consecutive:
            model += (
                lp.lpSum(x[(c['id'], p['id'], r['id'], t1_id)] 
                         for c in courses 
                         for r in rooms) +
                lp.lpSum(x[(c['id'], p['id'], r['id'], t2_id)] 
                         for c in courses 
                         for r in rooms) +
                lp.lpSum(x[(c['id'], p['id'], r['id'], t3_id)] 
                         for c in courses 
                         for r in rooms) <= 2,
                f"HC7_prof_{p['id']}_triple_{t1_id}_{t2_id}_{t3_id}"
            )
    
    # HC8: No course can have three consecutive timeslots
    print("Adding HC8: No course has three consecutive timeslots...")
    for c in courses:
        for t1_id, t2_id, t3_id in triple_consecutive:
            model += (
                lp.lpSum(x[(c['id'], p['id'], r['id'], t1_id)] 
                         for p in professors 
                         for r in rooms) +
                lp.lpSum(x[(c['id'], p['id'], r['id'], t2_id)] 
                         for p in professors 
                         for r in rooms) +
                lp.lpSum(x[(c['id'], p['id'], r['id'], t3_id)] 
                         for p in professors 
                         for r in rooms) <= 2,
                f"HC8_course_{c['id']}_triple_{t1_id}_{t2_id}_{t3_id}"
            )
    
    # HC9: Two consecutive laboratory classes are not allowed
    print("Adding HC9: No two consecutive lab classes...")
    if any(c.get('is_lab', False) for c in courses):
        lab_courses = [c for c in courses if c.get('is_lab', False)]
        consecutive_pairs = find_consecutive_pairs(timeslots)
        
        for c in lab_courses:
            for t1_id, t2_id in consecutive_pairs:
                model += (
                    lp.lpSum(x[(c['id'], p['id'], r['id'], t1_id)] 
                             for p in professors 
                             for r in rooms) +
                    lp.lpSum(x[(c['id'], p['id'], r['id'], t2_id)] 
                             for p in professors 
                             for r in rooms) <= 1,
                    f"HC9_lab_{c['id']}_consec_{t1_id}_{t2_id}"
                )
    
    # HC10: Professor can only teach courses in their mastery
    print("Adding HC10: Professor teaches only assigned courses...")
    for p in professors:
        if 'fixed_assign' in p and p['fixed_assign']:
            allowed_courses = p['fixed_assign']
            forbidden_courses = [c for c in courses if c['id'] not in allowed_courses]
            
            for c in forbidden_courses:
                model += (
                    lp.lpSum(x[(c['id'], p['id'], r['id'], t['id'])] 
                             for r in rooms 
                             for t in timeslots) == 0,
                    f"HC10_prof_{p['id']}_course_{c['id']}"
                )
    
    # HC12: No classes during activity periods
    print("Adding HC12: No classes during activity periods...")
    if any(t.get('is_activity_period', False) for t in timeslots):
        activity_timeslots = [t for t in timeslots if t.get('is_activity_period', False)]
        
        for t in activity_timeslots:
            model += (
                lp.lpSum(x[(c['id'], p['id'], r['id'], t['id'])] 
                         for c in courses 
                         for p in professors 
                         for r in rooms) == 0,
                f"HC12_activity_{t['id']}"
            )
    
    # HC13: Professor unavailable during specific timeslots
    print("Adding HC13: Professor unavailable during specified times...")
    for p in professors:
        if 'time_unavail' in p and p['time_unavail']:
            unavail_timeslots = p['time_unavail']
            
            for t in timeslots:
                if t['id'] in unavail_timeslots:
                    model += (
                        lp.lpSum(x[(c['id'], p['id'], r['id'], t['id'])] 
                                 for c in courses 
                                 for r in rooms) == 0,
                        f"HC13_prof_{p['id']}_unavail_{t['id']}"
                    )
    
    # HC14: Courses locked to specific professor
    print("Adding HC14: Courses locked to professor...")
    for c in courses:
        if 'prof_lock' in c and c['prof_lock']:
            locked_prof_id = c['prof_lock']
            
            model += (
                lp.lpSum(x[(c['id'], locked_prof_id, r['id'], t['id'])] 
                         for r in rooms 
                         for t in timeslots) == 1,
                f"HC14_course_{c['id']}_locked_prof"
            )
    
    # HC15: Courses locked to specific room
    print("Adding HC15: Courses locked to room...")
    for c in courses:
        if 'room_lock' in c and c['room_lock']:
            locked_room_id = c['room_lock']
            
            model += (
                lp.lpSum(x[(c['id'], p['id'], locked_room_id, t['id'])] 
                         for p in professors 
                         for t in timeslots) == 1,
                f"HC15_course_{c['id']}_locked_room"
            )
    
    # HC16: Courses locked to specific timeslot
    print("Adding HC16: Courses locked to timeslot...")
    for c in courses:
        if 'time_lock' in c and c['time_lock']:
            locked_time_id = c['time_lock']
            
            model += (
                lp.lpSum(x[(c['id'], p['id'], r['id'], locked_time_id)] 
                         for p in professors 
                         for r in rooms) == 1,
                f"HC16_course_{c['id']}_locked_time"
            )
    
    # HC6: Duration validation - scheduled duration must match course requirements
    print("Adding HC6: Duration validation...")
    for c in courses:
        required_duration = c.get('duration', None)
        if required_duration is not None and required_duration > 0:
            for t in timeslots:
                t_duration = t.get('duration', 0)
                # If timeslot duration doesn't match, forbid assignment
                if t_duration > 0 and t_duration != required_duration:
                    model += (
                        lp.lpSum(x[(c['id'], p['id'], r['id'], t['id'])]
                                 for p in professors
                                 for r in rooms) == 0,
                        f"HC6_duration_{c['id']}_{t['id']}"
                    )
    
    # HC17: Day pairing constraint - classes follow MW/TTh/FriSat patterns
    print("Adding HC17: Day pairing patterns...")
    # Build day-pair groups
    day_pairs = {
        'MW': ['Monday', 'Wednesday'],
        'TTh': ['Tuesday', 'Thursday'],
        'FriSat': ['Friday', 'Saturday'],
    }
    
    # For courses that should follow day pairings, encourage paired assignments
    # This is enforced as a soft preference through the day_pairing attribute
    for c in courses:
        if c.get('day_pairing'):
            pattern = c['day_pairing']
            if pattern in day_pairs:
                allowed_days = day_pairs[pattern]
                for t in timeslots:
                    day = t.get('day_of_week', t.get('day', ''))
                    if day not in allowed_days:
                        # Forbid assignment to non-pattern days
                        model += (
                            lp.lpSum(x[(c['id'], p['id'], r['id'], t['id'])]
                                     for p in professors
                                     for r in rooms) == 0,
                            f"HC17_pairing_{c['id']}_{t['id']}"
                        )
    
    # HC18: Section/Student group overlap constraint
    print("Adding HC18: Section overlap prevention...")
    # Group courses by section
    section_to_courses = {}
    for c in courses:
        section = c.get('section', c.get('section_id'))
        if section:
            section_to_courses.setdefault(section, []).append(c)
    
    # For each section with multiple courses, prevent overlapping timeslots
    for section, section_courses in section_to_courses.items():
        if len(section_courses) > 1:
            for t in timeslots:
                # At most one course from this section can be assigned to this timeslot
                model += (
                    lp.lpSum(x[(c['id'], p['id'], r['id'], t['id'])]
                             for c in section_courses
                             for p in professors
                             for r in rooms) <= 1,
                    f"HC18_section_{section}_time_{t['id']}"
                )

            # Also forbid overlaps across different (but overlapping) timeslot IDs
            # (important when the grid contains mixed durations).
            for t1_id, t2_id in conflicting_timeslots:
                model += (
                    lp.lpSum(x[(c['id'], p['id'], r['id'], t1_id)]
                             for c in section_courses
                             for p in professors
                             for r in rooms) +
                    lp.lpSum(x[(c['id'], p['id'], r['id'], t2_id)]
                             for c in section_courses
                             for p in professors
                             for r in rooms) <= 1,
                    f"HC18_section_{section}_overlap_{t1_id}_{t2_id}"
                )

    # HC19: Rest Required (No Back-to-Back Classes)
    # NOTE: In the web app seeds this is a "soft" rule by default, but this prototype
    # LP models it as an optional hard constraint behind an env flag.
    enable_hc19 = (os.getenv("LP_ENABLE_HC19", "0") or "0").strip().lower() in {"1", "true", "yes", "y", "on"}
    if enable_hc19:
        print("Adding HC19: No back-to-back classes (enabled via LP_ENABLE_HC19)...")
        consecutive_pairs = find_consecutive_pairs(timeslots)

        # Apply to professors
        for p in professors:
            for t1_id, t2_id in consecutive_pairs:
                model += (
                    lp.lpSum(x[(c['id'], p['id'], r['id'], t1_id)] for c in courses for r in rooms)
                    + lp.lpSum(x[(c['id'], p['id'], r['id'], t2_id)] for c in courses for r in rooms)
                    <= 1,
                    f"HC19_prof_{p['id']}_consec_{t1_id}_{t2_id}",
                )

        # Apply to sections (if section info exists)
        for section, section_courses in section_to_courses.items():
            if len(section_courses) <= 1:
                continue
            for t1_id, t2_id in consecutive_pairs:
                model += (
                    lp.lpSum(x[(c['id'], p['id'], r['id'], t1_id)] for c in section_courses for p in professors for r in rooms)
                    + lp.lpSum(x[(c['id'], p['id'], r['id'], t2_id)] for c in section_courses for p in professors for r in rooms)
                    <= 1,
                    f"HC19_section_{section}_consec_{t1_id}_{t2_id}",
                )

    # HC20: No two consecutive 3-hour classes for sections
    # Interpreted as: within a section, do not place two 3-hour meetings back-to-back.
    # This is only enforceable when the timeslot grid contains 3-hour consecutive blocks.
    print("Adding HC20: No two consecutive 3-hour classes (section)...")
    consecutive_pairs = find_consecutive_pairs(timeslots)
    ts_by_id = {t["id"]: t for t in timeslots}

    for section, section_courses in section_to_courses.items():
        three_hour_courses = [c for c in section_courses if is_three_hour_course(c)]
        if not three_hour_courses:
            continue
        for t1_id, t2_id in consecutive_pairs:
            t1 = ts_by_id.get(t1_id)
            t2 = ts_by_id.get(t2_id)
            if not t1 or not t2:
                continue
            try:
                if get_timeslot_duration_minutes(t1) != 180 or get_timeslot_duration_minutes(t2) != 180:
                    continue
            except Exception:
                continue

            model += (
                lp.lpSum(x[(c['id'], p['id'], r['id'], t1_id)] for c in three_hour_courses for p in professors for r in rooms)
                + lp.lpSum(x[(c['id'], p['id'], r['id'], t2_id)] for c in three_hour_courses for p in professors for r in rooms)
                <= 1,
                f"HC20_section_{section}_3h_consec_{t1_id}_{t2_id}",
            )
    
    print(f"✓ Hard constraints added (total: {len(model.constraints)})")
