% ========================================
% HC12: ACTIVITY PERIOD RESTRICTION
% ========================================
% Classes are not allowed during activity periods

% Activity period timeslots (needs to be defined in main file)
% activity_period(TimeslotID)
% Example: activity_period("T_ACTIVITY").

% Constraint: No classes during activity periods
hc12_violated(C, T) :- 
    assign(C, P, R, T),
    activity_period(T).

% No assignments during activity periods
:- hc12_violated(C, T).
