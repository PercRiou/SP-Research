import { useEffect, useMemo, useState } from 'react'
import { AlertTriangle, BookCheck, Eye, FileSpreadsheet, ShieldAlert, Trash2, UploadCloud } from 'lucide-react'
import { uploadAPI } from '../api/endpoints'
import { formatPhilippineDateTime } from '../utils/philippineTime'
import { useUIStore } from '../store'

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
	total_penalty_points?: number | null
	hard_violation_count?: number | null
	soft_violation_count?: number | null
	validation_status?: string | null
	error_summary?: string | null
}

type RawRow = {
	raw_row_id: number
	upload_id: number
	program?: string | null
	year_level?: string | null
	subject_code?: string | null
	section?: string | null
	subject_title?: string | null
	room?: string | null
	teacher?: string | null
	day?: string | null
	time_from?: string | null
	time_to?: string | null
	lec_units?: string | null
	lab_units?: string | null
	pay_units?: string | null
	no_of_enlisted?: string | null
	row_index: number
	is_valid: boolean
	validation_status?: string | null
	status_message?: string | null
	generated_schedule_id?: number | null
}

type CompletenessPayload = UploadRecord & {
	raw_rows?: RawRow[]
}

type ViolationMetricPayload = {
	schedule_count: number
	total_penalty_points: number
	max_penalty_points: number
	points: number
	csr: number
	hard_violation_count: number
	soft_violation_count: number
	completeness_score: number
	has_hard_violations: boolean
}

type ViolationSummaryItem = {
	rule_code?: string | null
	rule_name?: string | null
	constraint_type?: string | null
	count?: number | null
}

type ViolationItem = {
	violation_id: number
	schedule_id: number
	offering_id?: number | null
	rule_code?: string | null
	rule_name?: string | null
	constraint_type?: string | null
	violation_details?: string | null
	violation_details_human?: string | null
	penalty_points?: number | null
	course_code?: string | null
	course_name?: string | null
	section_id?: string | null
	course_offering?: string | null
	room_id?: number | null
	room_code?: string | null
	room_name?: string | null
	day_of_week?: string | null
	start_time?: string | null
	end_time?: string | null
	violation_start_time?: string | null
	violation_end_time?: string | null
}

type ViolationsPayload = {
	upload_id: number
	total_violations: number
	total_penalty_points: number
	metrics?: ViolationMetricPayload
	summary?: ViolationSummaryItem[]
	violations?: ViolationItem[]
	hard_violation_count?: number
	soft_violation_count?: number
}

type UploadGapSummary = {
	summary: string
	details: string[]
}

type ViolationAccent = {
	container: string
	badge: string
	summaryCard: string
	title: string
}

const normalizeText = (value?: string | null) => String(value || '').trim()

const formatGapField = (value: string) => value.replace(/_/g, ' ').trim()

const isUploadComplete = (upload?: UploadRecord | null) => {
	if (!upload) return false
	return Number(upload.completeness_score ?? 0) >= 100 && String(upload.evaluation_mode || '').toLowerCase() === 'full'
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
			details: details.slice(0, 3),
		}
	}

	const fallback = lines.find((line) => !line.startsWith('Uploaded ') && !line.startsWith('Completeness Score:') && line !== 'Partial Validation Details:')
	return {
		summary: fallback || 'Some required fields are still missing.',
		details: [],
	}
}

const isHardViolation = (constraintType: unknown, ruleCode?: unknown) => {
	const normalizedType = String(constraintType || '').toLowerCase()
	if (normalizedType === 'hard') return true
	if (normalizedType === 'soft') return false
	return String(ruleCode || '').toUpperCase().startsWith('HC')
}

const offeringLabel = (violation: ViolationItem) => {
	if (violation.course_offering) return String(violation.course_offering)
	const code = String(violation.course_code || '').trim()
	const section = String(violation.section_id || '').trim()
	if (code && section) return `${code} ${section}`
	return code || '-'
}

const roomLabel = (violation: ViolationItem) => {
	const code = String(violation.room_code || '').trim()
	const name = String(violation.room_name || '').trim()
	if (code && name) return `${code} - ${name}`
	return code || name || '-'
}

const detailsText = (violation: ViolationItem) => String(violation.violation_details_human || violation.violation_details || '').trim()

const timeRangeLabel = (violation: ViolationItem) => {
	const start = String(violation.violation_start_time ?? violation.start_time ?? '').slice(0, 5)
	const end = String(violation.violation_end_time ?? violation.end_time ?? '').slice(0, 5)
	if (start && end) return `${start} - ${end}`
	return start || end || '-'
}

const parseDownloadFilename = (contentDisposition?: string | null, fallbackUploadId?: number) => {
	const match = String(contentDisposition || '').match(/filename="?([^";]+)"?/i)
	if (match?.[1]) return match[1]
	return `manual_upload_${fallbackUploadId || 'export'}.csv`
}

const checkerSteps = [
	{
		title: 'Upload raw schedule data',
		description: 'Drop CSV or Excel files here. The checker keeps each upload as-is and immediately classifies it as complete or incomplete.',
		icon: UploadCloud,
	},
	{
		title: 'Show the missing-data report',
		description: 'If any required field is missing, the upload stays in report mode so you can inspect what is lacking without reconstruction.',
		icon: AlertTriangle,
	},
	{
		title: 'Review violations and metrics',
		description: 'Complete uploads expose hard and soft violations, penalty totals, CSR, and downloadable checked output.',
		icon: ShieldAlert,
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
	const [showCompletenessModal, setShowCompletenessModal] = useState(false)
	const [completenessLoading, setCompletenessLoading] = useState(false)
	const [completenessData, setCompletenessData] = useState<CompletenessPayload | null>(null)
	const [showViolationsModal, setShowViolationsModal] = useState(false)
	const [violationsLoading, setViolationsLoading] = useState(false)
	const [violationsData, setViolationsData] = useState<ViolationsPayload | null>(null)
	const [downloadingUploadId, setDownloadingUploadId] = useState<number | null>(null)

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

	const removeFile = (index: number) => {
		setFiles((prev) => prev.filter((_, idx) => idx !== index))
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

	const openCompleteness = async (uploadId: number) => {
		try {
			setCompletenessLoading(true)
			const data = await uploadAPI.getUploadCompleteness(uploadId)
			setCompletenessData(data)
			setShowCompletenessModal(true)
		} catch (err: any) {
			addNotification?.('error', err?.response?.data?.detail || 'Failed to load missing-data report')
		} finally {
			setCompletenessLoading(false)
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

	const downloadUploadCsv = async (uploadId: number) => {
		setDownloadingUploadId(uploadId)
		try {
			const { data, headers } = await uploadAPI.downloadUploadCsv(uploadId)
			const blob = new Blob([data], { type: 'text/csv;charset=utf-8;' })
			const url = window.URL.createObjectURL(blob)
			const link = document.createElement('a')
			link.href = url
			link.download = parseDownloadFilename(headers?.['content-disposition'], uploadId)
			document.body.appendChild(link)
			link.click()
			link.remove()
			window.URL.revokeObjectURL(url)
		} catch (err: any) {
			addNotification?.('error', err?.response?.data?.detail || 'Failed to download checked upload')
		} finally {
			setDownloadingUploadId(null)
		}
	}

	const toggleSelectedUpload = (uploadId: number) => {
		setSelectedUploadIds((prev) => prev.includes(uploadId) ? prev.filter((id) => id !== uploadId) : [...prev, uploadId])
	}

	const recentUploads = useMemo(() => uploads.slice(0, 6), [uploads])

	const toggleSelectAllRecent = () => {
		const recentIds = recentUploads.map((upload) => upload.upload_id)
		setSelectedUploadIds((prev) => recentIds.every((id) => prev.includes(id)) ? prev.filter((id) => !recentIds.includes(id)) : Array.from(new Set([...prev, ...recentIds])))
	}

	const deleteOneUpload = async (upload: UploadRecord) => {
		const confirmed = window.confirm(`Delete upload #${upload.upload_id} (${upload.filename})? This will remove its checked rows, schedules, and violations.`)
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

	const incompleteCount = useMemo(() => uploads.filter((upload) => !isUploadComplete(upload)).length, [uploads])
	const completeCount = useMemo(() => uploads.filter((upload) => isUploadComplete(upload)).length, [uploads])
	const allRecentSelected = recentUploads.length > 0 && recentUploads.every((upload) => selectedUploadIds.includes(upload.upload_id))
	const completenessStats = useMemo(() => {
		const rows = completenessData?.raw_rows || []
		const totalRows = rows.length
		const completeRows = rows.filter((row) => row.is_valid).length
		const missingRooms = rows.filter((row) => !normalizeText(row.room)).length
		const missingTeachers = rows.filter((row) => !normalizeText(row.teacher)).length
		return { totalRows, completeRows, missingRooms, missingTeachers }
	}, [completenessData])

	const renderViolationSection = (
		title: string,
		description: string,
		summary: ViolationSummaryItem[],
		violations: ViolationItem[],
		accentClasses: ViolationAccent,
	) => (
		<section className={`rounded-2xl border p-4 ${accentClasses.container}`}>
			<div className="flex flex-col gap-2 border-b border-current/10 pb-4 md:flex-row md:items-end md:justify-between">
				<div>
					<h4 className={`text-base font-semibold ${accentClasses.title}`}>{title}</h4>
					<p className="mt-1 text-sm text-slate-600">{description}</p>
				</div>
				<div className={`rounded-full px-3 py-1 text-xs font-semibold ${accentClasses.badge}`}>
					{violations.length} violation(s)
				</div>
			</div>

			{summary.length > 0 ? (
				<div className="mt-4 grid gap-3 md:grid-cols-2 xl:grid-cols-3">
					{summary.map((item, index) => (
						<div key={`${String(item.rule_code || item.rule_name || 'rule')}-${index}`} className={`rounded-xl border p-3 ${accentClasses.summaryCard}`}>
							<div className="flex items-start justify-between gap-3">
								<div>
									<div className="font-mono text-sm font-semibold text-slate-900">{item.rule_code || '-'}</div>
									<div className="mt-1 text-sm text-slate-700">{item.rule_name || 'Unnamed rule'}</div>
								</div>
								<div className="text-right">
									<div className="text-lg font-semibold text-slate-900">{Number(item.count ?? 0).toLocaleString()}</div>
									<div className="text-xs text-slate-500">cases</div>
								</div>
							</div>
						</div>
					))}
				</div>
			) : null}

			{violations.length > 0 ? (
				<div className="mt-4 space-y-3">
					{violations.map((violation, index) => (
						<div key={`${String(violation.rule_code || 'rule')}-${index}`} className="rounded-xl border border-slate-200 bg-white p-4">
							<div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
								<div className="min-w-0 flex-1 space-y-2">
									<div className="flex flex-wrap items-center gap-2">
										<div className={`rounded-full px-2.5 py-1 text-xs font-semibold ${accentClasses.badge}`}>{String(violation.rule_code || '-')}</div>
										<div className="text-sm font-medium text-slate-900">{offeringLabel(violation)}</div>
									</div>
									<p className="text-sm leading-6 text-slate-700">{detailsText(violation) || 'No details were returned for this violation.'}</p>
								</div>
								<div className="grid shrink-0 gap-2 text-sm sm:grid-cols-3 lg:min-w-[23rem]">
									<div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2">
										<div className="text-xs font-medium uppercase tracking-[0.14em] text-slate-500">Room</div>
										<div className="mt-1 text-slate-900">{roomLabel(violation)}</div>
									</div>
									<div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2">
										<div className="text-xs font-medium uppercase tracking-[0.14em] text-slate-500">Day</div>
										<div className="mt-1 text-slate-900">{String(violation.day_of_week || '-')}</div>
									</div>
									<div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2">
										<div className="text-xs font-medium uppercase tracking-[0.14em] text-slate-500">Time</div>
										<div className="mt-1 font-mono text-slate-900">{timeRangeLabel(violation)}</div>
									</div>
								</div>
							</div>
						</div>
					))}
				</div>
			) : (
				<div className="mt-4 rounded-xl border border-dashed border-slate-300 bg-white px-4 py-6 text-sm text-slate-500">
					No violations in this section.
				</div>
			)}
		</section>
	)

	return (
		<div className="space-y-8">
			<section className="rounded-[1.75rem] border border-slate-200 bg-white shadow-[0_18px_55px_-35px_rgba(15,23,42,0.35)]">
				<div className="relative grid gap-8 px-6 py-8 lg:grid-cols-[1.2fr_0.8fr] lg:px-10 lg:py-10">
					<div className="space-y-6">
						<div className="inline-flex items-center gap-2 rounded-full border border-blue-200 bg-blue-50 px-3 py-1 text-xs font-semibold uppercase tracking-[0.2em] text-blue-700">
							<BookCheck size={14} />
							Manual Checker
						</div>
						<div className="space-y-3">
							<h1 className="max-w-3xl text-3xl font-bold tracking-tight text-slate-900 md:text-4xl">
								Upload raw schedules, then either inspect the missing-data report or review violations and metrics.
							</h1>
							<p className="max-w-2xl text-sm leading-6 text-slate-600 md:text-base">
								This page now owns the full manual checking flow. Incomplete uploads stay in report mode. Complete uploads stay here for violation review, metric inspection, and CSV download.
							</p>
						</div>

						<div
							onDrop={handleDrop}
							onDragOver={handleDragOver}
							onDragLeave={handleDragLeave}
							className={`rounded-[1.5rem] border border-dashed p-6 transition-all duration-200 ${isDragOver ? 'border-blue-500 bg-blue-50' : 'border-slate-300 bg-slate-50/70'}`}
						>
							<div className="flex flex-col gap-5 lg:flex-row lg:items-center lg:justify-between">
								<div className="flex items-start gap-4">
									<div className="flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl bg-blue-600 text-white">
										<UploadCloud size={26} />
									</div>
									<div className="space-y-2">
										<div className="text-xl font-semibold text-slate-900">Drop CSV or XLSX files here</div>
										<p className="max-w-xl text-sm leading-6 text-slate-600">
											Accepted headers: PROGRAM, YEAR_LEVEL, SUBJ_CODE, SECTION, SUBJECT_TITLE, UNIT or PAY_UNIT, LEC, LAB, DAY, TIMEFROM, TIMETO, ROOM, TEACHER, NO_OF_ENLISTED.
										</p>
									</div>
								</div>
								<div className="flex flex-col items-start gap-3 lg:items-end">
									<label htmlFor="manual-checker-upload" className="inline-flex cursor-pointer items-center gap-2 rounded-full bg-blue-600 px-5 py-3 text-sm font-semibold text-white transition hover:bg-blue-700">
										<FileSpreadsheet size={16} />
										Choose Files
									</label>
									<input id="manual-checker-upload" type="file" multiple accept=".csv,.xlsx,.xls" onChange={handleFileChange} className="hidden" />
									<div className="text-xs text-slate-500">You can drop multiple files in one pass.</div>
								</div>
							</div>

							{files.length > 0 ? (
								<div className="mt-5 flex flex-wrap gap-2">
									{files.map((file, index) => (
										<div key={`${file.name}-${file.size}-${file.lastModified}`} className="inline-flex max-w-full items-center gap-2 rounded-full border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-700">
											<span className="truncate">{file.name}</span>
											<button type="button" className="rounded-full px-2 py-0.5 text-xs font-semibold text-rose-600 transition hover:bg-rose-50" onClick={() => removeFile(index)}>Remove</button>
										</div>
									))}
								</div>
							) : (
								<div className="mt-5 grid gap-3 text-sm text-slate-500 md:grid-cols-3">
									<div className="rounded-2xl border border-slate-200 bg-white/80 px-4 py-3">Complete uploads go straight to violation review.</div>
									<div className="rounded-2xl border border-slate-200 bg-white/80 px-4 py-3">Incomplete uploads stay in missing-report mode.</div>
									<div className="rounded-2xl border border-slate-200 bg-white/80 px-4 py-3">Reconstruction controls are removed from this workflow.</div>
								</div>
							)}
						</div>
					</div>

					<div className="rounded-[1.75rem] border border-slate-200 bg-white/80 p-5 shadow-[0_18px_55px_-35px_rgba(15,23,42,0.4)] backdrop-blur">
						<div className="mb-4 flex items-center justify-between gap-3">
							<div>
								<div className="text-sm font-semibold uppercase tracking-[0.2em] text-slate-500">Upload setup</div>
								<div className="mt-1 text-lg font-semibold text-slate-900">Checker metadata</div>
							</div>
							<div className="rounded-full bg-blue-50 px-3 py-1 text-xs font-semibold text-blue-700">{incompleteCount} incomplete upload(s)</div>
						</div>
						<div className="space-y-4">
							<div>
								<label className="mb-2 block text-sm font-medium text-slate-700">School Year</label>
								<input type="number" value={academicYear} onChange={(e) => setAcademicYear(parseInt(e.target.value, 10))} className="w-full rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-slate-900 outline-none transition focus:border-blue-400 focus:bg-white" />
							</div>
							<div>
								<label className="mb-2 block text-sm font-medium text-slate-700">Semester</label>
								<select value={semester} onChange={(e) => setSemester(parseInt(e.target.value, 10))} className="w-full rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-slate-900 outline-none transition focus:border-blue-400 focus:bg-white">
									<option value={1}>First Semester</option>
									<option value={2}>Second Semester</option>
								</select>
							</div>
							<div>
								<label className="mb-2 block text-sm font-medium text-slate-700">Uploaded By</label>
								<input type="text" value={uploadedBy} onChange={(e) => setUploadedBy(e.target.value)} placeholder="Name or username" className="w-full rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-slate-900 outline-none transition focus:border-blue-400 focus:bg-white" />
							</div>
							<button onClick={handleUpload} disabled={isUploading} className="inline-flex w-full items-center justify-center gap-2 rounded-2xl bg-blue-600 px-5 py-3.5 text-sm font-semibold text-white transition hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-60">
								<UploadCloud size={16} />
								{isUploading ? 'Uploading...' : `Upload Raw Schedule${files.length ? ` (${files.length})` : ''}`}
							</button>
							<div className="grid gap-3 sm:grid-cols-2">
								<div className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-600">
									<div className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-500">Incomplete</div>
									<div className="mt-1 text-lg font-semibold text-slate-900">{incompleteCount}</div>
									<div className="mt-1">Missing-data reports available</div>
								</div>
								<div className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-600">
									<div className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-500">Complete</div>
									<div className="mt-1 text-lg font-semibold text-slate-900">{completeCount}</div>
									<div className="mt-1">Violation review ready</div>
								</div>
							</div>
						</div>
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
						<p className="mt-2 max-w-2xl text-sm leading-6 text-slate-600">Incomplete uploads expose the missing report. Complete uploads expose violation review and the checked metrics.</p>
					</div>
					<div className="flex flex-wrap items-center gap-2">
						<button type="button" onClick={toggleSelectAllRecent} className="inline-flex items-center gap-2 rounded-full border border-slate-200 px-4 py-2 text-sm font-semibold text-slate-700 transition hover:border-slate-300 hover:bg-slate-50">
							{allRecentSelected ? 'Clear recent selection' : 'Select recent uploads'}
						</button>
						<button type="button" onClick={deleteSelectedUploads} disabled={!selectedUploadIds.length || isDeletingBatch} className="inline-flex items-center gap-2 rounded-full border border-red-200 bg-red-50 px-4 py-2 text-sm font-semibold text-red-700 transition hover:bg-red-100 disabled:cursor-not-allowed disabled:opacity-50">
							<Trash2 size={16} />
							{isDeletingBatch ? 'Deleting...' : `Delete selected${selectedUploadIds.length ? ` (${selectedUploadIds.length})` : ''}`}
						</button>
					</div>
				</div>

				{recentUploads.length === 0 ? (
					<div className="mt-6 rounded-[1.5rem] border border-dashed border-slate-300 bg-slate-50 px-6 py-10 text-center text-sm text-slate-500">
						No uploads yet. Start with the checker drop zone above.
					</div>
				) : (
					<div className="mt-6 space-y-3">
						{recentUploads.map((upload) => {
							const complete = isUploadComplete(upload)
							const gapSummary = summarizeUploadGaps(upload)
							const isSelected = selectedUploadIds.includes(upload.upload_id)
							const isDeleting = deletingUploadIds.includes(upload.upload_id)
							return (
								<div key={upload.upload_id} className="rounded-[1.25rem] border border-slate-200 bg-slate-50/70 p-4">
									<div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
										<div className="min-w-0 flex-1 space-y-3">
											<div className="flex flex-wrap items-center gap-2">
												<label className="inline-flex items-center gap-2 rounded-full bg-white px-3 py-1 text-xs font-semibold text-slate-600">
													<input type="checkbox" checked={isSelected} onChange={() => toggleSelectedUpload(upload.upload_id)} className="h-4 w-4 rounded border-slate-300 text-blue-600 focus:ring-blue-500" />
													Select
												</label>
												<div className="rounded-full bg-white px-3 py-1 text-xs font-semibold text-slate-600">#{upload.upload_id}</div>
												<div className={`rounded-full px-3 py-1 text-xs font-semibold ${complete ? 'bg-blue-50 text-blue-700' : 'bg-amber-100 text-amber-800'}`}>
													{complete ? 'Complete upload' : 'Incomplete upload'}
												</div>
											</div>
											<div>
												<h3 className="truncate text-base font-semibold text-slate-900">{upload.filename}</h3>
												<div className="mt-2 grid gap-2 text-sm text-slate-600 sm:grid-cols-2 xl:grid-cols-4">
													<div>Mode: <span className="font-medium uppercase text-slate-900">{upload.evaluation_mode || 'partial'}</span></div>
													<div>Completeness: <span className="font-medium text-slate-900">{Number(upload.completeness_score ?? 0).toFixed(2)}%</span></div>
													<div>Status: <span className="font-medium text-slate-900">{upload.validation_status || '-'}</span></div>
													<div>Uploaded: <span className="font-medium text-slate-900">{upload.upload_timestamp ? formatPhilippineDateTime(upload.upload_timestamp) : '-'}</span></div>
												</div>
											</div>

											<div className={`rounded-2xl border px-4 py-3 text-sm ${complete ? 'border-blue-200 bg-blue-50 text-blue-900' : 'border-amber-200 bg-amber-50 text-amber-900'}`}>
												<div className="text-xs font-semibold uppercase tracking-[0.16em]">{complete ? 'Checked result' : 'Missing-data summary'}</div>
												<div className="mt-1 font-medium">{complete ? 'All required fields are present. Review the violations and metrics for this upload.' : gapSummary.summary}</div>
												{!complete && gapSummary.details.length > 0 ? (
													<div className="mt-2 space-y-1 text-xs leading-5 text-amber-900/80">
														{gapSummary.details.map((detail) => (
															<div key={detail}>{detail}</div>
														))}
													</div>
												) : null}
											</div>

											{complete ? (
												<div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
													<div className="rounded-2xl border border-slate-200 bg-white px-4 py-3 text-sm">
														<div className="text-xs font-semibold uppercase tracking-[0.14em] text-slate-500">Entries</div>
														<div className="mt-1 text-lg font-semibold text-slate-900">{Number(upload.total_entries ?? 0).toLocaleString()}</div>
													</div>
													<div className="rounded-2xl border border-slate-200 bg-white px-4 py-3 text-sm">
														<div className="text-xs font-semibold uppercase tracking-[0.14em] text-slate-500">Hard Violations</div>
														<div className={`mt-1 text-lg font-semibold ${Number(upload.hard_violation_count ?? 0) === 0 ? 'text-green-700' : 'text-red-700'}`}>{Number(upload.hard_violation_count ?? 0).toLocaleString()}</div>
													</div>
													<div className="rounded-2xl border border-slate-200 bg-white px-4 py-3 text-sm">
														<div className="text-xs font-semibold uppercase tracking-[0.14em] text-slate-500">Soft Violations</div>
														<div className="mt-1 text-lg font-semibold text-slate-900">{Number(upload.soft_violation_count ?? 0).toLocaleString()}</div>
													</div>
													<div className="rounded-2xl border border-slate-200 bg-white px-4 py-3 text-sm">
														<div className="text-xs font-semibold uppercase tracking-[0.14em] text-slate-500">Penalty Points</div>
														<div className="mt-1 text-lg font-semibold text-slate-900">{Number(upload.total_penalty_points ?? 0).toLocaleString()}</div>
													</div>
												</div>
											) : null}
										</div>
										<div className="flex shrink-0 items-center">
											<div className="flex flex-wrap items-center gap-2">
												{complete ? (
													<>
														<button type="button" onClick={() => void openViolations(upload.upload_id)} className="inline-flex items-center gap-2 rounded-full bg-blue-600 px-4 py-2 text-sm font-semibold text-white transition hover:bg-blue-700">
															<Eye size={16} />
															View violations
														</button>
														<button type="button" onClick={() => void downloadUploadCsv(upload.upload_id)} disabled={downloadingUploadId === upload.upload_id} className="inline-flex items-center gap-2 rounded-full border border-slate-200 bg-white px-4 py-2 text-sm font-semibold text-slate-700 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50">
															<FileSpreadsheet size={16} />
															{downloadingUploadId === upload.upload_id ? 'Downloading...' : 'Download CSV'}
														</button>
													</>
												) : (
													<button type="button" onClick={() => void openCompleteness(upload.upload_id)} className="inline-flex items-center gap-2 rounded-full bg-amber-500 px-4 py-2 text-sm font-semibold text-white transition hover:bg-amber-600">
														<AlertTriangle size={16} />
														View missing report
													</button>
												)}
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

			{showCompletenessModal && (
				<div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/45 px-4 py-8">
					<div className="flex max-h-[85vh] w-full max-w-7xl flex-col overflow-hidden rounded-[1.5rem] border border-slate-200 bg-white shadow-2xl">
						<div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
							<div>
								<h3 className="text-lg font-semibold text-slate-900">Missing-data report for upload #{completenessData?.upload_id}</h3>
								<p className="mt-1 text-sm text-slate-500">{completenessData?.filename}</p>
							</div>
							<button onClick={() => setShowCompletenessModal(false)} className="text-gray-500 hover:text-gray-700">X</button>
						</div>

						<div className="border-b border-slate-200 bg-slate-50 p-4">
							<div className="grid gap-3 text-sm md:grid-cols-5">
								<div className="rounded-xl border border-slate-200 bg-white p-3"><div className="text-xs font-medium uppercase tracking-[0.14em] text-slate-500">Mode</div><div className="mt-1 font-semibold uppercase text-slate-900">{completenessData?.evaluation_mode || 'partial'}</div></div>
								<div className="rounded-xl border border-slate-200 bg-white p-3"><div className="text-xs font-medium uppercase tracking-[0.14em] text-slate-500">Complete Rows</div><div className="mt-1 font-semibold text-slate-900">{completenessStats.completeRows} / {completenessStats.totalRows}</div></div>
								<div className="rounded-xl border border-slate-200 bg-white p-3"><div className="text-xs font-medium uppercase tracking-[0.14em] text-slate-500">Missing Rooms</div><div className="mt-1 font-semibold text-slate-900">{completenessStats.missingRooms}</div></div>
								<div className="rounded-xl border border-slate-200 bg-white p-3"><div className="text-xs font-medium uppercase tracking-[0.14em] text-slate-500">Missing Teachers</div><div className="mt-1 font-semibold text-slate-900">{completenessStats.missingTeachers}</div></div>
								<div className="rounded-xl border border-slate-200 bg-white p-3"><div className="text-xs font-medium uppercase tracking-[0.14em] text-slate-500">Completeness</div><div className="mt-1 font-semibold text-slate-900">{Number(completenessData?.completeness_score ?? 0).toFixed(2)}%</div></div>
							</div>
						</div>

						<div className="flex-1 overflow-y-auto p-5">
							{completenessLoading ? (
								<div className="py-8 text-center text-gray-500">Loading report...</div>
							) : !(completenessData?.raw_rows || []).length ? (
								<div className="py-8 text-center text-gray-500">No raw rows found.</div>
							) : (
								<div className="overflow-x-auto rounded-lg border border-slate-200">
									<table className="w-full text-sm">
										<thead className="bg-gray-100">
											<tr>
												<th className="px-3 py-2 text-left">Row</th>
												<th className="px-3 py-2 text-left">Course</th>
												<th className="px-3 py-2 text-left">Section</th>
												<th className="px-3 py-2 text-left">Day</th>
												<th className="px-3 py-2 text-left">From</th>
												<th className="px-3 py-2 text-left">To</th>
												<th className="px-3 py-2 text-left">Room</th>
												<th className="px-3 py-2 text-left">Teacher</th>
												<th className="px-3 py-2 text-left">Status</th>
											</tr>
										</thead>
										<tbody>
											{(completenessData?.raw_rows || []).map((row) => (
												<tr key={row.raw_row_id} className={`border-t ${row.is_valid ? 'bg-white' : 'bg-amber-50'}`}>
													<td className="px-3 py-2">{row.row_index}</td>
													<td className="px-3 py-2">{row.subject_code || '-'}</td>
													<td className="px-3 py-2">{row.section || '-'}</td>
													<td className="px-3 py-2">{row.day || '-'}</td>
													<td className="px-3 py-2">{row.time_from || '-'}</td>
													<td className="px-3 py-2">{row.time_to || '-'}</td>
													<td className="px-3 py-2">{row.room || '-'}</td>
													<td className="px-3 py-2">{row.teacher || '-'}</td>
													<td className="px-3 py-2">
														<div className="font-medium text-slate-900">{row.validation_status || '-'}</div>
														<div className="max-w-xs text-xs text-slate-500">{row.status_message || '-'}</div>
													</td>
												</tr>
											))}
										</tbody>
									</table>
								</div>
							)}
						</div>

						<div className="flex justify-end border-t border-slate-200 p-4">
							<button onClick={() => setShowCompletenessModal(false)} className="btn btn-secondary">Close</button>
						</div>
					</div>
				</div>
			)}

			{showViolationsModal && (
				<div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/45 px-4 py-8">
					<div className="flex max-h-[85vh] w-full max-w-6xl flex-col overflow-hidden rounded-[1.5rem] border border-slate-200 bg-white shadow-2xl">
						<div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
							<div>
								<h3 className="text-lg font-semibold text-slate-900">Violations for upload #{violationsData?.upload_id}</h3>
								<p className="mt-1 text-sm text-slate-500">Complete uploads expose hard and soft constraints together with their scoring metrics.</p>
							</div>
							<div className="flex items-center gap-2">
								{violationsData?.upload_id ? <button className="btn btn-sm btn-secondary" disabled={downloadingUploadId === violationsData.upload_id} onClick={() => void downloadUploadCsv(violationsData.upload_id)}>{downloadingUploadId === violationsData.upload_id ? 'Downloading...' : 'Download CSV'}</button> : null}
								<button onClick={() => setShowViolationsModal(false)} className="text-gray-500 hover:text-gray-700">X</button>
							</div>
						</div>

						<div className="flex-1 overflow-y-auto p-5">
							{violationsLoading ? (
								<div className="py-8 text-center text-gray-500">Loading details...</div>
							) : (
								<>
									{violationsData?.metrics ? (
										<div className="mb-6 grid gap-3 text-sm md:grid-cols-2 xl:grid-cols-4">
											<div className="rounded-xl border border-slate-200 bg-slate-50 p-4"><div className="text-xs font-medium uppercase tracking-[0.16em] text-slate-500">CSR</div><div className="mt-2 text-2xl font-semibold text-slate-900">{Number(violationsData.metrics.csr ?? 0).toFixed(2)}%</div></div>
											<div className="rounded-xl border border-slate-200 bg-slate-50 p-4"><div className="text-xs font-medium uppercase tracking-[0.16em] text-slate-500">Violation Points</div><div className="mt-2 text-2xl font-semibold text-slate-900">{Number(violationsData.metrics.total_penalty_points ?? 0).toLocaleString()}</div><div className="mt-1 text-xs text-slate-500">of {Number(violationsData.metrics.max_penalty_points ?? 0).toLocaleString()} max points</div></div>
											<div className="rounded-xl border border-slate-200 bg-slate-50 p-4"><div className="text-xs font-medium uppercase tracking-[0.16em] text-slate-500">Hard Violations</div><div className={`mt-2 text-2xl font-semibold ${Number(violationsData.metrics.hard_violation_count ?? 0) === 0 ? 'text-green-700' : 'text-red-700'}`}>{Number(violationsData.metrics.hard_violation_count ?? 0).toLocaleString()}</div><div className="mt-1 text-xs text-slate-500">Soft: {Number(violationsData.metrics.soft_violation_count ?? 0).toLocaleString()}</div></div>
											<div className="rounded-xl border border-slate-200 bg-slate-50 p-4"><div className="text-xs font-medium uppercase tracking-[0.16em] text-slate-500">Remaining Points</div><div className="mt-2 text-2xl font-semibold text-slate-900">{Number(violationsData.metrics.points ?? 0).toLocaleString()}</div><div className="mt-1 text-xs text-slate-500">Completeness: {Number(violationsData.metrics.completeness_score ?? 0).toFixed(2)}%</div></div>
										</div>
									) : null}

									{(() => {
										const allViolations = Array.isArray(violationsData?.violations) ? violationsData.violations : []
										if (!allViolations.length) {
											return <div className="rounded-xl border border-dashed border-slate-300 bg-slate-50 px-4 py-8 text-center text-sm text-slate-500">No violations found for this upload.</div>
										}

										const allSummary = Array.isArray(violationsData?.summary) ? violationsData.summary : []
										const hardSummary = allSummary.filter((summary) => isHardViolation(summary.constraint_type, summary.rule_code))
										const softSummary = allSummary.filter((summary) => !isHardViolation(summary.constraint_type, summary.rule_code))
										const hardViolations = allViolations.filter((violation) => isHardViolation(violation.constraint_type, violation.rule_code))
										const softViolations = allViolations.filter((violation) => !isHardViolation(violation.constraint_type, violation.rule_code))

										return (
											<div className="space-y-5">
												{renderViolationSection(
													'Hard Constraints',
													'Blocking conflicts that directly violate hard scheduling rules.',
													hardSummary,
													hardViolations,
													{
														container: 'border-red-200 bg-red-50/60',
														badge: 'bg-red-100 text-red-700',
														summaryCard: 'border-red-200 bg-white',
														title: 'text-red-700',
													}
												)}
												{renderViolationSection(
													'Soft Constraints',
													'Preference-level issues that reduce the overall schedule score.',
													softSummary,
													softViolations,
													{
														container: 'border-amber-200 bg-amber-50/60',
														badge: 'bg-amber-100 text-amber-800',
														summaryCard: 'border-amber-200 bg-white',
														title: 'text-amber-800',
													}
												)}
											</div>
										)
									})()}
								</>
							)}
						</div>

						<div className="flex justify-end border-t border-slate-200 p-4">
							<button onClick={() => setShowViolationsModal(false)} className="btn btn-secondary">Close</button>
						</div>
					</div>
				</div>
			)}
		</div>
	)
}
