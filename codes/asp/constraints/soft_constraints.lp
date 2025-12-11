% ============================================================
% SOFT CONSTRAINTS (SC) - OPTIMIZATION CRITERIA
% These constraints define preferences and optimization goals
% Violations are penalized but don't invalidate the solution
% ============================================================

% ------------------------------------------------------------
% SC1: INSTRUCTOR TIME PREFERENCES
% Prefer to schedule courses at instructor's preferred times
% Weight: 5 (moderate importance)
% ------------------------------------------------------------

% Penalty for NOT scheduling at preferred time
:~ assigned(C, D, P, R), teaches(I, C), prefers_time(I, D, P).
   [-5@4, C, D, P, I]

% Penalty for scheduling at preferred time (inverted logic for minimization)
% If we want to MAXIMIZE preference satisfaction:
preference_satisfied(I, C) :- assigned(C, D, P, R), teaches(I, C), prefers_time(I, D, P).

:~ teaches(I, C), prefers_time(I, D, P), not preference_satisfied(I, C).
   [5@4, C, I]

% ------------------------------------------------------------
% SC2: AVOID INSTRUCTOR UNPREFERRED DAYS
% Avoid scheduling instructors on days they prefer to avoid
% Weight: 8 (high importance)
% ------------------------------------------------------------

:~ assigned(C, D, P, R), teaches(I, C), avoids_day(I, D).
   [8@5, C, I, D]

% ------------------------------------------------------------
% SC3: MINIMIZE DAILY WORKLOAD VARIATION FOR INSTRUCTORS
% Prefer balanced distribution of courses across the week
% Weight: 3 (low-moderate importance)
% ------------------------------------------------------------

% Count courses per instructor per day
instructor_courses_on_day(I, D, N) :- instructor(I), day(D),
   N = #count{ C : assigned(C, D, P, R), teaches(I, C) }.

% Penalize days with multiple courses for same instructor
:~ instructor_courses_on_day(I, D, N), N > 1.
   [3*(N-1)@2, I, D]

% ------------------------------------------------------------
% SC4: COMPACT SCHEDULE - MINIMIZE GAPS
% Prefer courses scheduled close together (fewer gaps in the day)
% Weight: 4 (moderate importance)
% ------------------------------------------------------------

% Simplified approach: penalize large spreads between first and last class
has_class(D, P) :- assigned(C, D, P, R).

% Penalize days with classes spread far apart
:~ has_class(D, P1), has_class(D, P2), P2 > P1 + 3, not has_class(D, P1+1), not has_class(D, P1+2).
   [4@3, D, gap]

% ------------------------------------------------------------
% SC5: ROOM UTILIZATION EFFICIENCY
% Prefer using rooms close to their capacity requirement
% Weight: 2 (low importance)
% ------------------------------------------------------------

% Calculate room waste (excess capacity)
room_waste(C, R, Waste) :- assigned(C, D, P, R),
   capacity(R, RoomCap),
   requires_capacity(C, ReqCap),
   Waste = RoomCap - ReqCap.

% Penalize large waste
:~ room_waste(C, R, Waste), Waste > 10.
   [2*((Waste-10)/10)@1, C, R]

% ------------------------------------------------------------
% SC6: AVOID EARLY MORNING AND LATE AFTERNOON
% Prefer mid-day scheduling (periods 2-6)
% Weight: 3 (low-moderate importance)
% ------------------------------------------------------------

% Penalty for very early (period 1) or very late (periods 7-8)
:~ assigned(C, D, 1, R).
   [3@2, C, early]

:~ assigned(C, D, P, R), P >= 7.
   [3@2, C, late, P]

% ------------------------------------------------------------
% SC7: SPREAD COURSES ACROSS THE WEEK
% Avoid scheduling too many courses on the same day
% Weight: 4 (moderate importance)
% ------------------------------------------------------------

courses_per_day(D, Count) :- day(D), Count = #count{ C : assigned(C, D, P, R) }.

% Penalize days with many courses
:~ courses_per_day(D, Count), Count > 3.
   [4*(Count-3)@3, D]

% ------------------------------------------------------------
% SC8: MINIMIZE ROOM CHANGES FOR INSTRUCTORS
% Prefer instructors to teach in fewer different rooms
% Weight: 2 (low importance)
% ------------------------------------------------------------

instructor_uses_room(I, R) :- teaches(I, C), assigned(C, D, P, R).
room_count(I, N) :- instructor(I), N = #count{ R : instructor_uses_room(I, R) }.

% Penalize using more than 2 rooms
:~ room_count(I, N), N > 2.
   [2*(N-2)@1, I]

% ------------------------------------------------------------
% SC9: STUDENT GROUP CONSECUTIVE CLASSES
% Slight penalty for student groups having classes in consecutive periods
% (to allow break time)
% Weight: 2 (low importance)
% ------------------------------------------------------------

group_consecutive(G, D, P) :- 
   must_take(G, C1), must_take(G, C2),
   C1 != C2,
   assigned(C1, D, P1, R1), duration(C1, Dur1),
   assigned(C2, D, P2, R2),
   P2 = P1 + Dur1,
   P = P2.

:~ group_consecutive(G, D, P).
   [2@1, G, D, P]

% ------------------------------------------------------------
% SC10: PREFER POPULAR TIME SLOTS
% Prefer certain time slots (e.g., Tuesday-Thursday, mid-morning)
% Weight: 1 (very low importance)
% ------------------------------------------------------------

popular_slot(tuesday, 3).
popular_slot(tuesday, 4).
popular_slot(thursday, 3).
popular_slot(thursday, 4).
popular_slot(wednesday, 2).
popular_slot(wednesday, 3).

% Reward (negative penalty) for using popular slots
:~ assigned(C, D, P, R), popular_slot(D, P).
   [-1@1, C, D, P, popular]

% ------------------------------------------------------------
% SC11: MINIMIZE BUILDING TRANSITIONS FOR STUDENT GROUPS
% If rooms were in different buildings, minimize transitions
% Weight: 3 (low-moderate importance)
% ------------------------------------------------------------

% Example: Define buildings (if applicable)
% building(room_a101, building_a).
% building(room_a102, building_a).
% building(room_b201, building_b).
% building(room_b202, building_b).
% building(lab_c301, building_c).

% building_change(G, D) :-
%    must_take(G, C1), must_take(G, C2),
%    C1 != C2,
%    assigned(C1, D, P1, R1), assigned(C2, D, P2, R2),
%    building(R1, B1), building(R2, B2),
%    B1 != B2.

% :~ building_change(G, D).
%    [3@2, G, D, building]

% ------------------------------------------------------------
% SC12: BALANCED WEEKLY SCHEDULE
% Prefer even distribution of courses across weekdays
% Weight: 3 (low-moderate importance)
% ------------------------------------------------------------

% Calculate standard deviation or range of courses per day
% Simplified: penalize if some days have 0 courses while others are full

empty_day(D) :- day(D), not assigned(_, D, _, _).

:~ empty_day(D), courses_per_day(D2, Count), Count > 2, D != D2.
   [3@2, D, imbalance]

% ------------------------------------------------------------
% OPTIMIZATION STATEMENT
% ------------------------------------------------------------

% The #minimize statements are implicit through the weak constraints (:~)
% Priorities are indicated by @N notation where higher N = higher priority
% Priority levels used:
%   @5 - Critical preferences (avoid unpreferred days)
%   @4 - High importance (instructor preferences)
%   @3 - Moderate importance (compactness, day spread)
%   @2 - Low-moderate importance (early/late avoidance, gaps)
%   @1 - Low importance (room utilization, room changes)

% ============================================================
% NOTES ON WEAK CONSTRAINTS
% ============================================================
% Syntax: :~ body. [weight@priority, terms]
% - Weight: penalty value (higher = worse)
% - Priority: optimization level (higher = more important)
% - Terms: for identification in output
% 
% ASP solver will minimize the weighted sum of violated weak constraints,
% prioritizing higher priority levels first.
% ============================================================
