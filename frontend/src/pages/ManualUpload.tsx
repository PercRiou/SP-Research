import { useState, useEffect, useMemo, useRef } from 'react'
import { uploadAPI, violationAPI } from '../api/endpoints'
import { formatPhilippineDateTime } from '../utils/philippineTime'
import { useUIStore } from '../store'
import { CheckCircle, FileText } from 'lucide-react'

type UploadRecord = {
	upload_id: number
	filename: string
	uploaded_by?: string | null
	upload_timestamp?: string
	academic_year?: number | null
	semester?: number | null
	evaluation_mode?: 'partial' | 'full' | string
	completeness_score?: number | null
	total_raw_rows?: number | null
	total_entries?: number | null
	total_violations?: number | null
	validation_status?: string | null
	error_summary?: string | null
}

type UploadGapSummary = {
	summary: string
	details: string[]
}

type CheckerMetricSummary = {
	label: string
	value: string
	tone: string
}

const formatGapField = (value: string) => value.replace(/_/g, ' ').trim()

const getCheckerMetricSummary = (upload: UploadRecord): CheckerMetricSummary => {
	const completeness = Number(upload.completeness_score ?? 0)
	if (completeness < 100 || String(upload.evaluation_mode || '').toLowerCase() !== 'full') {
		return {
			label: 'Checker Metric',
			value: 'Dataset lacking',
			tone: 'text-amber-900',
		}
	}

	return {
		label: 'Checker Metric',
		value: 'Ready for exact check',
		tone: 'text-blue-900',
	}
}

const summarizeUploadGaps = (upload: UploadRecord): UploadGapSummary => {
	const lines = String(upload.error_summary || '')
		.split('\n')
		.map((line) => line.trim())
		.filter(Boolean)

	const counts = new Map<string, number>()
	const details: string[] = []

	for (const line of lines) {
		const marker = 'Missing fields:'
		const markerIndex = line.indexOf(marker)
		if (markerIndex < 0) continue

		const fields = line
			.slice(markerIndex + marker.length)
			.split(',')
			.map((field) => formatGapField(field))
			.filter(Boolean)

		if (!fields.length) continue

		details.push(line)
		for (const field of fields) {
			counts.set(field, (counts.get(field) || 0) + 1)
		}
	}

	if (counts.size > 0) {
		const summary = Array.from(counts.entries())
			.sort((left, right) => right[1] - left[1] || left[0].localeCompare(right[0]))
			.slice(0, 3)
			.map(([field, count]) => `${field} missing in ${count} row${count === 1 ? '' : 's'}`)
			.join(', ')

		return {
			summary,
			details: details.slice(0, 2),
		}
	}

	const fallback = lines.find((line) => !line.startsWith('Uploaded ') && !line.startsWith('Completeness Score:') && line !== 'Partial Validation Details:')
	return {
		summary: fallback || 'Some required fields are still missing.',
		details: [],
	}
}

const checkerSteps = [
	{
		title: 'Upload raw schedule data',
		description: 'Drop CSV or Excel files here. Complete rows are evaluated directly; incomplete rows stay editable.',
		icon: UploadCloud,
	},
	{
		title: 'Review the upload state',
		description: 'Each file is marked as full or partial so you can see immediately whether reconstruction is needed.',
		icon: CheckCircle2,
	},
	{
		title: 'Continue in reconstruction',
		description: 'If rooms or teachers are missing, jump straight to the reconstruction page from the recent uploads section.',
		icon: Wand2,
	},
]

export default function ManualUpload() {
	const [files, setFiles] = useState<File[]>([])
	const [isDragOver, setIsDragOver] = useState(false)
	const [academicYear, setAcademicYear] = useState(new Date().getFullYear())
	const [semester, setSemester] = useState(1)
	const [uploadedBy, setUploadedBy] = useState('')
	const [isUploading, setIsUploading] = useState(false)
	const [uploads, setUploads] = useState<UploadRecord[]>([])
	const [selectedUploadIds, setSelectedUploadIds] = useState<number[]>([])
	const [deletingUploadIds, setDeletingUploadIds] = useState<number[]>([])
	const [isDeletingBatch, setIsDeletingBatch] = useState(false)

	const fileInputRef = useRef<HTMLInputElement | null>(null)

	const { addNotification } = useUIStore()

	useEffect(() => {
		void loadUploads()
	}, [])

	const loadUploads = async () => {
		try {
			const response = await uploadAPI.listUploads(0, 50)
			setUploads((response?.items || response || []) as UploadRecord[])
		} catch (err) {
			console.error('Failed to load uploads', err)
		}
	}

	const appendFiles = (incoming: File[]) => {
		if (!incoming.length) return
		setFiles((prev) => {
			const fileMap = new Map<string, File>()
			for (const file of prev) fileMap.set(`${file.name}|${file.size}|${file.lastModified}`, file)
			for (const file of incoming) fileMap.set(`${file.name}|${file.size}|${file.lastModified}`, file)
			return Array.from(fileMap.values())
		})
	}

	const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
		appendFiles(Array.from(e.target.files || []))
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
			for (const file of files) {
				try {
					await uploadAPI.upload(file, {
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
			await loadUploads()
		} catch (err: any) {
			console.error('Upload failed', err)
			addNotification?.('error', err?.message || 'Upload failed')
		} finally {
			setIsUploading(false)
		}
	}

	const toggleSelectedUpload = (uploadId: number) => {
		setSelectedUploadIds((prev) => prev.includes(uploadId) ? prev.filter((id) => id !== uploadId) : [...prev, uploadId])
	}

	const toggleSelectAllRecent = () => {
		const recentIds = recentUploads.map((upload) => upload.upload_id)
		setSelectedUploadIds((prev) => recentIds.every((id) => prev.includes(id)) ? prev.filter((id) => !recentIds.includes(id)) : Array.from(new Set([...prev, ...recentIds])))
	}

	const deleteOneUpload = async (upload: UploadRecord) => {
		const confirmed = window.confirm(`Delete upload #${upload.upload_id} (${upload.filename})? This will remove its reconstructed rows, schedules, and violations.`)
		if (!confirmed) return

		setDeletingUploadIds((prev) => [...prev, upload.upload_id])
		try {
			await uploadAPI.deleteUpload(upload.upload_id)
			setSelectedUploadIds((prev) => prev.filter((id) => id !== upload.upload_id))
			await loadUploads()
			addNotification?.('success', `Deleted upload #${upload.upload_id}`)
		} catch (err: any) {
			addNotification?.('error', err?.response?.data?.detail || 'Failed to delete upload')
		} finally {
			setDeletingUploadIds((prev) => prev.filter((id) => id !== upload.upload_id))
		}
	}

	const deleteSelectedUploads = async () => {
		if (!selectedUploadIds.length) {
			addNotification?.('error', 'Select at least one upload to delete')
			return
		}
		const confirmed = window.confirm(`Delete ${selectedUploadIds.length} selected upload(s)? This action cannot be undone.`)
		if (!confirmed) return

		setIsDeletingBatch(true)
		setDeletingUploadIds(selectedUploadIds)
		try {
			await uploadAPI.deleteUploads(selectedUploadIds)
			setSelectedUploadIds([])
			await loadUploads()
			addNotification?.('success', `Deleted ${selectedUploadIds.length} upload(s)`)
		} catch (err: any) {
			addNotification?.('error', err?.response?.data?.detail || 'Failed to delete selected uploads')
		} finally {
			setDeletingUploadIds([])
			setIsDeletingBatch(false)
		}
	}

	const recentUploads = useMemo(() => uploads.slice(0, 6), [uploads])
	const partialCount = useMemo(() => uploads.filter((upload) => Number(upload.completeness_score ?? 0) < 100).length, [uploads])
	const allRecentSelected = recentUploads.length > 0 && recentUploads.every((upload) => selectedUploadIds.includes(upload.upload_id))

	return (
		<div className="space-y-8">
			<section className="rounded-[1.75rem] border border-slate-200 bg-white shadow-[0_18px_55px_-35px_rgba(15,23,42,0.35)]">
				<div className="relative grid gap-8 px-6 py-8 lg:grid-cols-[1.2fr_0.8fr] lg:px-10 lg:py-10">
					<div className="space-y-6">
						<div className="inline-flex items-center gap-2 rounded-full border border-blue-200 bg-blue-50 px-3 py-1 text-xs font-semibold uppercase tracking-[0.2em] text-blue-700">
							<Sparkles size={14} />
							Manual Checker
						</div>
						<div className="space-y-3">
							<h1 className="max-w-3xl text-3xl font-bold tracking-tight text-slate-900 md:text-4xl">
								Upload raw schedules cleanly, then hand off only the incomplete ones to reconstruction.
							</h1>
							<p className="max-w-2xl text-sm leading-6 text-slate-600 md:text-base">
								This page is now only for manual checker intake. Full uploads stay here conceptually. Partial uploads can move into the dedicated manual reconstruction page without carrying all the reconstruction controls in this screen.
							</p>
						</div>

				<div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-4">
					<div>
						<label className="block text-sm font-medium text-gray-700 mb-2">School Year (Start Year)</label>
						<input type="number" value={academicYear} onChange={(e) => setAcademicYear(parseInt(e.target.value))} className="w-full px-3 py-2 border rounded" />
					</div>
				</div>
			</section>

			<section className="grid gap-4 lg:grid-cols-3">
				{checkerSteps.map((step) => {
					const Icon = step.icon
					return (
						<div key={step.title} className="rounded-[1.5rem] border border-slate-200 bg-white p-5 shadow-[0_14px_40px_-28px_rgba(15,23,42,0.35)]">
							<div className="mb-4 flex h-11 w-11 items-center justify-center rounded-2xl bg-blue-50 text-blue-700">
								<Icon size={20} />
							</div>
							<h2 className="text-base font-semibold text-slate-900">{step.title}</h2>
							<p className="mt-2 text-sm leading-6 text-slate-600">{step.description}</p>
						</div>
					)
				})}
			</section>

			<section className="rounded-[1.75rem] border border-slate-200 bg-white p-6 shadow-[0_18px_55px_-35px_rgba(15,23,42,0.35)]">
				<div className="flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
					<div>
						<div className="text-sm font-semibold uppercase tracking-[0.2em] text-slate-500">Recent uploads</div>
						<h2 className="mt-1 text-2xl font-semibold text-slate-900">Recent uploads</h2>
						<p className="mt-2 max-w-2xl text-sm leading-6 text-slate-600">Incomplete uploads now show the exact reason they still lack data, so you can decide immediately whether to send them to reconstruction.</p>
					</div>
					<div className="flex flex-wrap items-center gap-2">
						<button type="button" onClick={toggleSelectAllRecent} className="inline-flex items-center gap-2 rounded-full border border-slate-200 px-4 py-2 text-sm font-semibold text-slate-700 transition hover:border-slate-300 hover:bg-slate-50">
							{allRecentSelected ? 'Clear recent selection' : 'Select recent uploads'}
						</button>
						<button type="button" onClick={deleteSelectedUploads} disabled={!selectedUploadIds.length || isDeletingBatch} className="inline-flex items-center gap-2 rounded-full border border-red-200 bg-red-50 px-4 py-2 text-sm font-semibold text-red-700 transition hover:bg-red-100 disabled:cursor-not-allowed disabled:opacity-50">
							<Trash2 size={16} />
							{isDeletingBatch ? 'Deleting...' : `Delete selected${selectedUploadIds.length ? ` (${selectedUploadIds.length})` : ''}`}
						</button>
						<Link to="/manual-reconstruct" className="inline-flex items-center gap-2 rounded-full border border-slate-200 px-4 py-2 text-sm font-semibold text-slate-700 transition hover:border-slate-300 hover:bg-slate-50">
							Open Manual Reconstruction
							<ArrowRight size={16} />
						</Link>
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
											</div>
											<div>
												<h3 className="truncate text-base font-semibold text-slate-900">{upload.filename}</h3>
												<div className="mt-2 grid gap-2 text-sm text-slate-600 sm:grid-cols-2 xl:grid-cols-4">
													<div>Mode: <span className="font-medium uppercase text-slate-900">{upload.evaluation_mode || 'partial'}</span></div>
													<div>Completeness: <span className="font-medium text-slate-900">{Number(upload.completeness_score ?? 0).toFixed(2)}%</span></div>
													<div>{checkerMetric.label}: <span className={`font-medium ${checkerMetric.tone}`}>{checkerMetric.value}</span></div>
													<div>Status: <span className="font-medium text-slate-900">{upload.validation_status || '-'}</span></div>
													<div className="sm:col-span-2 xl:col-span-1">Uploaded: <span className="font-medium text-slate-900">{upload.upload_timestamp ? formatPhilippineDateTime(upload.upload_timestamp) : '-'}</span></div>
												</div>
											</div>

											<div className={`rounded-2xl border px-4 py-3 text-sm ${needsReconstruction ? 'border-amber-200 bg-amber-50 text-amber-900' : 'border-blue-200 bg-blue-50 text-blue-900'}`}>
												<div className="text-xs font-semibold uppercase tracking-[0.16em]">{needsReconstruction ? 'Why it lacks data' : 'Current state'}</div>
												<div className="mt-1 font-medium">{needsReconstruction ? gapSummary.summary : 'All required fields are present. This upload is ready for review.'}</div>
												{needsReconstruction && gapSummary.details.length > 0 ? (
													<div className="mt-2 space-y-1 text-xs leading-5 text-amber-900/80">
														{gapSummary.details.map((detail) => (
															<div key={detail}>{detail}</div>
														))}
													</div>
												) : null}
											</div>
										</div>
										<div className="flex shrink-0 items-center">
											<div className="flex flex-wrap items-center gap-2">
												<Link to={targetPath} className="inline-flex items-center gap-2 rounded-full bg-blue-600 px-4 py-2 text-sm font-semibold text-white transition hover:bg-blue-700">
													{needsReconstruction ? 'Open reconstruction' : 'Review upload'}
													<ArrowRight size={16} />
												</Link>
												<button type="button" onClick={() => void deleteOneUpload(upload)} disabled={isDeleting || isDeletingBatch} className="inline-flex items-center gap-2 rounded-full border border-red-200 bg-white px-4 py-2 text-sm font-semibold text-red-700 transition hover:bg-red-50 disabled:cursor-not-allowed disabled:opacity-50">
													<Trash2 size={16} />
													{isDeleting ? 'Deleting...' : 'Delete'}
												</button>
											</div>
										</div>
									</div>
								</div>
							)
						})}
					</div>
				)}
			</section>
		</div>
	)
}
