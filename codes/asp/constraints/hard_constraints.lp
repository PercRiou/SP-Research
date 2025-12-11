% ============================================================
% HARD CONSTRAINTS (HC) - MUST BE SATISFIED
% These constraints ensure the schedule is valid and feasible
% ============================================================

% ------------------------------------------------------------
% HC1: NO ROOM CONFLICTS
% A room cannot be used by multiple courses at the same time
% ------------------------------------------------------------

:- assigned(C1, D, P1, R), assigned(C2, D, P2, R), 
   C1 != C2, 
   occupies(C1, D, T), occupies(C2, D, T).

% Alternative formulation (more explicit)
:- room_occupied(R, D, P), 
   assigned(C1, D, P1, R), assigned(C2, D, P2, R),
   C1 != C2,
   occupies(C1, D, P), occupies(C2, D, P).

% ------------------------------------------------------------
% HC2: NO INSTRUCTOR CONFLICTS
% An instructor cannot teach multiple courses at the same time
% ------------------------------------------------------------

:- teaches(I, C1), teaches(I, C2), 
   C1 != C2,
   assigned(C1, D, P1, R1), assigned(C2, D, P2, R2),
   occupies(C1, D, T), occupies(C2, D, T).

% Alternative: using instructor_busy helper
:- teaches(I, C1), teaches(I, C2),
   C1 != C2,
   instructor_busy(I, D, P),
   assigned(C1, D, P1, R1), occupies(C1, D, P),
   assigned(C2, D, P2, R2), occupies(C2, D, P).

% ------------------------------------------------------------
% HC3: NO STUDENT GROUP CONFLICTS
% Students in a group cannot attend multiple courses simultaneously
% ------------------------------------------------------------

:- must_take(G, C1), must_take(G, C2),
   C1 != C2,
   assigned(C1, D, P1, R1), assigned(C2, D, P2, R2),
   occupies(C1, D, T), occupies(C2, D, T).

% Alternative: using group_busy helper
:- must_take(G, C1), must_take(G, C2),
   C1 != C2,
   group_busy(G, D, P),
   assigned(C1, D, P1, R1), occupies(C1, D, P),
   assigned(C2, D, P2, R2), occupies(C2, D, P).

% ------------------------------------------------------------
% HC4: ROOM CAPACITY CONSTRAINTS
% Room capacity must be sufficient for the course
% ------------------------------------------------------------

:- assigned(C, D, P, R),
   requires_capacity(C, ReqCap),
   capacity(R, RoomCap),
   ReqCap > RoomCap.

% ------------------------------------------------------------
% HC5: LAB ROOM REQUIREMENTS
% Courses requiring labs must be assigned to lab rooms
% ------------------------------------------------------------

:- assigned(C, D, P, R),
   requires_lab(C),
   not is_lab(R).

% ------------------------------------------------------------
% HC6: TIME SLOT VALIDITY
% Courses must fit within the available time periods
% Cannot overflow beyond the last period of the day
% ------------------------------------------------------------

:- assigned(C, D, P, R),
   duration(C, Dur),
   P + Dur - 1 > 8.  % Assuming period 8 is the last period

% ------------------------------------------------------------
% HC7: COURSE MUST BE SCHEDULED EXACTLY ONCE
% Each course must be assigned to exactly one room and timeslot
% (This is already enforced by the cardinality constraint in the main file)
% But we can add a check to ensure it's properly assigned
% ------------------------------------------------------------

:- course(C), not assigned(C, _, _, _).

% ------------------------------------------------------------
% HC8: VALID ROOM ASSIGNMENT
% Courses can only be assigned to existing rooms
% ------------------------------------------------------------

:- assigned(C, D, P, R), not room(R).

% ------------------------------------------------------------
% HC9: VALID TIME SLOT ASSIGNMENT
% Courses can only be assigned to valid days and periods
% ------------------------------------------------------------

:- assigned(C, D, P, R), not day(D).
:- assigned(C, D, P, R), not period(P).

% ------------------------------------------------------------
% HC10: INSTRUCTOR AVAILABILITY
% (Optional - can be extended if instructor availability data exists)
% Instructors must be available at the assigned time
% ------------------------------------------------------------

% Example: If we had unavailability data
% unavailable(Instructor, Day, Period).
% :- assigned(C, D, P, R), teaches(I, C), unavailable(I, D, P).

% ------------------------------------------------------------
% HC11: CONSECUTIVE PERIODS FOR MULTI-PERIOD COURSES
% Multi-period courses must be scheduled in consecutive periods
% (This is implicitly handled by the duration and occupies predicates)
% ------------------------------------------------------------

% Ensure all periods are consecutive (already handled by duration logic)
% No additional constraint needed if using occupies correctly

% ------------------------------------------------------------
% HC12: SAME DAY CONSTRAINT
% All periods of a course must be on the same day
% (Already enforced by the assigned/4 predicate structure)
% ------------------------------------------------------------

% The assigned(C, D, P, R) predicate uses a single day D,
% and occupies extends from that starting period P

% ------------------------------------------------------------
% CONSISTENCY CHECKS
% ------------------------------------------------------------

% Ensure every course has an instructor
:- course(C), not teaches(_, C).

% Ensure courses have defined duration
:- course(C), not duration(C, _).

% Ensure courses have capacity requirements
:- course(C), not requires_capacity(C, _).
