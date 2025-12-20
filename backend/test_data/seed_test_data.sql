-- Test Data Setup Script
-- This script populates the database with minimal test data for testing manual upload and scheduler

SET NAMES utf8mb4;
SET CHARACTER SET utf8mb4;
SET FOREIGN_KEY_CHECKS = 0;

-- Clear existing test data (optional - comment out to preserve)
DELETE FROM schedule_violations;
DELETE FROM generated_schedules;
DELETE FROM manual_schedule_uploads;
DELETE FROM professor_timeslots;
DELETE FROM course_timeslots;
DELETE FROM course_offerings;
DELETE FROM course_departments;
DELETE FROM courses;
DELETE FROM room_department;
DELETE FROM rooms;
DELETE FROM custodians;
DELETE FROM curriculum_versions;
DELETE FROM professors;
DELETE FROM departments;

SET FOREIGN_KEY_CHECKS = 1;

-- ============================================================================
-- DEPARTMENTS
-- ============================================================================
INSERT INTO departments (department_id, department_code, department_name, description)
VALUES 
  (1, 'CS', 'Computer Science', 'Department of Computer Science'),
  (2, 'MATH', 'Mathematics', 'Department of Mathematics'),
  (3, 'PHY', 'Physics', 'Department of Physics');

-- ============================================================================
-- CUSTODIANS
-- ============================================================================
INSERT INTO custodians (custodian_id, employee_id, first_name, last_name, work_start_time, work_end_time)
VALUES 
  (1, 'CST001', 'John', 'Smith', '07:00:00', '15:00:00'),
  (2, 'CST002', 'Maria', 'Garcia', '08:00:00', '16:00:00');

-- ============================================================================
-- ROOMS
-- ============================================================================
INSERT INTO rooms (room_id, room_code, room_name, capacity, is_lab, custodian_id)
VALUES 
  (1, 'A101', 'Lecture Hall A101', 100, 0, 1),
  (2, 'A102', 'Lecture Hall A102', 75, 0, 1),
  (3, 'LAB01', 'Computer Lab 1', 30, 1, 2),
  (4, 'LAB02', 'Computer Lab 2', 30, 1, 2);

-- ============================================================================
-- ROOM_DEPARTMENT Assignments
-- ============================================================================
INSERT INTO room_department (room_id, department_id, is_primary)
VALUES 
  (1, 1, 1),  -- A101 -> CS
  (2, 2, 1),  -- A102 -> MATH
  (3, 1, 1),  -- LAB01 -> CS
  (4, 1, 0);  -- LAB02 -> CS

-- ============================================================================
-- TIMESLOTS
-- ============================================================================
INSERT IGNORE INTO timeslots (day_of_week, start_time, end_time, duration_hours, is_blocked)
VALUES 
  ('Monday', '09:00:00', '10:30:00', 1.5, 0),
  ('Monday', '10:45:00', '12:15:00', 1.5, 0),
  ('Monday', '13:00:00', '14:30:00', 1.5, 0),
  ('Monday', '14:45:00', '16:15:00', 1.5, 0),
  ('Tuesday', '09:00:00', '10:30:00', 1.5, 0),
  ('Tuesday', '10:45:00', '12:15:00', 1.5, 0),
  ('Tuesday', '13:00:00', '14:30:00', 1.5, 0),
  ('Tuesday', '14:45:00', '16:15:00', 1.5, 0),
  ('Wednesday', '09:00:00', '10:30:00', 1.5, 0),
  ('Wednesday', '10:45:00', '12:15:00', 1.5, 0),
  ('Wednesday', '13:00:00', '14:30:00', 1.5, 0),
  ('Wednesday', '14:45:00', '16:15:00', 1.5, 0),
  ('Thursday', '09:00:00', '10:30:00', 1.5, 0),
  ('Thursday', '10:45:00', '12:15:00', 1.5, 0),
  ('Thursday', '13:00:00', '14:30:00', 1.5, 0),
  ('Thursday', '14:45:00', '16:15:00', 1.5, 0),
  ('Friday', '09:00:00', '10:30:00', 1.5, 0),
  ('Friday', '10:45:00', '12:15:00', 1.5, 0),
  ('Friday', '13:00:00', '14:30:00', 1.5, 0),
  ('Friday', '14:45:00', '16:15:00', 1.5, 0);

-- ============================================================================
-- PROFESSORS
-- ============================================================================
INSERT INTO professors (professor_id, employee_id, first_name, last_name, department_id, max_teaching_units, min_teaching_units, max_consecutive_classes)
VALUES 
  (1, 'PROF001', 'Alice', 'Johnson', 1, 15, 8, 3),
  (2, 'PROF002', 'Bob', 'Wilson', 1, 12, 6, 3),
  (3, 'PROF003', 'Carol', 'Davis', 2, 15, 8, 2);

-- ============================================================================
-- COURSES
-- ============================================================================
INSERT INTO courses (course_id, course_code, course_name, year_level, is_lab, units, lecture_hours, lab_hours, description)
VALUES 
  (1, 'CS101', 'Introduction to Computer Science', 1, 0, 3, 45, 0, 'Fundamentals of programming'),
  (2, 'CS102', 'Programming Lab I', 1, 1, 2, 0, 30, 'Hands-on programming lab'),
  (3, 'MATH101', 'Calculus I', 1, 0, 4, 60, 0, 'Differential calculus');

-- ============================================================================
-- COURSE_DEPARTMENT Assignments
-- ============================================================================
INSERT INTO course_departments (course_id, department_id, is_primary)
VALUES 
  (1, 1, 1),  -- CS101 -> CS
  (2, 1, 1),  -- CS102 -> CS
  (3, 2, 1);  -- MATH101 -> MATH

-- ============================================================================
-- CURRICULUM_VERSIONS
-- ============================================================================
INSERT INTO curriculum_versions (curriculum_version_id, department_id, version_year, applicable_years, active_from, active_until, description)
VALUES 
  (1, 1, 2024, '1,2,3,4', '2024-09-01', '2025-08-31', 'Computer Science 2024-2025'),
  (2, 2, 2024, '1,2,3,4', '2024-09-01', '2025-08-31', 'Mathematics 2024-2025');

-- ============================================================================
-- COURSE_OFFERINGS
-- ============================================================================
INSERT INTO course_offerings (offering_id, course_id, professor_id, curriculum_version_id, academic_year, semester, section_id, expected_student_count)
VALUES 
  (1, 1, 1, 1, 2024, 1, 'A', 30),
  (2, 2, 2, 1, 2024, 1, 'A', 25),
  (3, 3, 3, 2, 2024, 1, 'A', 35);

-- ============================================================================
-- COURSE_TIMESLOTS (required timeslots for courses)
-- ============================================================================
INSERT INTO course_timeslots (course_id, timeslot_id, meeting_type, is_required)
VALUES 
  (1, 1, 'lecture', 1),   -- CS101 on Monday 09:00
  (2, 6, 'lab', 1),        -- CS102 on Tuesday 10:45
  (3, 10, 'lecture', 1);   -- MATH101 on Wednesday 10:45

-- ============================================================================
-- PROFESSOR_TIMESLOTS (professor preferences/constraints)
-- ============================================================================
INSERT INTO professor_timeslots (professor_id, timeslot_id, constraint_type, notes)
VALUES 
  (1, 1, 'preferred', 'Prefers morning classes');  -- PROF001 prefers Monday 09:00

-- ============================================================================
-- VIOLATION RULES (seeded with penalties)
-- ============================================================================
INSERT INTO violation_rules (rule_code, rule_name, constraint_type, description, penalty_points)
VALUES 
  ('HR001', 'Room Capacity Exceeded', 'hard', 'Course exceeds room capacity', 50),
  ('HR002', 'Professor Double-Booked', 'hard', 'Professor assigned to two courses at same time', 75),
  ('HR003', 'Room Double-Booked', 'hard', 'Room assigned to two courses at same time', 75),
  ('HR004', 'Professor Forbidden Timeslot', 'hard', 'Professor scheduled on a forbidden timeslot', 50),
  ('HR005', 'Course Timeslot Restriction', 'hard', 'Course scheduled outside allowed/required timeslot', 50),
  ('SR001', 'Professor Preference Violation', 'soft', 'Professor scheduled outside preferred timeslot', 10),
  ('SR002', 'Room Preference Violation', 'soft', 'Room not primary for department', 5);

COMMIT;
