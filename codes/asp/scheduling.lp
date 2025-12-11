% ============================================================
% AUTOMATIC SCHEDULING SYSTEM - ANSWER SET PROGRAMMING
% Main Problem Definition and Instance Data
% ============================================================

% ------------------------------------------------------------
% ENTITY DEFINITIONS
% ------------------------------------------------------------

% Courses to be scheduled
course(cs101).
course(cs102).
course(cs201).
course(cs202).
course(math101).
course(math201).
course(phys101).
course(eng101).

% Instructors
instructor(aquino).
instructor(abasula).
instructor(caoili).
instructor(avelana).
instructor(owen).

% Rooms/Classrooms
room(room_a101).
room(room_a102).
room(room_b201).
room(room_b202).
room(lab_c301).

% Time slots (day, period)
% Days: monday, tuesday, wednesday, thursday, friday
% Periods: 1-8 (representing time blocks)
day(monday).
day(tuesday).
day(wednesday).
day(thursday).
day(friday).

period(1..8).

% Define time slots as combinations of day and period
timeslot(D, P) :- day(D), period(P).

% ------------------------------------------------------------
% COURSE PROPERTIES
% ------------------------------------------------------------

% Course duration (in periods)
duration(cs101, 2).
duration(cs102, 2).
duration(cs201, 2).
duration(cs202, 2).
duration(math101, 2).
duration(math201, 2).
duration(phys101, 3).
duration(eng101, 1).

% Room capacity requirements
requires_capacity(cs101, 30).
requires_capacity(cs102, 35).
requires_capacity(cs201, 25).
requires_capacity(cs202, 20).
requires_capacity(math101, 40).
requires_capacity(math201, 30).
requires_capacity(phys101, 20).
requires_capacity(eng101, 50).

% Room capacities
capacity(room_a101, 50).
capacity(room_a102, 35).
capacity(room_b201, 30).
capacity(room_b202, 25).
capacity(lab_c301, 20).

% Lab requirements
requires_lab(phys101).

% Lab rooms
is_lab(lab_c301).

% ------------------------------------------------------------
% INSTRUCTOR ASSIGNMENTS
% ------------------------------------------------------------

% Which instructor teaches which course
teaches(aquino, cs101).
teaches(aquino, cs201).
teaches(abasula, cs102).
teaches(abasula, cs202).
teaches(caoili, math101).
teaches(caoili, math201).
teaches(avelana, phys101).
teaches(owen, eng101).

% ------------------------------------------------------------
% INSTRUCTOR PREFERENCES (for soft constraints)
% ------------------------------------------------------------

% Preferred time slots for instructors
prefers_time(aquino, monday, 1).
prefers_time(aquino, wednesday, 1).
prefers_time(abasula, tuesday, 3).
prefers_time(abasula, thursday, 3).
prefers_time(caoili, monday, 5).
prefers_time(caoili, friday, 5).

% Instructors who prefer not to teach on certain days
avoids_day(avelana, friday).
avoids_day(owen, monday).

% ------------------------------------------------------------
% STUDENT GROUPS AND COURSE DEPENDENCIES
% ------------------------------------------------------------

% Student groups
student_group(group_a).
student_group(group_b).
student_group(group_c).

% Which groups must take which courses
must_take(group_a, cs101).
must_take(group_a, math101).
must_take(group_a, eng101).

must_take(group_b, cs102).
must_take(group_b, cs201).
must_take(group_b, math201).

must_take(group_c, cs202).
must_take(group_c, phys101).

% Course prerequisites (for information)
prerequisite(cs201, cs101).
prerequisite(cs202, cs102).
prerequisite(math201, math101).

% ------------------------------------------------------------
% DECISION VARIABLES - ANSWER SET GENERATION
% ------------------------------------------------------------

% Generate: Assign each course to exactly one time slot and room
1 { assigned(C, D, P, R) : timeslot(D, P), room(R) } 1 :- course(C).

% Generate assignment with professor
assignment_with_prof(C, D, P, R, I) :- assigned(C, D, P, R), teaches(I, C).

% ------------------------------------------------------------
% HELPER PREDICATES
% ------------------------------------------------------------

% A course is scheduled at a specific time slot
scheduled_at(C, D, P) :- assigned(C, D, P, R).

% A course is assigned to a specific room
uses_room(C, R) :- assigned(C, D, P, R).

% A timeslot is occupied by a course (considering duration)
occupies(C, D, P1) :- assigned(C, D, P, R), duration(C, Dur), P1 = P..P+Dur-1.

% Room is occupied at a specific timeslot
room_occupied(R, D, P) :- assigned(C, D, P1, R), occupies(C, D, P), P >= P1, duration(C, Dur), P < P1 + Dur.

% Instructor is teaching at a specific timeslot
instructor_busy(I, D, P) :- teaches(I, C), assigned(C, D, P1, R), occupies(C, D, P), P >= P1, duration(C, Dur), P < P1 + Dur.

% Student group has class at specific timeslot
group_busy(G, D, P) :- must_take(G, C), assigned(C, D, P1, R), occupies(C, D, P), P >= P1, duration(C, Dur), P < P1 + Dur.

% ------------------------------------------------------------
% DISPLAY DIRECTIVES
% ------------------------------------------------------------

#show assigned/4.
#show assignment_with_prof/5.
