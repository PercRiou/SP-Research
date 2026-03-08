import { BrowserRouter as Router, Routes, Route, Navigate } from 'react-router-dom'
import Layout from './components/Layout'
import Toast from './components/Toast'
import Dashboard from './pages/Dashboard'
import Departments from './pages/Departments'
import Professors from './pages/Professors'
import Rooms from './pages/Rooms'
import Courses from './pages/Courses'
import CourseOfferings from './pages/CourseOfferings'
import Timeslots from './pages/Timeslots'
import Scheduler from './pages/Scheduler'
import Schedules from './pages/Schedules'
import ManualUpload from './pages/ManualUpload'
import ManualReconstruct from './pages/ManualReconstruct'
import Custodians from './pages/Custodians'
import ViolationRules from './pages/ViolationRules'
import ProfessorTimeslots from './pages/ProfessorTimeslots'
import CourseTimeslots from './pages/CourseTimeslots'
import CourseRooms from './pages/CourseRooms'

function App() {
  return (
    <Router>
      <Toast />
      <Routes>
        <Route path="/" element={<Layout />}>
          <Route index element={<Dashboard />} />
          
          {/* Master Data Routes */}
          <Route path="departments" element={<Departments />} />
          <Route path="professors" element={<Professors />} />
          <Route path="rooms" element={<Rooms />} />
          <Route path="courses" element={<Courses />} />
          <Route path="offerings" element={<CourseOfferings />} />
          <Route path="timeslots" element={<Timeslots />} />
          
          {/* Scheduling Routes */}
          <Route path="scheduler" element={<Scheduler />} />
          <Route path="schedules" element={<Schedules />} />
          <Route path="manual-checker" element={<ManualUpload />} />
          <Route path="manual-reconstruct" element={<ManualReconstruct />} />
          <Route path="manual-upload" element={<Navigate to="/manual-checker" replace />} />

          {/* Constraints & Scoring */}
          <Route path="custodians" element={<Custodians />} />
          <Route path="violation-rules" element={<ViolationRules />} />
          <Route path="professor-timeslots" element={<ProfessorTimeslots />} />
          <Route path="course-timeslots" element={<CourseTimeslots />} />
          <Route path="course-rooms" element={<CourseRooms />} />
          
          {/* Fallback */}
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </Router>
  )
}

export default App
