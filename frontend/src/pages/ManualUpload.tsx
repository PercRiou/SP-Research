import { useState, useEffect, useMemo, useRef } from 'react'
import { uploadAPI, violationAPI } from '../api/endpoints'
import { formatPhilippineDateTime } from '../utils/philippineTime'
import { useUIStore } from '../store'
import { CheckCircle, FileText } from 'lucide-react'

export default function ManualUpload() {
	const [files, setFiles] = useState<File[]>([])
	const [isDragOver, setIsDragOver] = useState(false)
	const [academicYear, setAcademicYear] = useState(new Date().getFullYear())
	const [semester, setSemester] = useState(1)
	const [uploadedBy, setUploadedBy] = useState('')
	const [isUploading, setIsUploading] = useState(false)
	const [uploads, setUploads] = useState<any[]>([])
	const [sumRulePenalties, setSumRulePenalties] = useState<number | null>(null)
	const [selectedUploadId, setSelectedUploadId] = useState<number | null>(null)
	const [showViolationsModal, setShowViolationsModal] = useState(false)
	const [violationsLoading, setViolationsLoading] = useState(false)
	const [violationsData, setViolationsData] = useState<any>(null)

	const fileInputRef = useRef<HTMLInputElement | null>(null)

	const { addNotification } = useUIStore()

	useEffect(() => {
		loadUploads()
		loadRules()
	}, [])

	const loadRules = async () => {
		try {
			const rules = await violationAPI.list(0, 1000)
			const thesisRules = (rules || []).filter(
				(r: any) => typeof r?.rule_code === 'string' && (r.rule_code.startsWith('HC') || r.rule_code.startsWith('SC'))
			)
			const sum = thesisRules.reduce((acc: number, r: any) => acc + Number(r?.penalty_points ?? 0), 0)
			setSumRulePenalties(Number.isFinite(sum) ? sum : 0)
		} catch (err: any) {
			console.error('Failed to load violation rules', err)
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

	const appendFiles = (incoming: File[]) => {
		if (!incoming.length) return
		setFiles((prev) => {
			const map = new Map<string, File>()
			for (const f of prev) map.set(`${f.name}|${f.size}|${f.lastModified}`, f)
			for (const f of incoming) map.set(`${f.name}|${f.size}|${f.lastModified}`, f)
			return Array.from(map.values())
		})
	}

	const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
		const incoming = Array.from(e.target.files || [])
		appendFiles(incoming)
		e.currentTarget.value = ''
	}

	const openFilePicker = () => {
		fileInputRef.current?.click()
	}

	const removeFile = (idx: number) => {
		setFiles((prev) => prev.filter((_, i) => i !== idx))
	}

	const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
		e.preventDefault()
		setIsDragOver(false)
		appendFiles(Array.from(e.dataTransfer.files || []))
	}

	const handleDragOver = (e: React.DragEvent<HTMLDivElement>) => {
		e.preventDefault()
		setIsDragOver(true)
	}

	const handleDragLeave = (e: React.DragEvent<HTMLDivElement>) => {
		e.preventDefault()
		setIsDragOver(false)
	}

	const handleUpload = async () => {
		if (!files.length) {
			addNotification?.('error', 'Please select one or more files to upload')
			return
		}
		setIsUploading(true)
		try {
			let success = 0
			let failed = 0
			for (const f of files) {
				try {
					await uploadAPI.upload(f, {
						academic_year: academicYear,
						semester,
						uploaded_by: uploadedBy,
					})
					success += 1
				} catch {
					failed += 1
				}
			}
			if (success > 0) addNotification?.('success', `Uploaded ${success} file(s) successfully`)
			if (failed > 0) addNotification?.('error', `Failed to upload ${failed} file(s)`)
			setFiles([])
			setUploadedBy('')
			loadUploads()
		} catch (err: any) {
			console.error('Upload failed', err)
			addNotification?.('error', err?.message || 'Upload failed')
		} finally {
			setIsUploading(false)
		}
	}

	const openViolations = async (uploadId: number) => {
		try {
			setViolationsLoading(true)
			const data = await uploadAPI.getUploadViolations(uploadId)
			setViolationsData(data)
			setShowViolationsModal(true)
		} catch (err: any) {
			addNotification?.('error', err?.response?.data?.detail || 'Failed to load violations')
		} finally {
			setViolationsLoading(false)
		}
	}

	const selectedUpload = useMemo(() => {
		if (selectedUploadId == null) return null
		return uploads.find((u) => u.upload_id === selectedUploadId) || null
	}, [selectedUploadId, uploads])

	const computeMetrics = (u: any) => {
		const scheduleCount = Number(u?.total_entries ?? 0)
		const totalPenalty = Number(u?.total_penalty_points ?? 0)
		const hardCount = Number(u?.hard_violation_count ?? 0)
		const softCount = Number(u?.soft_violation_count ?? Math.max(0, Number(u?.total_violations ?? 0) - hardCount))

		const sumPen = Number(sumRulePenalties ?? 0)
		const maxPenalty = Math.max(0, scheduleCount * sumPen)
		const points = Math.max(0, maxPenalty - totalPenalty)

		if (scheduleCount <= 0) {
			return { scheduleCount, totalPenalty, maxPenalty, points, csr: 0, hardCount, softCount }
		}

		const hardRate = hardCount / scheduleCount
		const softRate = softCount / scheduleCount
		const penaltyRate = totalPenalty / Math.max(1, scheduleCount * 10)

		let csr = 100
		csr -= hardRate * 100
		csr -= softRate * 25
		csr -= penaltyRate * 25
		csr = Math.max(0, Math.min(100, csr))

		return { scheduleCount, totalPenalty, maxPenalty, points, csr, hardCount, softCount }
	}

	return (
		<div className="space-y-6">
			<div className="card">
				<h1 className="text-2xl font-bold mb-4">📤 Manual Schedule Upload</h1>

				<div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-4">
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

				<div className="mb-4">
					<label className="block text-sm font-medium text-gray-700 mb-2">Upload Schedule File</label>
					<div
						onDrop={handleDrop}
						onDragOver={handleDragOver}
						onDragLeave={handleDragLeave}
						onClick={openFilePicker}
						onKeyDown={(e) => {
							if (e.key === 'Enter' || e.key === ' ') {
								e.preventDefault()
								openFilePicker()
							}
						}}
						role="button"
						tabIndex={0}
						className={`w-full border-2 border-dashed rounded-xl p-10 text-sm min-h-56 transition-colors duration-150 cursor-pointer ${isDragOver ? 'border-blue-500 bg-blue-50' : 'border-gray-300 bg-gray-50 hover:bg-gray-100'}`}
					>
						<div className="h-full flex flex-col items-center justify-center text-center">
							<FileText className="h-14 w-14 text-gray-300 mb-4" />
							<div className="text-base font-medium text-gray-800 mb-1">Drop your schedule file here</div>
							<div className="text-xs text-gray-500">or click to browse</div>
							<div className="text-xs text-gray-400 mt-3">Supports Excel (.xlsx, .xls) and CSV</div>
							<input ref={fileInputRef} id="upload-input" type="file" multiple accept=".csv,.xlsx,.xls" onChange={handleFileChange} className="hidden" />
						</div>
						{files.length > 0 && (
							<div className="mt-6 space-y-1 max-h-32 overflow-y-auto" onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.stopPropagation()}>
								{files.map((f, idx) => (
									<div key={`${f.name}-${f.size}-${f.lastModified}`} className="flex items-center justify-between bg-white border border-gray-200 px-2 py-1 rounded text-xs">
										<span className="truncate pr-2">{f.name}</span>
										<button type="button" className="text-red-600" onClick={(e) => { e.stopPropagation(); removeFile(idx) }}>Remove</button>
									</div>
								))}
							</div>
						)}
					</div>
				</div>

				<div className="flex gap-3 items-center mb-6">
					<button onClick={handleUpload} disabled={isUploading || files.length === 0} className="btn btn-primary w-full flex items-center justify-center gap-2">
						<CheckCircle className="h-4 w-4" />
						{isUploading ? 'Uploading...' : `Evaluate Schedule${files.length ? ` (${files.length})` : ''}`}
					</button>
				</div>

				<div className="mb-6">
					<h3 className="font-semibold mb-2">Upload Format (manual checker CSV)</h3>
					<div className="overflow-x-auto bg-gray-100 p-3 rounded">
						<table className="min-w-full text-sm">
							<thead>
								<tr className="text-left text-gray-700 border-b">
									<th className="px-3 py-2">Program</th>
									<th className="px-3 py-2">Year Level</th>
									<th className="px-3 py-2">SUBJ_CODE</th>
									<th className="px-3 py-2">SECTION</th>
									<th className="px-3 py-2">SUBJECT_TITLE</th>
									<th className="px-3 py-2">PAY_UNITS</th>
									<th className="px-3 py-2">LEC</th>
									<th className="px-3 py-2">LAB</th>
									<th className="px-3 py-2">DAY</th>
									<th className="px-3 py-2">TIMEFROM</th>
									<th className="px-3 py-2">TIMETO</th>
									<th className="px-3 py-2">ROOM</th>
									<th className="px-3 py-2">TEACHER</th>
									<th className="px-3 py-2">NO_OF_ENLISTED</th>
								</tr>
							</thead>
							<tbody>
								<tr className="border-b">
									<td className="px-3 py-2">Computer Engineering</td>
									<td className="px-3 py-2">2nd Year</td>
									<td className="px-3 py-2">QCPP340</td>
									<td className="px-3 py-2">GO21Am</td>
									<td className="px-3 py-2">SOFTWARE DESIGN AND DEVELOPMENT</td>
									<td className="px-3 py-2">4</td>
									<td className="px-3 py-2">3</td>
									<td className="px-3 py-2">3</td>
									<td className="px-3 py-2">THU</td>
									<td className="px-3 py-2">01:30PM</td>
									<td className="px-3 py-2">04:30PM</td>
									<td className="px-3 py-2">CISCOLAB</td>
									<td className="px-3 py-2">SOBREVILLA, Karla Louissa Marie</td>
									<td className="px-3 py-2">21</td>
								</tr>
							</tbody>
						</table>
					</div>
					<p className="text-sm text-gray-500 mt-2">Notes: headers are required and should match exactly as shown. Use <strong>PAY_UNITS</strong> for units (legacy <strong>UNITS</strong> is still accepted). DAY supports values like MON, TUE, THU, MW, TTH, FSA. Times should follow your registrar format (e.g., 09:00AM, 12:00NN, 04:30PM).</p>
				</div>

				<div>
					<h3 className="font-semibold mb-2">Recent Uploads</h3>
					{selectedUpload ? (
						<div className="mb-4 p-3 bg-gray-50 rounded border">
							<div className="flex flex-wrap items-center justify-between gap-3">
								<div className="text-sm text-gray-700">
									<span className="font-semibold">Selected Upload:</span> #{selectedUpload.upload_id} — {selectedUpload.filename}
								</div>
								<div className="flex gap-2">
									<button className="btn" onClick={() => openViolations(selectedUpload.upload_id)}>View Exact Violations</button>
									<button className="btn" onClick={() => setSelectedUploadId(null)}>Clear</button>
								</div>
							</div>
							{(() => {
								const m = computeMetrics(selectedUpload)
								return (
									<div className="grid grid-cols-1 md:grid-cols-5 gap-3 mt-3 text-sm">
										<div className="p-2 bg-white rounded border"><div className="text-gray-500">Points</div><div className="font-semibold">{m.points.toLocaleString()}</div></div>
										<div className="p-2 bg-white rounded border"><div className="text-gray-500">CSR</div><div className="font-semibold">{m.csr.toFixed(2)}%</div></div>
										<div className="p-2 bg-white rounded border"><div className="text-gray-500">Entries</div><div className="font-semibold">{m.scheduleCount.toLocaleString()}</div></div>
										<div className="p-2 bg-white rounded border"><div className="text-gray-500">Violations</div><div className="font-semibold">{Number(selectedUpload.total_violations ?? 0).toLocaleString()}</div></div>
										<div className="p-2 bg-white rounded border"><div className="text-gray-500">Penalty</div><div className="font-semibold">{m.totalPenalty.toLocaleString()}</div></div>
									</div>
								)
							})()}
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
										<th className="px-3 py-2 text-right"></th>
									</tr>
								</thead>
								<tbody>
									{uploads.map((u) => {
										const m = computeMetrics(u)
										const isSelected = selectedUploadId === u.upload_id
										return (
											<tr key={u.upload_id} className={`border-t hover:bg-gray-50 cursor-pointer ${isSelected ? 'bg-gray-50' : ''}`} onClick={() => setSelectedUploadId(u.upload_id)}>
												<td className="px-3 py-2">{u.upload_id}</td>
												<td className="px-3 py-2">{u.filename}</td>
												<td className="px-3 py-2">{u.uploaded_by || '-'}</td>
												<td className="px-3 py-2">{typeof u.academic_year === 'number' ? `${u.academic_year}-${u.academic_year + 1}` : (u.academic_year || '-')}</td>
												<td className="px-3 py-2">{u.semester}</td>
												<td className="px-3 py-2">{u.validation_status || '-'}</td>
												<td className="px-3 py-2">{m.points.toLocaleString()}</td>
												<td className="px-3 py-2">{m.csr.toFixed(2)}%</td>
												<td className="px-3 py-2">{formatPhilippineDateTime(u.upload_timestamp)}</td>
												<td className="px-3 py-2 text-right">
													<button
														type="button"
														onClick={(e) => {
															e.stopPropagation()
															openViolations(u.upload_id)
														}}
														className="btn btn-sm btn-secondary"
													>
														Violations
													</button>
												</td>
											</tr>
										)
									})}
								</tbody>
							</table>
						</div>
					)}
				</div>
			</div>

			{showViolationsModal && (
				<div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50">
					<div className="bg-white rounded-lg shadow-xl max-w-5xl w-full mx-4 max-h-[80vh] flex flex-col">
						<div className="flex items-center justify-between p-4 border-b">
							<h3 className="text-lg font-semibold">🚨 Violations for Upload #{violationsData?.upload_id}</h3>
							<button onClick={() => setShowViolationsModal(false)} className="text-gray-500 hover:text-gray-700">✕</button>
						</div>

						<div className="p-4 overflow-y-auto flex-1">
							{violationsLoading ? (
								<div className="text-center py-8 text-gray-500">Loading details...</div>
							) : (
								<>
									{(() => {
										const allViolations = Array.isArray(violationsData?.violations) ? violationsData.violations : []
										if (!allViolations.length) {
											return <div className="text-center py-4 text-gray-500">No violations found.</div>
										}

										const allSummary = Array.isArray(violationsData?.summary) ? violationsData.summary : []
										const isHard = (constraintType: any, ruleCode?: any) => {
											const ct = String(constraintType || '').toLowerCase()
											if (ct === 'hard') return true
											if (ct === 'soft') return false
											const rc = String(ruleCode || '').toUpperCase()
											// Fallback: treat unknown types as hard when rule_code looks like HC.
											return rc.startsWith('HC')
										}

										const hardSummary = allSummary.filter((s: any) => isHard(s.constraint_type, s.rule_code))
										const softSummary = allSummary.filter((s: any) => !isHard(s.constraint_type, s.rule_code))
										const hardViolations = allViolations.filter((v: any) => isHard(v.constraint_type, v.rule_code))
										const softViolations = allViolations.filter((v: any) => !isHard(v.constraint_type, v.rule_code))

										const offeringLabel = (v: any) => {
											if (v?.course_offering) return String(v.course_offering)
											const code = String(v?.course_code || '').trim()
											const sec = String(v?.section_id || '').trim()
											if (code && sec) return `${code} ${sec}`
											return code || '-'
										}

										const roomLabel = (v: any) => {
											const code = String(v?.room_code || '').trim()
											const name = String(v?.room_name || '').trim()
											if (code && name) return `${code} — ${name}`
											return code || name || '-'
										}

										const detailsText = (v: any) => String(v?.violation_details_human || v?.violation_details || '')

										return (
											<>
												<div className="mb-6">
													<div className="flex items-center justify-between mb-3">
														<h4 className="font-semibold text-red-700">Hard Constraints</h4>
														<span className="text-xs text-gray-500">{hardViolations.length} violation(s)</span>
													</div>

													{hardSummary.length > 0 && (
														<div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2 mb-3">
															{hardSummary.map((s: any) => (
																<div key={String(s.rule_code)} className="p-3 rounded-lg border bg-red-50 border-red-200">
																	<div className="font-mono text-sm font-semibold">
																		{s.rule_code}
																		<span className="ml-2 px-2 py-0.5 rounded text-xs bg-red-200 text-red-800">hard</span>
																	</div>
																	<div className="text-sm text-gray-700">{s.rule_name}</div>
																	<div className="text-lg font-bold mt-1">{s.count} violation(s)</div>
																</div>
															))}
														</div>
													)}

													{hardViolations.length > 0 ? (
														<div className="overflow-x-auto border rounded-lg">
															<table className="w-full text-sm">
																<thead className="bg-gray-100">
																	<tr>
																		<th className="px-3 py-2 text-left">Rule</th>
																		<th className="px-3 py-2 text-left">Course Offering</th>
																		<th className="px-3 py-2 text-left">Room</th>
																		<th className="px-3 py-2 text-left">Day</th>
																		<th className="px-3 py-2 text-left">Time</th>
																		<th className="px-3 py-2 text-left">Details</th>
																	</tr>
																</thead>
																<tbody>
																	{hardViolations.map((v: any, idx: number) => (
																		<tr key={`hard-${idx}`} className="border-t hover:bg-gray-50">
																			<td className="px-3 py-2 font-mono">{v.rule_code}</td>
																			<td className="px-3 py-2">{offeringLabel(v)}</td>
																			<td className="px-3 py-2">{roomLabel(v)}</td>
																			<td className="px-3 py-2">{v.day_of_week || '-'}</td>
																			<td className="px-3 py-2 font-mono text-xs">{String(v.start_time || '').slice(0, 5)} - {String(v.end_time || '').slice(0, 5)}</td>
																			<td className="px-3 py-2 text-gray-600 max-w-xs truncate" title={detailsText(v)}>{detailsText(v)}</td>
																		</tr>
																	))}
																</tbody>
															</table>
														</div>
													) : (
														<div className="text-sm text-gray-500">No hard-constraint violations.</div>
													)}
												</div>

												<div>
													<div className="flex items-center justify-between mb-3">
														<h4 className="font-semibold text-yellow-800">Soft Constraints</h4>
														<span className="text-xs text-gray-500">{softViolations.length} violation(s)</span>
													</div>

													{softSummary.length > 0 && (
														<div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2 mb-3">
															{softSummary.map((s: any) => (
																<div key={String(s.rule_code)} className="p-3 rounded-lg border bg-yellow-50 border-yellow-200">
																	<div className="font-mono text-sm font-semibold">
																		{s.rule_code}
																		<span className="ml-2 px-2 py-0.5 rounded text-xs bg-yellow-200 text-yellow-800">soft</span>
																	</div>
																	<div className="text-sm text-gray-700">{s.rule_name}</div>
																	<div className="text-lg font-bold mt-1">{s.count} violation(s)</div>
																</div>
															))}
														</div>
													)}

													{softViolations.length > 0 ? (
														<div className="overflow-x-auto border rounded-lg">
															<table className="w-full text-sm">
																<thead className="bg-gray-100">
																	<tr>
																		<th className="px-3 py-2 text-left">Rule</th>
																		<th className="px-3 py-2 text-left">Course Offering</th>
																		<th className="px-3 py-2 text-left">Room</th>
																		<th className="px-3 py-2 text-left">Day</th>
																		<th className="px-3 py-2 text-left">Time</th>
																		<th className="px-3 py-2 text-left">Details</th>
																	</tr>
																</thead>
																<tbody>
																	{softViolations.map((v: any, idx: number) => (
																		<tr key={`soft-${idx}`} className="border-t hover:bg-gray-50">
																			<td className="px-3 py-2 font-mono">{v.rule_code}</td>
																			<td className="px-3 py-2">{offeringLabel(v)}</td>
																			<td className="px-3 py-2">{roomLabel(v)}</td>
																			<td className="px-3 py-2">{v.day_of_week || '-'}</td>
																			<td className="px-3 py-2 font-mono text-xs">{String(v.start_time || '').slice(0, 5)} - {String(v.end_time || '').slice(0, 5)}</td>
																			<td className="px-3 py-2 text-gray-600 max-w-xs truncate" title={detailsText(v)}>{detailsText(v)}</td>
																		</tr>
																	))}
																</tbody>
															</table>
														</div>
													) : (
														<div className="text-sm text-gray-500">No soft-constraint violations.</div>
													)}
												</div>
											</>
										)
									})()}
								</>
							)}
						</div>

						<div className="p-4 border-t flex justify-end">
							<button onClick={() => setShowViolationsModal(false)} className="btn btn-secondary">Close</button>
						</div>
					</div>
				</div>
			)}
		</div>
	)
}
