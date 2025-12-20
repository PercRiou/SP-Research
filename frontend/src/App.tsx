import { BrowserRouter as Router, Routes, Route, Navigate } from 'react-router-dom'
import Layout from './components/Layout'
import Dashboard from './pages/Dashboard'
import Departments from './pages/Departments'
import Professors from './pages/Professors'
import Rooms from './pages/Rooms'
import Courses from './pages/Courses'
import CourseOfferings from './pages/CourseOfferings'
import Timeslots from './pages/Timeslots'
import Curriculum from './pages/Curriculum'
import Scheduler from './pages/Scheduler'
import Schedules from './pages/Schedules'
import ManualUpload from './pages/ManualUpload'
import Custodians from './pages/Custodians'
import ViolationRules from './pages/ViolationRules'
import ProfessorTimeslots from './pages/ProfessorTimeslots'
import CourseTimeslots from './pages/CourseTimeslots'

function App() {
  return (
    <Router>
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
          <Route path="curriculum" element={<Curriculum />} />
          
          {/* Scheduling Routes */}
          <Route path="scheduler" element={<Scheduler />} />
          <Route path="schedules" element={<Schedules />} />
          <Route path="manual-upload" element={<ManualUpload />} />

          {/* Constraints & Scoring */}
          <Route path="custodians" element={<Custodians />} />
          <Route path="violation-rules" element={<ViolationRules />} />
          <Route path="professor-timeslots" element={<ProfessorTimeslots />} />
          <Route path="course-timeslots" element={<CourseTimeslots />} />
          
          {/* Fallback */}
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </Router>
  )
}

export default App
