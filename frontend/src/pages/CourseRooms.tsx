import { useEffect, useMemo, useState } from 'react'
import { Plus, Trash2, Building, BookOpen, Check, X } from 'lucide-react'
import { courseAPI, roomAPI, courseRoomAPI, CourseRoomAssignment, CourseWithRoomCount } from '../api/endpoints'
import { Course, Room } from '../api/types'

type MeetingType = 'lecture' | 'lab' | 'any'

export default function CourseRooms() {
  // Lookup data
  const [courses, setCourses] = useState<Course[]>([])
  const [rooms, setRooms] = useState<Room[]>([])
  
  // Course room assignments overview
  const [coursesWithRooms, setCoursesWithRooms] = useState<CourseWithRoomCount[]>([])
  
  // Current selection
  const [selectedCourseId, setSelectedCourseId] = useState<number | null>(null)
  const [selectedMeetingType, setSelectedMeetingType] = useState<MeetingType>('any')
  
  // Assignments for selected course
  const [assignments, setAssignments] = useState<CourseRoomAssignment[]>([])
  
  // UI state
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState('')
  const [successMsg, setSuccessMsg] = useState('')
  
  // Modal for adding rooms
  const [showAddModal, setShowAddModal] = useState(false)
  const [addMeetingType, setAddMeetingType] = useState<MeetingType>('any')
  const [addRoomIds, setAddRoomIds] = useState<number[]>([])
  const [addIsPreferred, setAddIsPreferred] = useState(false)

  // Search/filter
  const [courseSearch, setCourseSearch] = useState('')

  const normalizeList = (data: any): any[] => {
    if (!data) return []
    if (Array.isArray(data)) return data
    if (Array.isArray(data.items)) return data.items
    return []
  }

  useEffect(() => {
    void loadInitialData()
  }, [])

  useEffect(() => {
    if (selectedCourseId) {
      void loadAssignments(selectedCourseId)
    } else {
      setAssignments([])
    }
  }, [selectedCourseId])

  const loadInitialData = async () => {
    try {
      setIsLoading(true)
      setError('')
      const [courseData, roomData, coursesWithRoomsData] = await Promise.all([
        courseAPI.list(0, 5000),
        roomAPI.list(0, 500),
        courseRoomAPI.getCoursesWithRoomAssignments(),
      ])
      setCourses(normalizeList(courseData) as Course[])
      setRooms(normalizeList(roomData) as Room[])
      setCoursesWithRooms(coursesWithRoomsData)
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to load data')
    } finally {
      setIsLoading(false)
    }
  }

  const loadAssignments = async (courseId: number) => {
    try {
      setIsLoading(true)
      setError('')
      const data = await courseRoomAPI.list({ course_id: courseId })
      setAssignments(data)
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to load room assignments')
    } finally {
      setIsLoading(false)
    }
  }

  const refreshCoursesWithRooms = async () => {
    try {
      const data = await courseRoomAPI.getCoursesWithRoomAssignments()
      setCoursesWithRooms(data)
    } catch {
      // Silently fail
    }
  }

  const handleDeleteAssignment = async (id: number) => {
    if (!window.confirm('Remove this room assignment?')) return
    try {
      setIsLoading(true)
      await courseRoomAPI.delete(id)
      setSuccessMsg('Room assignment removed')
      setTimeout(() => setSuccessMsg(''), 3000)
      if (selectedCourseId) {
        await loadAssignments(selectedCourseId)
      }
      await refreshCoursesWithRooms()
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to delete assignment')
    } finally {
      setIsLoading(false)
    }
  }

  const handleClearAllRooms = async () => {
    if (!selectedCourseId) return
    if (!window.confirm('Remove ALL room assignments for this course?')) return
    try {
      setIsLoading(true)
      await courseRoomAPI.clearCourseRooms(selectedCourseId)
      setSuccessMsg('All room assignments cleared')
      setTimeout(() => setSuccessMsg(''), 3000)
      setAssignments([])
      await refreshCoursesWithRooms()
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to clear assignments')
    } finally {
      setIsLoading(false)
    }
  }

  const handleBulkAssign = async () => {
    if (!selectedCourseId || addRoomIds.length === 0) return
    try {
      setIsLoading(true)
      await courseRoomAPI.bulkAssign({
        course_id: selectedCourseId,
        meeting_type: addMeetingType,
        room_ids: addRoomIds,
        is_preferred: addIsPreferred,
      })
      setSuccessMsg(`Added ${addRoomIds.length} room(s)`)
      setTimeout(() => setSuccessMsg(''), 3000)
      setShowAddModal(false)
      setAddRoomIds([])
      await loadAssignments(selectedCourseId)
      await refreshCoursesWithRooms()
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to assign rooms')
    } finally {
      setIsLoading(false)
    }
  }

  // Toggle preferred status
  const handleTogglePreferred = async (assignment: CourseRoomAssignment) => {
    try {
      setIsLoading(true)
      await courseRoomAPI.update(assignment.course_room_id, {
        is_preferred: !assignment.is_preferred,
      })
      if (selectedCourseId) {
        await loadAssignments(selectedCourseId)
      }
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to update assignment')
    } finally {
      setIsLoading(false)
    }
  }

  // Memoized data
  const roomsById = useMemo(() => {
    return Object.fromEntries(rooms.map((r) => [r.id, r])) as Record<number, Room>
  }, [rooms])

  const coursesById = useMemo(() => {
    return Object.fromEntries(courses.map((c) => [c.id, c])) as Record<number, Course>
  }, [courses])

  const selectedCourse = selectedCourseId ? coursesById[selectedCourseId] : null

  // Filter courses by search
  const filteredCoursesWithRooms = useMemo(() => {
    if (!courseSearch.trim()) return coursesWithRooms
    const lower = courseSearch.toLowerCase()
    return coursesWithRooms.filter(
      (c) =>
        c.course_code.toLowerCase().includes(lower) ||
        c.course_name.toLowerCase().includes(lower)
    )
  }, [coursesWithRooms, courseSearch])

  // Filter assignments by meeting type
  const filteredAssignments = useMemo(() => {
    if (selectedMeetingType === 'any') return assignments
    return assignments.filter((a) => a.meeting_type === selectedMeetingType || a.meeting_type === 'any')
  }, [assignments, selectedMeetingType])

  // Available rooms for adding (exclude already assigned for same meeting type)
  const availableRoomsForAdd = useMemo(() => {
    const assignedRoomIds = new Set(
      assignments
        .filter((a) => a.meeting_type === addMeetingType || a.meeting_type === 'any' || addMeetingType === 'any')
        .map((a) => a.room_id)
    )
    return rooms.filter((r) => !assignedRoomIds.has(r.id))
  }, [rooms, assignments, addMeetingType])

  return (
    <div className="p-6 space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Course Room Assignments</h1>
          <p className="text-gray-600 mt-1">
            Assign specific rooms to courses to limit scheduling options. Courses without assignments can use any compatible room.
          </p>
        </div>
      </div>

      {error && (
        <div className="bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded-lg">
          {error}
          <button onClick={() => setError('')} className="ml-2 text-red-500 hover:text-red-700">
            ×
          </button>
        </div>
      )}

      {successMsg && (
        <div className="bg-green-50 border border-green-200 text-green-700 px-4 py-3 rounded-lg">
          {successMsg}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Left panel: Course list */}
        <div className="lg:col-span-1 bg-white rounded-xl shadow-sm border border-gray-200 overflow-hidden">
          <div className="p-4 border-b border-gray-200 bg-gray-50">
            <h2 className="font-semibold text-gray-800 flex items-center gap-2">
              <BookOpen size={18} />
              Courses
            </h2>
            <input
              type="text"
              placeholder="Search courses..."
              value={courseSearch}
              onChange={(e) => setCourseSearch(e.target.value)}
              className="mt-2 w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
            />
          </div>
          <div className="max-h-[600px] overflow-y-auto">
            {isLoading && filteredCoursesWithRooms.length === 0 ? (
              <div className="p-4 text-center text-gray-500">Loading...</div>
            ) : filteredCoursesWithRooms.length === 0 ? (
              <div className="p-4 text-center text-gray-500">No courses found</div>
            ) : (
              <ul className="divide-y divide-gray-100">
                {filteredCoursesWithRooms.map((course) => (
                  <li
                    key={course.course_id}
                    onClick={() => setSelectedCourseId(course.course_id)}
                    className={`p-3 cursor-pointer hover:bg-gray-50 transition-colors ${
                      selectedCourseId === course.course_id ? 'bg-blue-50 border-l-4 border-blue-500' : ''
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <div>
                        <div className="font-medium text-gray-900">{course.course_code}</div>
                        <div className="text-sm text-gray-500 truncate max-w-[200px]">{course.course_name}</div>
                      </div>
                      <div className="text-right">
                        {course.uses_all_rooms ? (
                          <span className="text-xs text-gray-400 bg-gray-100 px-2 py-1 rounded">All rooms</span>
                        ) : (
                          <span className="text-xs text-blue-600 bg-blue-100 px-2 py-1 rounded font-medium">
                            {course.assigned_room_count} room(s)
                          </span>
                        )}
                        {course.is_lab && (
                          <div className="text-xs text-purple-600 mt-1">Lab course</div>
                        )}
                      </div>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>

        {/* Right panel: Room assignments for selected course */}
        <div className="lg:col-span-2 bg-white rounded-xl shadow-sm border border-gray-200 overflow-hidden">
          {!selectedCourse ? (
            <div className="flex items-center justify-center h-[400px] text-gray-500">
              <div className="text-center">
                <Building size={48} className="mx-auto mb-4 text-gray-300" />
                <p>Select a course to manage room assignments</p>
              </div>
            </div>
          ) : (
            <>
              <div className="p-4 border-b border-gray-200 bg-gray-50">
                <div className="flex items-center justify-between">
                  <div>
                    <h2 className="font-semibold text-gray-800 flex items-center gap-2">
                      <Building size={18} />
                      {selectedCourse.course_code} - Room Assignments
                    </h2>
                    <p className="text-sm text-gray-500 mt-1">{selectedCourse.course_name}</p>
                    <div className="flex gap-4 text-xs text-gray-500 mt-2">
                      <span>Lecture: {selectedCourse.lecture_hours || 0}h</span>
                      <span>Lab: {selectedCourse.lab_hours || 0}h</span>
                    </div>
                  </div>
                  <div className="flex gap-2">
                    <button
                      onClick={() => {
                        setAddMeetingType('any')
                        setAddRoomIds([])
                        setAddIsPreferred(false)
                        setShowAddModal(true)
                      }}
                      className="flex items-center gap-2 px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition-colors"
                    >
                      <Plus size={16} />
                      Add Rooms
                    </button>
                    {assignments.length > 0 && (
                      <button
                        onClick={handleClearAllRooms}
                        className="flex items-center gap-2 px-4 py-2 bg-red-100 text-red-700 rounded-lg hover:bg-red-200 transition-colors"
                      >
                        <Trash2 size={16} />
                        Clear All
                      </button>
                    )}
                  </div>
                </div>

                {/* Meeting type filter */}
                <div className="mt-4 flex gap-2">
                  {(['any', 'lecture', 'lab'] as MeetingType[]).map((type) => (
                    <button
                      key={type}
                      onClick={() => setSelectedMeetingType(type)}
                      className={`px-3 py-1.5 text-sm rounded-lg transition-colors ${
                        selectedMeetingType === type
                          ? 'bg-blue-600 text-white'
                          : 'bg-gray-100 text-gray-700 hover:bg-gray-200'
                      }`}
                    >
                      {type === 'any' ? 'All Types' : type.charAt(0).toUpperCase() + type.slice(1)}
                    </button>
                  ))}
                </div>
              </div>

              <div className="max-h-[500px] overflow-y-auto">
                {filteredAssignments.length === 0 ? (
                  <div className="p-8 text-center text-gray-500">
                    <Building size={32} className="mx-auto mb-3 text-gray-300" />
                    <p>No room assignments for this course.</p>
                    <p className="text-sm mt-1">This course can use any compatible room during scheduling.</p>
                  </div>
                ) : (
                  <table className="w-full">
                    <thead className="bg-gray-50 text-left text-xs text-gray-500 uppercase tracking-wider">
                      <tr>
                        <th className="px-4 py-3">Room</th>
                        <th className="px-4 py-3">Type</th>
                        <th className="px-4 py-3">Meeting Type</th>
                        <th className="px-4 py-3">Preferred</th>
                        <th className="px-4 py-3">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-gray-100">
                      {filteredAssignments.map((assignment) => {
                        const room = roomsById[assignment.room_id]
                        return (
                          <tr key={assignment.course_room_id} className="hover:bg-gray-50">
                            <td className="px-4 py-3">
                              <div className="font-medium text-gray-900">
                                {room?.room_code || assignment.room_code || `Room #${assignment.room_id}`}
                              </div>
                              {assignment.room_name && (
                                <div className="text-sm text-gray-500">
                                  {assignment.room_name}
                                </div>
                              )}
                            </td>
                            <td className="px-4 py-3">
                              <span
                                className={`text-xs px-2 py-1 rounded ${
                                  room?.is_lab || assignment.room_is_lab
                                    ? 'bg-purple-100 text-purple-700'
                                    : 'bg-gray-100 text-gray-700'
                                }`}
                              >
                                {room?.is_lab || assignment.room_is_lab ? 'Lab' : 'Lecture'}
                              </span>
                            </td>
                            <td className="px-4 py-3">
                              <span
                                className={`text-xs px-2 py-1 rounded ${
                                  assignment.meeting_type === 'lecture'
                                    ? 'bg-blue-100 text-blue-700'
                                    : assignment.meeting_type === 'lab'
                                    ? 'bg-purple-100 text-purple-700'
                                    : 'bg-gray-100 text-gray-700'
                                }`}
                              >
                                {assignment.meeting_type === 'any' ? 'Any' : assignment.meeting_type}
                              </span>
                            </td>
                            <td className="px-4 py-3">
                              <button
                                onClick={() => handleTogglePreferred(assignment)}
                                className={`p-1.5 rounded transition-colors ${
                                  assignment.is_preferred
                                    ? 'bg-green-100 text-green-600 hover:bg-green-200'
                                    : 'bg-gray-100 text-gray-400 hover:bg-gray-200'
                                }`}
                                title={assignment.is_preferred ? 'Preferred room' : 'Not preferred'}
                              >
                                {assignment.is_preferred ? <Check size={16} /> : <X size={16} />}
                              </button>
                            </td>
                            <td className="px-4 py-3">
                              <button
                                onClick={() => handleDeleteAssignment(assignment.course_room_id)}
                                className="p-1.5 text-red-500 hover:bg-red-100 rounded transition-colors"
                                title="Remove assignment"
                              >
                                <Trash2 size={16} />
                              </button>
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                )}
              </div>
            </>
          )}
        </div>
      </div>

      {/* Add Rooms Modal */}
      {showAddModal && selectedCourse && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50">
          <div className="bg-white rounded-xl shadow-xl max-w-lg w-full mx-4 max-h-[80vh] flex flex-col">
            <div className="p-4 border-b border-gray-200">
              <h3 className="text-lg font-semibold">Add Room Assignments</h3>
              <p className="text-sm text-gray-500 mt-1">
                Select rooms for {selectedCourse.course_code}
              </p>
            </div>

            <div className="p-4 space-y-4 flex-1 overflow-y-auto">
              {/* Meeting type selector */}
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-2">Meeting Type</label>
                <div className="flex gap-2">
                  {(['any', 'lecture', 'lab'] as MeetingType[]).map((type) => (
                    <button
                      key={type}
                      onClick={() => setAddMeetingType(type)}
                      className={`px-4 py-2 text-sm rounded-lg transition-colors ${
                        addMeetingType === type
                          ? 'bg-blue-600 text-white'
                          : 'bg-gray-100 text-gray-700 hover:bg-gray-200'
                      }`}
                    >
                      {type === 'any' ? 'Any' : type.charAt(0).toUpperCase() + type.slice(1)}
                    </button>
                  ))}
                </div>
              </div>

              {/* Preferred checkbox */}
              <div className="flex items-center gap-2">
                <input
                  type="checkbox"
                  id="addIsPreferred"
                  checked={addIsPreferred}
                  onChange={(e) => setAddIsPreferred(e.target.checked)}
                  className="w-4 h-4 rounded border-gray-300 text-blue-600 focus:ring-blue-500"
                />
                <label htmlFor="addIsPreferred" className="text-sm text-gray-700">
                  Mark as preferred rooms
                </label>
              </div>

              {/* Room selection */}
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-2">
                  Select Rooms ({addRoomIds.length} selected)
                </label>
                <div className="border border-gray-200 rounded-lg max-h-[300px] overflow-y-auto">
                  {availableRoomsForAdd.length === 0 ? (
                    <div className="p-4 text-center text-gray-500 text-sm">
                      All rooms are already assigned for this meeting type.
                    </div>
                  ) : (
                    <ul className="divide-y divide-gray-100">
                      {availableRoomsForAdd.map((room) => (
                        <li key={room.id} className="hover:bg-gray-50">
                          <label className="flex items-center gap-3 p-3 cursor-pointer">
                            <input
                              type="checkbox"
                              checked={addRoomIds.includes(room.id)}
                              onChange={(e) => {
                                if (e.target.checked) {
                                  setAddRoomIds([...addRoomIds, room.id])
                                } else {
                                  setAddRoomIds(addRoomIds.filter((id) => id !== room.id))
                                }
                              }}
                              className="w-4 h-4 rounded border-gray-300 text-blue-600 focus:ring-blue-500"
                            />
                            <div className="flex-1">
                              <div className="font-medium text-gray-900">{room.room_code}</div>
                            </div>
                            <span
                              className={`text-xs px-2 py-1 rounded ${
                                room.is_lab ? 'bg-purple-100 text-purple-700' : 'bg-gray-100 text-gray-700'
                              }`}
                            >
                              {room.is_lab ? 'Lab' : 'Lecture'} | Cap: {room.capacity || '?'}
                            </span>
                          </label>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            </div>

            <div className="p-4 border-t border-gray-200 flex justify-end gap-3">
              <button
                onClick={() => setShowAddModal(false)}
                className="px-4 py-2 text-gray-700 bg-gray-100 rounded-lg hover:bg-gray-200 transition-colors"
              >
                Cancel
              </button>
              <button
                onClick={handleBulkAssign}
                disabled={addRoomIds.length === 0 || isLoading}
                className="px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {isLoading ? 'Adding...' : `Add ${addRoomIds.length} Room(s)`}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
