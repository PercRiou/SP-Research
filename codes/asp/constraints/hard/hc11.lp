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

% Course has multiple sections (needs to be defined)
% course_section_count(CourseID, Count)
% For now, we mark violation if a large course is scheduled without sections

hc11_violated(C) :- 
    course_exceeds_capacity(C),
    #count { P, R, T : assign(C, P, R, T) } < 2.

% Constraint: Large courses must have multiple sections
:- hc11_violated(C).
