"""
Helper Functions for Constraints
Reusable logic to check timeslot overlaps, durations, etc.
"""


def time_str_to_minutes(v):
    """Convert 'HH:MM' to minutes since midnight.

    Returns None if parsing fails.
    """
    try:
        s = str(v or "").strip()
        if not s or ":" not in s:
            return None
        hh, mm = s.split(":", 1)
        return int(hh) * 60 + int(mm)
    except Exception:
        return None

def check_overlap(t1, t2):
    """
    Check if two timeslots overlap in time.
    
    Args:
        t1, t2: timeslot dicts with 'day', 'start_time', 'end_time'
    
    Returns:
        True if timeslots overlap, False otherwise
    """
    # Different days = no overlap
    if t1['day'] != t2['day']:
        return False
    
    t1_start = time_str_to_minutes(t1['start_time'])
    t1_end = time_str_to_minutes(t1['end_time'])
    t2_start = time_str_to_minutes(t2['start_time'])
    t2_end = time_str_to_minutes(t2['end_time'])
    if t1_start is None or t1_end is None or t2_start is None or t2_end is None:
        return False
    
    # Check overlap: if one starts before the other ends
    return t1_start < t2_end and t2_start < t1_end


def check_consecutive(t1, t2):
    """
    Check if two timeslots are consecutive (t2 starts when t1 ends).
    
    Args:
        t1, t2: timeslot dicts
    
    Returns:
        True if consecutive on same day, False otherwise
    """
    if t1['day'] != t2['day']:
        return False
    
    return t1['end_time'] == t2['start_time']


def get_timeslot_duration_minutes(timeslot):
    """Get duration of a timeslot in minutes."""
    start = time_str_to_minutes(timeslot['start_time'])
    end = time_str_to_minutes(timeslot['end_time'])
    if start is None or end is None:
        return 0
    return end - start


def is_three_hour_course(course):
    """Return True if a course dict represents a 3-hour meeting.

    Accepts either hours (3) or minutes (180) for duration.
    """
    d = course.get('meeting_duration')
    if d is None:
        d = course.get('duration')
    try:
        d = float(d)
    except Exception:
        return False
    return abs(d - 3.0) < 1e-6 or abs(d - 180.0) < 1e-6


def find_conflicting_timeslots(timeslots):
    """
    Find all pairs of overlapping timeslots.
    
    Args:
        timeslots: list of timeslot dicts
    
    Returns:
        list of tuples: [(t1_id, t2_id), ...]
    """
    conflicts = []
    for i, t1 in enumerate(timeslots):
        for t2 in timeslots[i+1:]:
            if check_overlap(t1, t2):
                conflicts.append((t1['id'], t2['id']))
    return conflicts


def find_consecutive_pairs(timeslots):
    """
    Find all pairs of consecutive timeslots.
    
    Args:
        timeslots: list of timeslot dicts
    
    Returns:
        list of tuples: [(t1_id, t2_id), ...]
    """
    consecutive = []
    for i, t1 in enumerate(timeslots):
        for t2 in timeslots[i+1:]:
            if check_consecutive(t1, t2):
                consecutive.append((t1['id'], t2['id']))
    return consecutive


def find_triple_consecutive(timeslots):
    """
    Find all triples of consecutive timeslots.
    
    Args:
        timeslots: list of timeslot dicts
    
    Returns:
        list of tuples: [(t1_id, t2_id, t3_id), ...]
    """
    triples = []
    for i, t1 in enumerate(timeslots):
        for j, t2 in enumerate(timeslots[i+1:], start=i+1):
            for t3 in timeslots[j+1:]:
                if check_consecutive(t1, t2) and check_consecutive(t2, t3):
                    triples.append((t1['id'], t2['id'], t3['id']))
    return triples


def check_room_capacity(course, room):
    """
    Check if room has enough capacity for course.
    
    Args:
        course: course dict with 'expected_students'
        room: room dict with 'capacity'
    
    Returns:
        1 if OK, 0 otherwise
    """
    return 1 if room['capacity'] >= course['expected_students'] else 0


def check_room_type(course, room):
    """
    Check if room type matches course requirement.
    
    Args:
        course: course dict with 'req_room'
        room: room dict with 'type'
    
    Returns:
        1 if matches, 0 otherwise
    """
    if 'req_room' not in course or 'type' not in room:
        return 1  # Default: OK if not specified
    
    return 1 if course['req_room'] == room['type'] else 0
