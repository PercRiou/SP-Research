% ========================================
% HC6: TIMESLOT DURATION CONSTRAINT
% ========================================
% Class must be assigned to a timeslot with the correct duration

% Timeslot duration (in hours) - Define in main scheduling.lp if needed
% Example:
% timeslot_duration("T001", 6).
% timeslot_duration("T002", 6).

% Constraint: Duration must match course requirement (only if timeslot_duration is defined)
hc6_violated(C, T) :- 
    assign(C, P, R, T),
    course_info(C, _, _, Duration, _, _, _),
    timeslot_duration(T, TDuration),
    Duration != TDuration.

% No assignments with mismatched duration
:- hc6_violated(C, T).
