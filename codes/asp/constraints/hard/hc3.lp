% ========================================
% HC3: ROOM CONFLICT CONSTRAINT
% ========================================
% No room can host two courses at the same time

% Check for conflicts: two courses assigned to same room and overlapping times
% Simplified: same timeslot means conflict
room_conflict :- 
    assign(C1, P1, R, T),
    assign(C2, P2, R, T),
    C1 < C2.

% Constraint: No room conflicts allowed
:- room_conflict.
