% ========================================
% SC1: PROFESSOR PREFERRED TIMESLOT SOFT CONSTRAINT
% ========================================
% Preference: Assign professors to their preferred timeslots

% Violation: Professor assigned outside preferred times
sc1_violation(P, C, R, T) :- 
    assign(C, P, R, T),
    not prof_pref_time(P, T, 1).

% Count SC1 violations
sc1_total_violations(0) :- not sc1_violation(_, _, _, _).
sc1_total_violations(N) :- N = #count { P, C, R, T : sc1_violation(P, C, R, T) }, N > 0.
