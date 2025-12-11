% ============================================================
% EXAMPLE INSTANCE - SMALL UNIVERSITY SCHEDULE
% Sample data for testing the automatic scheduling system
% ============================================================

% This file provides a smaller, focused example for quick testing

% ------------------------------------------------------------
% SIMPLIFIED COURSES
% ------------------------------------------------------------

course(intro_programming).
course(data_structures).
course(calculus).
course(physics).
course(english).

% ------------------------------------------------------------
% INSTRUCTORS
% ------------------------------------------------------------

instructor(caoili).
instructor(aquino).
instructor(abasula).

% ------------------------------------------------------------
% ROOMS
% ------------------------------------------------------------

room(hall_101).
room(hall_102).
room(lab_201).

% ------------------------------------------------------------
% TIME SLOTS
% ------------------------------------------------------------

day(monday).
day(wednesday).
day(friday).

period(1..6).

timeslot(D, P) :- day(D), period(P).

% ------------------------------------------------------------
% COURSE PROPERTIES
% ------------------------------------------------------------

duration(intro_programming, 2).
duration(data_structures, 2).
duration(calculus, 1).
duration(physics, 2).
duration(english, 1).

requires_capacity(intro_programming, 40).
requires_capacity(data_structures, 25).
requires_capacity(calculus, 35).
requires_capacity(physics, 20).
requires_capacity(english, 30).

capacity(hall_101, 50).
capacity(hall_102, 35).
capacity(lab_201, 25).

% Physics requires a lab
requires_lab(physics).
is_lab(lab_201).

% ------------------------------------------------------------
% INSTRUCTOR ASSIGNMENTS
% ------------------------------------------------------------

teaches(caoili, intro_programming).
teaches(caoili, data_structures).
teaches(aquino, calculus).
teaches(aquino, physics).
teaches(abasula, english).

% ------------------------------------------------------------
% PREFERENCES
% ------------------------------------------------------------

prefers_time(caoili, monday, 2).
prefers_time(caoili, wednesday, 2).
prefers_time(aquino, monday, 4).
prefers_time(abasula, friday, 1).

avoids_day(aquino, friday).

% ------------------------------------------------------------
% STUDENT GROUPS
% ------------------------------------------------------------

student_group(freshmen).
student_group(sophomores).

must_take(freshmen, intro_programming).
must_take(freshmen, calculus).
must_take(freshmen, english).

must_take(sophomores, data_structures).
must_take(sophomores, physics).

% ------------------------------------------------------------
% DECISION VARIABLE
% ------------------------------------------------------------

1 { assigned(C, D, P, R) : timeslot(D, P), room(R) } 1 :- course(C).

% ------------------------------------------------------------
% HELPER PREDICATES (same as main file)
% ------------------------------------------------------------

scheduled_at(C, D, P) :- assigned(C, D, P, R).
uses_room(C, R) :- assigned(C, D, P, R).
occupies(C, D, P1) :- assigned(C, D, P, R), duration(C, Dur), P1 = P..P+Dur-1.
room_occupied(R, D, P) :- assigned(C, D, P1, R), occupies(C, D, P), P >= P1, duration(C, Dur), P < P1 + Dur.
instructor_busy(I, D, P) :- teaches(I, C), assigned(C, D, P1, R), occupies(C, D, P), P >= P1, duration(C, Dur), P < P1 + Dur.
group_busy(G, D, P) :- must_take(G, C), assigned(C, D, P1, R), occupies(C, D, P), P >= P1, duration(C, Dur), P < P1 + Dur.

% ------------------------------------------------------------
% DISPLAY
% ------------------------------------------------------------

#show assigned/4.
