% ========================================
% HC8: NO THREE CONSECUTIVE CLASS SCHEDULES
% ========================================
% Three consecutive class schedules are not allowed (for students)
% REQUIRES: course_section(CourseID, SectionID) to be defined in main scheduling file
% REQUIRES: consecutive_timeslot(T1, T2) to be defined in main scheduling file

% Students have course (only defined if course_section exists)
student_has_course(S, C) :- course_section(C, S).

% Count consecutive courses for a section (only applies if prerequisites exist)
hc8_violated(S) :- 
    student_has_course(S, C1),
    student_has_course(S, C2),
    student_has_course(S, C3),
    assign(C1, _, _, T1),
    assign(C2, _, _, T2),
    assign(C3, _, _, T3),
    consecutive_timeslot(T1, T2),
    consecutive_timeslot(T2, T3),
    C1 != C2, C2 != C3, C1 != C3.

% Constraint: No three consecutive classes
:- hc8_violated(S).
