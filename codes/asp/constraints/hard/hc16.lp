% ========================================
% HC16: LOCKED TIMESLOT CONSTRAINT
% ========================================
% There are courses locked to a specific timeslot

% Locked timeslot assignments (needs to be defined in main file)
% course_locked_timeslot(CourseID, TimeslotID)
% Example: course_locked_timeslot("C001", "T001").

% Constraint: Course must be assigned to locked timeslot
hc16_violated(C) :- 
    course_locked_timeslot(C, LockedT),
    assign(C, P, R, T),
    T != LockedT.

% No violations of locked timeslot assignments
:- hc16_violated(C).
