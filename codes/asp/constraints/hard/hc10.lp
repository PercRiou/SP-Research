% ========================================
% HC10: PROFESSOR MASTERY CONSTRAINT
% ========================================
% Professors must only teach courses included in their mastery

% This constraint is already partially enforced in the choice rule 
% by using can_teach(P, C) predicate

% Verify no assignment violates professor mastery
hc10_violated(C, P) :- 
    assign(C, P, R, T),
    not can_teach(P, C).

% Constraint: Only allow professors to teach courses in their mastery
:- hc10_violated(C, P).
