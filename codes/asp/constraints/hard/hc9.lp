% ========================================
% HC9: NO TWO CONSECUTIVE LABORATORY CLASSES
% ========================================
% Two consecutive laboratory classes are not allowed
% Lab courses cannot be scheduled in consecutive timeslots
% REQUIRES: consecutive_timeslot(T1, T2) to be defined in main scheduling file

% Laboratory course
is_lab_course(C) :- course_info(C, _, _, _, _, 1, _).

% Check if a lab course has classes in consecutive timeslots
hc9_violated(C) :- 
    is_lab_course(C),
    assign(C, _, _, T1),
    assign(C, _, _, T2),
    consecutive_timeslot(T1, T2),
    T1 != T2.

% Constraint: No consecutive lab classes
:- hc9_violated(C).
