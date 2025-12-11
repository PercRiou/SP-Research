% ========================================
% SC2: PROFESSOR TEACHING LOAD SOFT CONSTRAINT
% ========================================
% Preference: Respect professor maximum teaching units (27 units)

% Check if professor exceeds max units
prof_exceeds_max(P) :-
    professor_info(P, _, _, MaxUnits),
    prof_total_units(P, TotalUnits),
    TotalUnits > MaxUnits.

% Violation: Each unit above max is a violation
sc2_violation_count(P, Excess) :-
    prof_exceeds_max(P),
    professor_info(P, _, _, MaxUnits),
    prof_total_units(P, TotalUnits),
    Excess = TotalUnits - MaxUnits.

% Count SC2 violations
sc2_total_violations(0) :- not sc2_violation_count(_, _).
sc2_total_violations(N) :- N = #sum { Excess, P : sc2_violation_count(P, Excess) }, N > 0.
