% ========================================
% HC5: ROOM TYPE CONSTRAINT
% ========================================
% Room type must match course requirements (e.g., labs need lab rooms)

% Constraint: Room type must match course requirement
hc5_violated(C, R) :- 
    assign(C, P, R, T),
    course_info(C, _, _, _, _, _, ReqType),
    room_info(R, _, _, _, RoomType),
    ReqType != RoomType.

% No assignments with mismatched room types
:- hc5_violated(C, R).
