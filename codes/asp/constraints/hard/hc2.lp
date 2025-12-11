% ========================================
% HC2: PROFESSOR TIME CONFLICT CONSTRAINT
% ========================================
% No professor can teach two courses at the same time

% Check for conflicts: two courses assigned to same professor and overlapping times
% Simplified: same timeslot means conflict
prof_time_conflict :- 
    assign(C1, P, R1, T),
    assign(C2, P, R2, T),
    C1 < C2.

% Constraint: No professor time conflicts allowed
:- prof_time_conflict.
