% ========================================
% HC18: SECTION/STUDENT GROUP OVERLAP CONSTRAINT
% ========================================
% Students in the same section cannot have two classes at the same time
% This prevents scheduling conflicts for student groups

% A section conflict occurs when two different courses are assigned to the
% same timeslot and share the same section/student group
% course_section(CourseID, SectionID) defines which section a course belongs to

section_conflict :- 
    assign(C1, P1, R1, T),
    assign(C2, P2, R2, T),
    C1 < C2,
    course_section(C1, S),
    course_section(C2, S).

% Constraint: No section conflicts allowed
:- section_conflict.

