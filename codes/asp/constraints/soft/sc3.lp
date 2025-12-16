% ========================================
% SC3: CUSTODIAN AVAILABILITY SOFT CONSTRAINT
% ========================================
% Preference: Respect custodian availability when assigning rooms
% Custodians should be available for the rooms and timeslots assigned

% Get the custodian for each room assignment
room_needs_custodian(R, T, Cust) :-
    assign(C, P, R, T),
    room_custodian(R, Cust).

% Violation: Room used when custodian is not available
sc3_violation(R, T, Cust) :- 
    room_needs_custodian(R, T, Cust),
    not custodian_avail(Cust, T).

% Count SC3 violations
sc3_total_violations(0) :- not sc3_violation(_, _, _).
sc3_total_violations(N) :- N = #count { R, T, Cust : sc3_violation(R, T, Cust) }, N > 0.
