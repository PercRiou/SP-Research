% ========================================
% HC14: LOCKED PROFESSOR CONSTRAINT
% ========================================
% There are courses locked to a specific professor

% Locked professor assignments (needs to be defined in main file)
% course_locked_professor(CourseID, ProfessorID)
% Example: course_locked_professor("C001", "P001").

% Constraint: Course must be assigned to locked professor
hc14_violated(C) :- 
    course_locked_professor(C, LockedP),
    assign(C, P, R, T),
    P != LockedP.

% No violations of locked professor assignments
:- hc14_violated(C).
