% Test minimal model
course(C001). course(C002). course(C003).
professor(P001). professor(P002). professor(P003).
room(R001). room(R002). room(R003).
timeslot(T001). timeslot(T002). timeslot(T003). timeslot(T004). timeslot(T005).

course_info(C001, "Differential Equations", 3, 6, 30, 0, regular).
course_info(C002, "Integral", 3, 6, 25, 0, regular).
course_info(C003, "Networks", 2, 3, 20, 1, lab).

professor_info(P001, "Engr. Pio", 6, 27).
professor_info(P002, "Engr. Owen", 6, 27).
professor_info(P003, "Engr. Keanu", 6, 27).

can_teach(P001, C001). can_teach(P001, C002).
can_teach(P002, C002). can_teach(P002, C003).
can_teach(P003, C001). can_teach(P003, C003).

room_info(R001, "D313", 40, 0, regular).
room_info(R002, "D314", 35, 0, regular).
room_info(R003, "Eleclab", 20, 1, lab).

room_avail(R001, T001). room_avail(R001, T002). room_avail(R001, T003). room_avail(R001, T004). room_avail(R001, T005).
room_avail(R002, T001). room_avail(R002, T002). room_avail(R002, T003). room_avail(R002, T004). room_avail(R002, T005).
room_avail(R003, T001). room_avail(R003, T003). room_avail(R003, T005).

timeslot_info(T001, "Monday", "09:00", "11:00").
timeslot_info(T002, "Monday", "11:00", "13:00").
timeslot_info(T003, "Tuesday", "09:00", "11:00").
timeslot_info(T004, "Tuesday", "11:00", "13:00").
timeslot_info(T005, "Wednesday", "09:00", "11:00").

% Simple choice rule
{assign(C, P, R, T) : can_teach(P, C), room_avail(R, T)} = 1 :- course(C).

#show assign/4.
