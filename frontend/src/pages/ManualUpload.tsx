import { useState, useEffect, useMemo } from 'react'
import { uploadAPI, violationAPI } from '../api/endpoints'
import { formatPhilippineDateTime } from '../utils/philippineTime'
import { useUIStore } from '../store'

export default function ManualUpload() {
	const [file, setFile] = useState<File | null>(null)
	const [academicYear, setAcademicYear] = useState(new Date().getFullYear())
	const [semester, setSemester] = useState(1)
	const [uploadedBy, setUploadedBy] = useState('')
	const [isUploading, setIsUploading] = useState(false)
	const [uploads, setUploads] = useState<any[]>([])
	const [sumRulePenalties, setSumRulePenalties] = useState<number | null>(null)
	const [selectedUploadId, setSelectedUploadId] = useState<number | null>(null)

	const { addNotification } = useUIStore()

	useEffect(() => {
		loadUploads()
		loadRules()
	}, [])

	const loadRules = async () => {
		try {
			// Reuse the same CSR modeling used for solver runs:
			// sum penalty points for thesis rules (HC*/SC*), then maxPenalty = scheduleCount * sumRulePenalties.
			const rules = await violationAPI.list(0, 1000)
			const thesisRules = (rules || []).filter(
				(r: any) => typeof r?.rule_code === 'string' && (r.rule_code.startsWith('HC') || r.rule_code.startsWith('SC'))
			)
			const sum = thesisRules.reduce((acc: number, r: any) => acc + Number(r?.penalty_points ?? 0), 0)
			setSumRulePenalties(Number.isFinite(sum) ? sum : 0)
		} catch (err: any) {
			console.error('Failed to load violation rules', err)
			// Keep UI functional even if rules fetch fails.
			setSumRulePenalties(0)
		}
	}

	const loadUploads = async () => {
		try {
			const resp = await uploadAPI.listUploads(0, 50)
			setUploads(resp.items || resp || [])
		} catch (err: any) {
			console.error('Failed to load uploads', err)
		}
	}

	const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
		const f = e.target.files?.[0] ?? null
		setFile(f)
	}

	const handleUpload = async () => {
		if (!file) {
			addNotification?.('error', 'Please select a file to upload')
			return
		}
		setIsUploading(true)
		try {
			await uploadAPI.upload(file, {
				academic_year: academicYear,
				semester,
				uploaded_by: uploadedBy,
			})
			addNotification?.('success', 'File uploaded successfully')
			setFile(null)
			setUploadedBy('')
			loadUploads()
		} catch (err: any) {
			console.error('Upload failed', err)
			addNotification?.('error', err?.message || 'Upload failed')
		} finally {
			setIsUploading(false)
		}
	}

	const selectedUpload = useMemo(() => {
		if (selectedUploadId == null) return null
		return uploads.find((u) => u.upload_id === selectedUploadId) || null
	}, [selectedUploadId, uploads])

	const computeMetrics = (u: any) => {
		const scheduleCount = Number(u?.total_entries ?? 0)
		const totalPenalty = Number(u?.total_penalty_points ?? 0)
		const sumPen = Number(sumRulePenalties ?? 0)
		const maxPenalty = Math.max(0, scheduleCount * sumPen)
		const points = Math.max(0, maxPenalty - totalPenalty)
		let csr = 0
		if (scheduleCount === 0) csr = 0
		else if (maxPenalty <= 0) csr = 100
		else csr = Math.max(0, Math.min(100, ((maxPenalty - totalPenalty) / maxPenalty) * 100))
		return { scheduleCount, totalPenalty, maxPenalty, points, csr }
	}

	return (
		<div className="space-y-6">
			<div className="card">
				<h1 className="text-2xl font-bold mb-4">📤 Manual Schedule Upload</h1>

				<div className="grid grid-cols-1 md:grid-cols-4 gap-4 mb-4">
					<div>
						<label className="block text-sm font-medium text-gray-700 mb-2">File</label>
						<input id="upload-input" type="file" accept=".csv,.xlsx" onChange={handleFileChange} className="w-full" />
					</div>

					<div>
						<label className="block text-sm font-medium text-gray-700 mb-2">School Year (Start Year)</label>
						<input type="number" value={academicYear} onChange={(e) => setAcademicYear(parseInt(e.target.value))} className="w-full px-3 py-2 border rounded" />
					</div>

					<div>
						<label className="block text-sm font-medium text-gray-700 mb-2">Semester</label>
						<select value={semester} onChange={(e) => setSemester(parseInt(e.target.value))} className="w-full px-3 py-2 border rounded">
							<option value={1}>First Semester</option>
							<option value={2}>Second Semester</option>
						</select>
					</div>

					<div>
						<label className="block text-sm font-medium text-gray-700 mb-2">Uploaded By</label>
						<input type="text" value={uploadedBy} onChange={(e) => setUploadedBy(e.target.value)} placeholder="Your name or username" className="w-full px-3 py-2 border rounded" />
					</div>
				</div>

				<div className="flex gap-3 items-center mb-6">
					<button onClick={handleUpload} disabled={isUploading} className="btn btn-primary">
						{isUploading ? 'Uploading...' : 'Upload and Validate'}
					</button>

					<div className="text-sm text-gray-600">Accepted formats: <strong>CSV</strong> or <strong>Excel (.xlsx)</strong></div>
				</div>

				<div className="mb-6">
					<h3 className="font-semibold mb-2">Upload Format (CSV example)</h3>

					<div className="overflow-x-auto bg-gray-100 p-3 rounded">
						<table className="min-w-full text-sm">
							<thead>
								<tr className="text-left text-gray-700 border-b">
									<th className="px-3 py-2">course_code</th>
									<th className="px-3 py-2">professor_id</th>
									<th className="px-3 py-2">section_id</th>
									<th className="px-3 py-2">room_code</th>
									<th className="px-3 py-2">day_of_week</th>
									<th className="px-3 py-2">start_time</th>
									<th className="px-3 py-2">end_time</th>
									<th className="px-3 py-2">meeting_type</th>
								</tr>
							</thead>
							<tbody>
								<tr className="border-b">
									<td className="px-3 py-2">CS101</td>
									<td className="px-3 py-2">1</td>
									<td className="px-3 py-2">A</td>
									<td className="px-3 py-2">A101</td>
									<td className="px-3 py-2">Monday</td>
									<td className="px-3 py-2">09:00</td>
									<td className="px-3 py-2">10:30</td>
									<td className="px-3 py-2">lecture</td>
								</tr>
								<tr className="border-b">
									<td className="px-3 py-2">CS101</td>
									<td className="px-3 py-2">1</td>
									<td className="px-3 py-2">A</td>
									<td className="px-3 py-2">LAB01</td>
									<td className="px-3 py-2">Wednesday</td>
									<td className="px-3 py-2">14:00</td>
									<td className="px-3 py-2">15:30</td>
									<td className="px-3 py-2">lab</td>
								</tr>
							</tbody>
						</table>
					</div>

					<p className="text-sm text-gray-500 mt-2">Notes: column headers are required. Times should be in HH:MM 24-hour format. <strong>meeting_type</strong> must be either <em>lecture</em> or <em>lab</em>. Use CSV column order as shown above.</p>
				</div>

				<div>
					<h3 className="font-semibold mb-2">Recent Uploads</h3>
					{selectedUpload ? (
						<div className="mb-4 p-3 bg-gray-50 rounded border">
							<div className="flex flex-wrap items-center justify-between gap-3">
								<div className="text-sm text-gray-700">
									<span className="font-semibold">Selected Upload:</span> #{selectedUpload.upload_id} — {selectedUpload.filename}
								</div>
								<button className="btn" onClick={() => setSelectedUploadId(null)}>
									Clear
								</button>
							</div>
							{(() => {
								const m = computeMetrics(selectedUpload)
								return (
									<div className="grid grid-cols-1 md:grid-cols-5 gap-3 mt-3 text-sm">
										<div className="p-2 bg-white rounded border">
											<div className="text-gray-500">Points</div>
											<div className="font-semibold">{m.points.toLocaleString()}</div>
										</div>
										<div className="p-2 bg-white rounded border">
											<div className="text-gray-500">CSR</div>
											<div className="font-semibold">{m.csr.toFixed(2)}%</div>
										</div>
										<div className="p-2 bg-white rounded border">
											<div className="text-gray-500">Entries</div>
											<div className="font-semibold">{m.scheduleCount.toLocaleString()}</div>
										</div>
										<div className="p-2 bg-white rounded border">
											<div className="text-gray-500">Violations</div>
											<div className="font-semibold">{Number(selectedUpload.total_violations ?? 0).toLocaleString()}</div>
										</div>
										<div className="p-2 bg-white rounded border">
											<div className="text-gray-500">Penalty</div>
											<div className="font-semibold">{m.totalPenalty.toLocaleString()}</div>
										</div>
									</div>
								)
							})()}
							{sumRulePenalties == null ? (
								<div className="text-xs text-gray-500 mt-2">Loading scoring rules…</div>
							) : (
								<div className="text-xs text-gray-500 mt-2">
									CSR uses thesis rule penalties (HC*/SC*) and your upload’s total penalty points.
								</div>
							)}
						</div>
					) : null}
					{uploads.length === 0 ? (
						<p className="text-gray-500">No uploads yet.</p>
					) : (
						<div className="overflow-x-auto">
							<table className="w-full">
								<thead className="bg-gray-100">
									<tr>
										<th className="px-3 py-2 text-left">ID</th>
										<th className="px-3 py-2 text-left">Filename</th>
										<th className="px-3 py-2 text-left">Uploaded By</th>
										<th className="px-3 py-2 text-left">School Year</th>
										<th className="px-3 py-2 text-left">Semester</th>
										<th className="px-3 py-2 text-left">Status</th>
										<th className="px-3 py-2 text-left">Points</th>
										<th className="px-3 py-2 text-left">CSR</th>
										<th className="px-3 py-2 text-left">Uploaded At</th>
									</tr>
								</thead>
								<tbody>
									{uploads.map((u) => (
										(() => {
											const m = computeMetrics(u)
											const isSelected = selectedUploadId === u.upload_id
											return (
												<tr
													key={u.upload_id}
													className={`border-t hover:bg-gray-50 cursor-pointer ${isSelected ? 'bg-gray-50' : ''}`}
													onClick={() => setSelectedUploadId(u.upload_id)}
												>
												<td className="px-3 py-2">{u.upload_id}</td>
												<td className="px-3 py-2">{u.filename}</td>
												<td className="px-3 py-2">{u.uploaded_by || '-'}</td>
												<td className="px-3 py-2">
													{typeof u.academic_year === 'number' ? `${u.academic_year}-${u.academic_year + 1}` : (u.academic_year || '-')}
												</td>
												<td className="px-3 py-2">{u.semester}</td>
												<td className="px-3 py-2">{u.validation_status || '-'}</td>
												<td className="px-3 py-2">{m.points.toLocaleString()}</td>
												<td className="px-3 py-2">{m.csr.toFixed(2)}%</td>
												<td className="px-3 py-2">{formatPhilippineDateTime(u.upload_timestamp)}</td>
											</tr>
										)
									})()
									))}
								</tbody>
							</table>
						</div>
					)}
				</div>
			</div>
		</div>
	)
}
