% ========================================
% WEIGHT CONFIGURATION FOR SOFT CONSTRAINTS
% ========================================
% Define weights for each soft constraint violation

% Weights (higher = more important to minimize)
weight(sc1, 10).   % Professor preferred time: weight = 10
weight(sc2, 15).  % Professor teaching load: weight = 15 (more critical)
weight(sc3, 1).   % Room availability: weight = 1

% Total cost calculation
% cost = (sc1_violations * weight_sc1) + (sc2_violations * weight_sc2) + (sc3_violations * weight_sc3)

% Calculate total weighted violations
total_weighted_violations(Cost) :-
    sc1_total_violations(SC1),
    sc2_total_violations(SC2),
    sc3_total_violations(SC3),
    weight(sc1, W1),
    weight(sc2, W2),
    weight(sc3, W3),
    Cost = (SC1 * W1) + (SC2 * W2) + (SC3 * W3).

% Minimize the total weighted violations
#minimize { Cost : total_weighted_violations(Cost) }.
