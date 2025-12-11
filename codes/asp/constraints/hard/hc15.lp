% ========================================
% HC15: LOCKED ROOM CONSTRAINT
% ========================================
% There are courses locked to a specific room

% Locked room assignments (needs to be defined in main file)
% course_locked_room(CourseID, RoomID)
% Example: course_locked_room("C003", "R003").

% Constraint: Course must be assigned to locked room
hc15_violated(C) :- 
    course_locked_room(C, LockedR),
    assign(C, P, R, T),
    R != LockedR.

% No violations of locked room assignments
:- hc15_violated(C).
