% ========================================
% HC4: ROOM CAPACITY CONSTRAINT
% ========================================
% Room capacity must accommodate course enrollment

% Constraint: Room must have sufficient capacity
hc4_violated(C, R) :- 
    assign(C, P, R, T),
    course_info(C, _, _, _, Students, _, _),
    room_info(R, _, Capacity, _, _),
    Capacity < Students.

% No assignments violating room capacity
:- hc4_violated(C, R).
