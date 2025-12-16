% ========================================
% HC11: MULTIPLE SECTIONS FOR LARGE COURSES
% ========================================
% Courses exceeding room capacity must have two or more sections

% Find maximum room capacity
max_room_capacity(MaxCap) :- MaxCap = #max { Cap : room_info(R, _, Cap, _, _) }.

% Course exceeds maximum capacity
course_exceeds_capacity(C) :- 
    course_info(C, _, _, _, Students, _, _),
    max_room_capacity(MaxCap),
    Students > MaxCap.

% Course has multiple sections requirement
% If a course exceeds max capacity, it must be assigned at least 2 times
hc11_violated(C) :- 
    course_exceeds_capacity(C),
    #count { P, R, T : assign(C, P, R, T) } != 2.

% Constraint: Large courses must have multiple sections (exactly 2)
:- hc11_violated(C).
