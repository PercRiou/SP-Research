% ========================================
% HC9: NO TWO CONSECUTIVE LABORATORY CLASSES
% ========================================
% Two consecutive laboratory classes are not allowed
% REQUIRES: course_section(CourseID, SectionID) to be defined in main scheduling file
% REQUIRES: consecutive_timeslot(T1, T2) to be defined in main scheduling file

% Laboratory course
is_lab_course(C) :- course_info(C, _, _, _, _, 1, _).

% Check for consecutive lab classes (for a student section - only if course_section exists)
hc9_violated(S) :- 
    student_has_course(S, C1),
    student_has_course(S, C2),
    is_lab_course(C1),
    is_lab_course(C2),
    assign(C1, _, _, T1),
    assign(C2, _, _, T2),
    consecutive_timeslot(T1, T2),
    C1 != C2.

% Constraint: No consecutive lab classes
:- hc9_violated(S).
