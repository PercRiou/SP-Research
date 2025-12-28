% ========================================
% CLASS SCHEDULING SYSTEM IN ASP
% Answer Set Programming Approach
% ========================================
% Facts and basic rules for scheduling
% Hard and soft constraints are included separately

% ========================================
% 1. FACTS - DOMAIN DEFINITIONS
% ========================================

% Courses
course("C001"). course("C002"). course("C003").

% Professors  
professor("P001"). professor("P002"). professor("P003").

% Rooms
room("R001"). room("R002"). room("R003").

% Timeslots
timeslot("T001"). timeslot("T002"). timeslot("T003"). timeslot("T004"). timeslot("T005").

% ========================================
% 2. COURSE INFORMATION
% ========================================

% course_info(CourseID, Name, Units, Duration, Students, IsLab, RequiredRoomType)
course_info("C001", "Differential Equations", 3, 6, 30, 0, "lec").
course_info("C002", "Integral Calculus", 3, 6, 25, 0, "lec").
course_info("C003", "Networks", 2, 3, 20, 1, "lab").

% ========================================
% 3. PROFESSOR INFORMATION
% ========================================

% professor_info(ProfID, Name, MinUnits, MaxUnits)
professor_info("P001", "Engr. Pio", 6, 27).
professor_info("P002", "Engr. Owen", 6, 27).
professor_info("P003", "Engr. Keanu", 6, 27).

% can_teach(ProfID, CourseID)
can_teach("P001", "C001"). can_teach("P001", "C002").
can_teach("P002", "C002"). can_teach("P002", "C003").
can_teach("P003", "C001"). can_teach("P003", "C003").

% prof_pref_time(ProfID, TimeslotID, Preference)
prof_pref_time("P001", "T001", 1). prof_pref_time("P001", "T003", 1). prof_pref_time("P001", "T005", 1).
prof_pref_time("P002", "T002", 1). prof_pref_time("P002", "T004", 1).
prof_pref_time("P003", "T001", 1). prof_pref_time("P003", "T003", 1).

% ========================================
% 4. ROOM INFORMATION
% ========================================

% room_info(RoomID, Name, Capacity, IsLab, RoomType)
room_info("R001", "D314", 40, 0, "lec").
room_info("R002", "D315", 35, 0, "lec").
room_info("R003", "Electronics Lab", 20, 1, "lab").

% room_avail(RoomID, TimeslotID) - Room is available at timeslot
room_avail("R001", "T001"). room_avail("R001", "T002"). room_avail("R001", "T003"). room_avail("R001", "T004"). room_avail("R001", "T005").
room_avail("R002", "T001"). room_avail("R002", "T002"). room_avail("R002", "T003"). room_avail("R002", "T004"). room_avail("R002", "T005").
room_avail("R003", "T001"). room_avail("R003", "T003"). room_avail("R003", "T005").

% ========================================
% 5. TIMESLOT INFORMATION
% ========================================

% timeslot_info(TimeslotID, Day, StartTime, EndTime)
timeslot_info("T001", "MW", "09:00", "11:00").
timeslot_info("T002", "MW", "11:00", "13:00").
timeslot_info("T003", "TTH", "09:00", "11:00").
timeslot_info("T004", "TTH", "11:00", "13:00").
timeslot_info("T005", "FRI", "09:00", "11:00").

% Timeslot duration in hours (for HC6)
timeslot_duration("T001", 6).
timeslot_duration("T002", 6).
timeslot_duration("T003", 6).
timeslot_duration("T004", 6).
timeslot_duration("T005", 3).

% Consecutive timeslots (for HC7, HC8, HC9)
consecutive_timeslot("T001", "T002").
consecutive_timeslot("T003", "T004").

% ========================================
% 5B. CUSTODIAN INFORMATION
% ========================================

% Custodians
custodian("CUST001"). custodian("CUST002").

% custodian_info(CustodianID, Name)
custodian_info("CUST001", "Juan Dela Cruz").
custodian_info("CUST002", "Maria Santos").

% room_custodian(RoomID, CustodianID) - Custodian assigned to room
room_custodian("R001", "CUST001").
room_custodian("R002", "CUST001").
room_custodian("R003", "CUST002").

% custodian_avail(CustodianID, TimeslotID) - Custodian available at timeslot
custodian_avail("CUST001", "T001"). custodian_avail("CUST001", "T002"). custodian_avail("CUST001", "T003").
custodian_avail("CUST002", "T001"). custodian_avail("CUST002", "T003"). custodian_avail("CUST002", "T005").

% ========================================
% 6. DECISION RULES - TRY ALL POSSIBILITIES
% ========================================

% assign(Course, Professor, Room, Timeslot) - Try all valid combinations
{assign(C, P, R, T) : can_teach(P, C), room_avail(R, T)} = 1 :- course(C).

% ========================================
% 7. DERIVED FACTS
% ========================================

% Get units for assignment
assign_units(C, P, R, T, U) :- assign(C, P, R, T), course_info(C, _, U, _, _, _, _).

% Get professor's total units (handle 0 units case)
prof_total_units(P, 0) :- professor(P), not assign(_, P, _, _).
prof_total_units(P, U) :- professor(P), assign(_, P, _, _), U = #sum { Units, C, R, T : assign_units(C, P, R, T, Units) }.

% Get students count
assign_students(C, P, R, T, S) :- assign(C, P, R, T), course_info(C, _, _, _, S, _, _).

% Room capacity check
room_can_fit(R, C) :- 
    room_info(R, _, Cap, _, _),
    course_info(C, _, _, _, S, _, _),
    Cap >= S.

% ========================================
% 8. INCLUDE CONSTRAINT FILES
% ========================================

#include "constraints/hard/hc1.lp".
#include "constraints/hard/hc2.lp".
#include "constraints/hard/hc3.lp".
#include "constraints/hard/hc4.lp".
#include "constraints/hard/hc5.lp".
#include "constraints/hard/hc6.lp".
#include "constraints/hard/hc7.lp".
#include "constraints/hard/hc8.lp".
#include "constraints/hard/hc9.lp".
#include "constraints/hard/hc10.lp".
#include "constraints/hard/hc11.lp".
#include "constraints/hard/hc12.lp".
#include "constraints/hard/hc13.lp".
#include "constraints/hard/hc14.lp".
#include "constraints/hard/hc15.lp".
#include "constraints/hard/hc16.lp".
#include "constraints/hard/hc17.lp".
#include "constraints/hard/hc18.lp".

#include "constraints/soft/sc1.lp".
#include "constraints/soft/sc2.lp".
#include "constraints/soft/sc3.lp".
#include "constraints/soft/weight_config.lp".

% ========================================
% 9. DISPLAY RULES FOR OUTPUT
% ========================================

#show assign/4.
#show prof_total_units/2.
