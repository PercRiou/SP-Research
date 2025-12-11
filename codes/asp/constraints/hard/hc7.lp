% ========================================
% HC7: NO THREE CONSECUTIVE CLASSES FOR PROFESSOR
% ========================================
% Professors must not have three consecutive classes
% Note: Requires consecutive_timeslot(T1, T2) to be defined in main file

% Define consecutive timeslots (if not defined elsewhere)
% consecutive_timeslot(T1, T2) :- 
%     timeslot_info(T1, Day, _, EndTime1),
%     timeslot_info(T2, Day, EndTime1, _).

% Professor teaches in timeslot
prof_teaches_in(P, T) :- assign(C, P, R, T).

% Three consecutive classes (only applies if consecutive_timeslot is defined)
hc7_violated :- 
    prof_teaches_in(P, T1),
    prof_teaches_in(P, T2),
    prof_teaches_in(P, T3),
    consecutive_timeslot(T1, T2),
    consecutive_timeslot(T2, T3).

% Constraint: No three consecutive classes
:- hc7_violated.
