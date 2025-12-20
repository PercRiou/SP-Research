% ========================================
% HC8: NO THREE CONSECUTIVE CLASS SCHEDULES
% ========================================
% Three consecutive class schedules are not allowed
% A course cannot be scheduled in three consecutive timeslots
% REQUIRES: consecutive_timeslot(T1, T2) to be defined in main scheduling file

% Find three consecutive timeslots
three_consecutive(T1, T2, T3) :-
    consecutive_timeslot(T1, T2),
    consecutive_timeslot(T2, T3).

% Check if any course is scheduled in 3 consecutive timeslots
hc8_violated(C) :- 
    course(C),
    assign(C, _, _, T1),
    assign(C, _, _, T2),
    assign(C, _, _, T3),
    three_consecutive(T1, T2, T3).

% Constraint: No three consecutive classes for same course
:- hc8_violated(C).
