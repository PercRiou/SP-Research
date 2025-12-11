% ========================================
% HC1: COURSE ASSIGNMENT CONSTRAINT
% ========================================
% Each course must be assigned to exactly one (professor, room, timeslot)
% This is already enforced in the choice rule in scheduling.lp

% HC1_satisfied constraint (for verification)
hc1_violated :- course(C), #count { P, R, T : assign(C, P, R, T) } != 1.

% All courses must have exactly one assignment
:- hc1_violated.
