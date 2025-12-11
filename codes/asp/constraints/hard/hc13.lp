% ========================================
% HC13: PROFESSOR TIMESLOT RESTRICTIONS
% ========================================
% Professors must not be scheduled in these specific timeslot/s

% Professor restricted timeslots (needs to be defined in main file)
% prof_restricted_time(ProfID, TimeslotID)
% Example: prof_restricted_time("P001", "T005").

% Constraint: Professors cannot teach during restricted times
hc13_violated(P, T) :- 
    assign(C, P, R, T),
    prof_restricted_time(P, T).

% No assignments violating professor time restrictions
:- hc13_violated(P, T).
