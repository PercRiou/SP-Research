% ========================================
% HC17: STANDARD DAY-PAIRING PATTERNS
% ========================================
% Classes must follow standard day-pairing patterns (MW, TTH, etc.)

% Define valid day patterns
valid_day_pattern("MW").
valid_day_pattern("TTH").
valid_day_pattern("FRI").
valid_day_pattern("SAT").
valid_day_pattern("SUN").

% Get day pattern for timeslot
timeslot_day_pattern(T, Day) :- timeslot_info(T, Day, _, _).

% Constraint: Assigned timeslot must have valid day pattern
hc17_violated(C, T) :- 
    assign(C, P, R, T),
    timeslot_day_pattern(T, Day),
    not valid_day_pattern(Day).

% No assignments with invalid day patterns
:- hc17_violated(C, T).
