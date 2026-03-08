import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { ArrowLeft, RefreshCw, Trash2, Wrench } from 'lucide-react'
import { uploadAPI, violationAPI } from '../api/endpoints'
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

type ViolationsPayload = {
	upload_id: number
	total_violations: number
	total_penalty_points: number
	metrics?: {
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
	summary?: any[]
	violations?: any[]
}

const normalizeText = (value?: string | null) => String(value || '').trim()

const isHardViolation = (constraintType: any, ruleCode?: any) => {
	const normalizedType = String(constraintType || '').toLowerCase()
	if (normalizedType === 'hard') return true
	if (normalizedType === 'soft') return false
	return String(ruleCode || '').toUpperCase().startsWith('HC')
}

const offeringLabel = (violation: any) => {
	if (violation?.course_offering) return String(violation.course_offering)
	const code = String(violation?.course_code || '').trim()
	const section = String(violation?.section_id || '').trim()
	if (code && section) return `${code} ${section}`
	return code || '-'
}

const roomLabel = (violation: any) => {
	const code = String(violation?.room_code || '').trim()
	const name = String(violation?.room_name || '').trim()
	if (code && name) return `${code} - ${name}`
	return code || name || '-'
}

const detailsText = (violation: any) => String(violation?.violation_details_human || violation?.violation_details || '').trim()

const timeRangeLabel = (violation: any) => {
	const start = String(violation?.violation_start_time ?? violation?.start_time ?? '').slice(0, 5)
	const end = String(violation?.violation_end_time ?? violation?.end_time ?? '').slice(0, 5)
	if (start && end) return `${start} - ${end}`
	return start || end || '-'
}

const getCheckerMetricSummary = (upload?: UploadRecord | null) => {
	if (!upload) {
		return { value: '-', tone: 'text-slate-900' }
	}
	const completeness = Number(upload.completeness_score ?? 0)
	if (completeness < 100 || String(upload.evaluation_mode || '').toLowerCase() !== 'full') {
		return {
			value: 'Dataset lacking',
			tone: 'text-amber-800',
		}
	}
	return {
		value: 'Ready for exact check',
		tone: 'text-blue-700',
	}
}

export default function ManualReconstruct() {
	const [searchParams, setSearchParams] = useSearchParams()
	const [uploads, setUploads] = useState<UploadRecord[]>([])
	const [sumRulePenalties, setSumRulePenalties] = useState<number | null>(null)
	const [selectedUploadId, setSelectedUploadId] = useState<number | null>(null)
	const [showViolationsModal, setShowViolationsModal] = useState(false)
	const [violationsLoading, setViolationsLoading] = useState(false)
	const [violationsData, setViolationsData] = useState<ViolationsPayload | null>(null)
	const [showCompletenessModal, setShowCompletenessModal] = useState(false)
	const [completenessLoading, setCompletenessLoading] = useState(false)
	const [completenessData, setCompletenessData] = useState<CompletenessPayload | null>(null)
	const [savingRowId, setSavingRowId] = useState<number | null>(null)
	const [reconstructingUploadId, setReconstructingUploadId] = useState<number | null>(null)
	const [downloadingUploadId, setDownloadingUploadId] = useState<number | null>(null)
	const [solverChoice, setSolverChoice] = useState<'asp' | 'lp'>('asp')
	const [handledAutoViewKey, setHandledAutoViewKey] = useState<string | null>(null)
	const [selectedUploadIds, setSelectedUploadIds] = useState<number[]>([])
	const [deletingUploadIds, setDeletingUploadIds] = useState<number[]>([])
	const [isDeletingBatch, setIsDeletingBatch] = useState(false)

	const { addNotification } = useUIStore()

	useEffect(() => {
		void loadUploads()
		void loadRules()
	}, [])

	useEffect(() => {
		const uploadIdText = searchParams.get('uploadId')
		if (!uploadIdText) return
		const uploadId = Number(uploadIdText)
		if (!Number.isFinite(uploadId)) return
		if (uploads.some((upload) => upload.upload_id === uploadId)) {
			setSelectedUploadId(uploadId)
		}
	}, [searchParams, uploads])

	useEffect(() => {
		const uploadIdText = searchParams.get('uploadId')
		const view = searchParams.get('view')
		if (!uploadIdText || view !== 'violations') return

		const uploadId = Number(uploadIdText)
		if (!Number.isFinite(uploadId)) return

		const targetUpload = uploads.find((upload) => upload.upload_id === uploadId)
		if (!targetUpload || targetUpload.evaluation_mode !== 'full') return

		const autoViewKey = `${uploadId}:${view}`
		if (handledAutoViewKey === autoViewKey) return

		setHandledAutoViewKey(autoViewKey)
		void openViolations(uploadId).finally(() => {
			setSearchParams({ uploadId: String(uploadId) })
		})
	}, [handledAutoViewKey, searchParams, setSearchParams, uploads])

	const loadRules = async () => {
		try {
			const rules = await violationAPI.list(0, 1000)
			const thesisRules = (rules || []).filter(
				(rule: any) => typeof rule?.rule_code === 'string' && (rule.rule_code.startsWith('HC') || rule.rule_code.startsWith('SC'))
			)
			const sum = thesisRules.reduce((acc: number, rule: any) => acc + Number(rule?.penalty_points ?? 0), 0)
			setSumRulePenalties(Number.isFinite(sum) ? sum : 0)
		} catch (err) {
			console.error('Failed to load violation rules', err)
			setSumRulePenalties(0)
		}
	}

	const loadUploads = async () => {
		try {
			const response = await uploadAPI.listUploads(0, 50)
			setUploads((response?.items || response || []) as UploadRecord[])
		} catch (err) {
			console.error('Failed to load uploads', err)
		}
	}

	const openViolations = async (uploadId: number) => {
		try {
			setViolationsLoading(true)
			setSelectedUploadId(uploadId)
			const data = await uploadAPI.getUploadViolations(uploadId)
			setViolationsData(data)
			setShowViolationsModal(true)
		} catch (err: any) {
			addNotification?.('error', err?.response?.data?.detail || 'Failed to load violations')
		} finally {
			setViolationsLoading(false)
		}
	}

	const openCompleteness = async (uploadId: number) => {
		try {
			setCompletenessLoading(true)
			setSelectedUploadId(uploadId)
			const data = await uploadAPI.getUploadCompleteness(uploadId)
			setCompletenessData(data)
			setShowCompletenessModal(true)
		} catch (err: any) {
			addNotification?.('error', err?.response?.data?.detail || 'Failed to load completeness data')
		} finally {
			setCompletenessLoading(false)
		}
	}

	const refreshCompleteness = async (uploadId: number) => {
		const data = await uploadAPI.getUploadCompleteness(uploadId)
		setCompletenessData(data)
	}

	const updateLocalRawRow = (rawRowId: number, field: keyof RawRow, value: string) => {
		setCompletenessData((prev) => {
			if (!prev?.raw_rows) return prev
			return {
				...prev,
				raw_rows: prev.raw_rows.map((row) => row.raw_row_id === rawRowId ? { ...row, [field]: value } : row),
			}
		})
	}

	const saveRawRow = async (row: RawRow) => {
		if (!completenessData) return
		setSavingRowId(row.raw_row_id)
		try {
			await uploadAPI.patchRawRow(completenessData.upload_id, row.raw_row_id, {
				subject_code: row.subject_code || null,
				section: row.section || null,
				room: row.room || null,
				teacher: row.teacher || null,
				day: row.day || null,
				time_from: row.time_from || null,
				time_to: row.time_to || null,
				lec_units: row.lec_units || null,
				lab_units: row.lab_units || null,
				pay_units: row.pay_units || null,
				no_of_enlisted: row.no_of_enlisted || null,
			})
			await refreshCompleteness(completenessData.upload_id)
			await loadUploads()
			addNotification?.('success', `Saved row ${row.row_index}`)
		} catch (err: any) {
			addNotification?.('error', err?.response?.data?.detail || 'Failed to save row')
		} finally {
			setSavingRowId(null)
		}
	}

	const reconstructUpload = async (uploadId: number) => {
		setReconstructingUploadId(uploadId)
		try {
			const result = await uploadAPI.reconstructUpload(uploadId, solverChoice)
			await loadUploads()
			if (showCompletenessModal) {
				await refreshCompleteness(uploadId)
			}
			const hardViolationCount = Number(result?.hard_violation_count ?? 0)
			const validationStatus = String(result?.validation_status || '').toLowerCase()
			const completeness = Number(result?.completeness_score ?? 0)
			const evaluationMode = String(result?.evaluation_mode || '').toLowerCase()
			if (hardViolationCount > 0 || validationStatus === 'invalid') {
				addNotification?.('error', `Filled data still violates ${hardViolationCount || 'one or more'} hard constraint(s). Review the exact violations before accepting this upload.`)
				await openViolations(uploadId)
			} else if (evaluationMode !== 'full' || completeness < 100) {
				addNotification?.('error', 'Reconstruction stopped with missing data still unresolved. Review the missing-fields report before running it again.')
				await openCompleteness(uploadId)
			} else {
				addNotification?.('success', `Reconstruction completed with ${solverChoice.toUpperCase()}`)
			}
		} catch (err: any) {
			addNotification?.('error', err?.response?.data?.detail || 'Reconstruction failed')
		} finally {
			setReconstructingUploadId(null)
		}
	}

	const parseDownloadFilename = (contentDisposition?: string | null, fallbackUploadId?: number) => {
		const match = String(contentDisposition || '').match(/filename="?([^";]+)"?/i)
		if (match?.[1]) return match[1]
		return `manual_upload_${fallbackUploadId || 'export'}.csv`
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
			addNotification?.('error', err?.response?.data?.detail || 'Failed to download reconstructed data')
		} finally {
			setDownloadingUploadId(null)
		}
	}

	const toggleSelectedUpload = (uploadId: number) => {
		setSelectedUploadIds((prev) => prev.includes(uploadId) ? prev.filter((id) => id !== uploadId) : [...prev, uploadId])
	}

	const toggleSelectAllUploads = () => {
		const uploadIds = uploads.map((upload) => upload.upload_id)
		setSelectedUploadIds((prev) => uploadIds.every((id) => prev.includes(id)) ? [] : uploadIds)
	}

	const deleteSingleUpload = async (upload: UploadRecord) => {
		const confirmed = window.confirm(`Delete upload #${upload.upload_id} (${upload.filename})? This will remove its reconstructed rows, schedules, and violations.`)
		if (!confirmed) return

		setDeletingUploadIds((prev) => [...prev, upload.upload_id])
		try {
			await uploadAPI.deleteUpload(upload.upload_id)
			if (selectedUploadId === upload.upload_id) {
				setSelectedUploadId(null)
				setShowCompletenessModal(false)
				setShowViolationsModal(false)
				setCompletenessData(null)
				setViolationsData(null)
				setSearchParams({})
			}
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
			if (selectedUploadId != null && selectedUploadIds.includes(selectedUploadId)) {
				setSelectedUploadId(null)
				setShowCompletenessModal(false)
				setShowViolationsModal(false)
				setCompletenessData(null)
				setViolationsData(null)
				setSearchParams({})
			}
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

	const selectedUpload = useMemo(() => {
		if (selectedUploadId == null) return null
		return uploads.find((upload) => upload.upload_id === selectedUploadId) || null
	}, [selectedUploadId, uploads])

	const computeMetrics = (upload: UploadRecord) => {
		const scheduleCount = Number(upload?.total_entries ?? 0)
		const totalPenalty = Number(upload?.total_penalty_points ?? 0)
		const hardCount = Number(upload?.hard_violation_count ?? 0)
		const softCount = Number(upload?.soft_violation_count ?? Math.max(0, Number(upload?.total_violations ?? 0) - hardCount))
		const completeness = Number(upload?.completeness_score ?? 0)

		const sumPenalties = Number(sumRulePenalties ?? 0)
		const maxPenalty = Math.max(0, scheduleCount * sumPenalties)
		const points = Math.max(0, maxPenalty - totalPenalty)

		if (scheduleCount <= 0) {
			return { scheduleCount, totalPenalty, maxPenalty, points, csr: 0, hardCount, softCount, completeness }
		}

		const hardRate = hardCount / scheduleCount
		const softRate = softCount / scheduleCount
		const penaltyRate = totalPenalty / Math.max(1, scheduleCount * 10)

		let csr = 100
		csr -= hardRate * 100
		csr -= softRate * 25
		csr -= penaltyRate * 25
		csr = Math.max(0, Math.min(100, csr))

		return { scheduleCount, totalPenalty, maxPenalty, points, csr, hardCount, softCount, completeness }
	}

	const completenessStats = useMemo(() => {
		const rows = completenessData?.raw_rows || []
		const totalRows = rows.length
		const completeRows = rows.filter((row) => row.is_valid).length
		const missingRooms = rows.filter((row) => !normalizeText(row.room)).length
		const missingTeachers = rows.filter((row) => !normalizeText(row.teacher)).length
		return { totalRows, completeRows, missingRooms, missingTeachers }
	}, [completenessData])

	const canReconstruct = (upload?: UploadRecord | null) => Number(upload?.completeness_score ?? 0) < 100

	const missingFieldLines = useMemo(() => {
		if (!selectedUpload || selectedUpload.evaluation_mode === 'full') return []
		return String(selectedUpload.error_summary || '')
			.split('\n')
			.map((line) => line.trim())
			.filter((line) => line.startsWith('Row '))
	}, [selectedUpload])

	const usedUploadOnlyFallback = useMemo(() => {
		return selectedUpload?.evaluation_mode === 'full' && String(selectedUpload?.error_summary || '').includes('Upload-only fallback rows:')
	}, [selectedUpload])

	const selectedMetrics = useMemo(() => {
		return selectedUpload ? computeMetrics(selectedUpload) : null
	}, [selectedUpload, sumRulePenalties])

	const selectedCheckerMetric = useMemo(() => getCheckerMetricSummary(selectedUpload), [selectedUpload])

	const allUploadsSelected = uploads.length > 0 && uploads.every((upload) => selectedUploadIds.includes(upload.upload_id))

	const handleSelectUpload = (uploadId: number) => {
		setSelectedUploadId(uploadId)
		setSearchParams({ uploadId: String(uploadId) })
	}

	const renderViolationSection = (
		title: string,
		description: string,
		summary: any[],
		violations: any[],
		accentClasses: {
			container: string
			badge: string
			summaryCard: string
			title: string
		}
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
					{summary.map((item: any) => (
						<div key={String(item.rule_code)} className={`rounded-xl border p-3 ${accentClasses.summaryCard}`}>
							<div className="flex items-start justify-between gap-3">
								<div>
									<div className="font-mono text-sm font-semibold text-slate-900">{item.rule_code}</div>
									<div className="mt-1 text-sm text-slate-700">{item.rule_name}</div>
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
					{violations.map((violation: any, index: number) => (
						<div key={`${String(violation?.rule_code || 'rule')}-${index}`} className="rounded-xl border border-slate-200 bg-white p-4">
							<div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
								<div className="min-w-0 flex-1 space-y-2">
									<div className="flex flex-wrap items-center gap-2">
										<div className={`rounded-full px-2.5 py-1 text-xs font-semibold ${accentClasses.badge}`}>{String(violation?.rule_code || '-')}</div>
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
										<div className="mt-1 text-slate-900">{String(violation?.day_of_week || '-')}</div>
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
		<div className="space-y-6">
			<section className="rounded-[1.75rem] border border-slate-200 bg-white p-6 shadow-[0_18px_55px_-35px_rgba(15,23,42,0.35)]">
				<div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
					<div className="space-y-3">
						<div className="inline-flex items-center gap-2 rounded-full border border-blue-200 bg-blue-50 px-3 py-1 text-xs font-semibold uppercase tracking-[0.2em] text-blue-700">
							<Wrench size={14} />
							Manual Reconstruction
						</div>
						<h1 className="text-3xl font-bold tracking-tight text-slate-900">Fix incomplete uploads, run reconstruction, and review exact results.</h1>
						<p className="max-w-3xl text-sm leading-6 text-slate-600">
							This page now handles everything after manual checking: missing-field repair, solver reconstruction, exact violations, metrics, and CSV download. Use the checker page only to upload raw data.
						</p>
					</div>
					<div className="flex flex-wrap items-center gap-3">
						<Link to="/manual-checker" className="inline-flex items-center gap-2 rounded-full border border-slate-200 px-4 py-2 text-sm font-semibold text-slate-700 transition hover:border-slate-300 hover:bg-slate-50">
							<ArrowLeft size={16} />
							Back to Manual Checker
						</Link>
						<button type="button" className="inline-flex items-center gap-2 rounded-full bg-slate-900 px-4 py-2 text-sm font-semibold text-white transition hover:bg-slate-800" onClick={() => void loadUploads()}>
							<RefreshCw size={16} />
							Refresh uploads
						</button>
					</div>
				</div>
			</section>

			<div className="rounded-[1.75rem] border border-slate-200 bg-white p-6 shadow-[0_18px_55px_-35px_rgba(15,23,42,0.35)]">
				<div className="mb-4 rounded-2xl border border-slate-200 bg-slate-50 p-4 text-sm text-slate-700">
					Reconstruction is isolated here so upload, review, and fixing missing fields do not compete for the same space. Solver reconstruction no longer relaxes hard constraints; any hard violations shown after reconstruction come from the evaluated schedule, not from a hard-constraint-relaxed solver mode.
				</div>
				<div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
					<h2 className="text-lg font-semibold text-slate-900">Recent Uploads</h2>
					<div className="flex flex-wrap items-center gap-2">
						<button type="button" onClick={toggleSelectAllUploads} className="inline-flex items-center gap-2 rounded-full border border-slate-200 px-4 py-2 text-sm font-semibold text-slate-700 transition hover:border-slate-300 hover:bg-slate-50">
							{allUploadsSelected ? 'Clear selection' : 'Select all'}
						</button>
						<button type="button" onClick={deleteSelectedUploads} disabled={!selectedUploadIds.length || isDeletingBatch} className="inline-flex items-center gap-2 rounded-full border border-red-200 bg-red-50 px-4 py-2 text-sm font-semibold text-red-700 transition hover:bg-red-100 disabled:cursor-not-allowed disabled:opacity-50">
							<Trash2 size={16} />
							{isDeletingBatch ? 'Deleting...' : `Delete selected${selectedUploadIds.length ? ` (${selectedUploadIds.length})` : ''}`}
						</button>
					</div>
				</div>

				{selectedUpload ? (
					<div className="mb-4 mt-4 rounded-2xl border border-slate-200 bg-slate-50 p-4">
						<div className="flex flex-wrap items-center justify-between gap-3">
							<div className="text-sm text-slate-700">
								<span className="font-semibold">Selected Upload:</span> #{selectedUpload.upload_id} - {selectedUpload.filename}
							</div>
							<div className="flex gap-2 items-center">
								{selectedUpload.evaluation_mode !== 'full' && canReconstruct(selectedUpload) ? (
									<>
										<button className="btn" onClick={() => openCompleteness(selectedUpload.upload_id)}>Missing Fields Report</button>
										<select value={solverChoice} onChange={(e) => setSolverChoice(e.target.value as 'asp' | 'lp')} className="px-2 py-1 border rounded text-sm">
											<option value="asp">ASP</option>
											<option value="lp">LP</option>
										</select>
										<button className="btn btn-primary" disabled={reconstructingUploadId === selectedUpload.upload_id} onClick={() => reconstructUpload(selectedUpload.upload_id)}>
											{reconstructingUploadId === selectedUpload.upload_id ? 'Reconstructing...' : 'Reconstruct'}
										</button>
									</>
								) : (
									<>
										{selectedUpload.evaluation_mode === 'full' ? <button className="btn" onClick={() => openViolations(selectedUpload.upload_id)}>View Exact Violations</button> : null}
										<button className="btn" onClick={() => openCompleteness(selectedUpload.upload_id)}>View Uploaded Rows</button>
										<button className="btn btn-secondary" disabled={downloadingUploadId === selectedUpload.upload_id} onClick={() => downloadUploadCsv(selectedUpload.upload_id)}>{downloadingUploadId === selectedUpload.upload_id ? 'Downloading...' : 'Download CSV'}</button>
									</>
								)}
								<button className="btn" onClick={() => setSelectedUploadId(null)}>Clear</button>
							</div>
						</div>

						{(() => {
							const metrics = selectedMetrics
							if (!metrics) return null
							return (
								<div className="grid grid-cols-1 gap-3 mt-3 text-sm md:grid-cols-4 xl:grid-cols-8">
									<div className="p-2 bg-white rounded border"><div className="text-gray-500">Mode</div><div className="font-semibold uppercase">{selectedUpload.evaluation_mode || 'partial'}</div></div>
									<div className="p-2 bg-white rounded border"><div className="text-gray-500">Completeness</div><div className="font-semibold">{metrics.completeness.toFixed(2)}%</div></div>
									<div className="p-2 bg-white rounded border"><div className="text-gray-500">Checker Metric</div><div className={`font-semibold ${selectedCheckerMetric.tone}`}>{selectedCheckerMetric.value}</div></div>
									<div className="p-2 bg-white rounded border"><div className="text-gray-500">Raw Rows</div><div className="font-semibold">{Number(selectedUpload.total_raw_rows ?? 0).toLocaleString()}</div></div>
									<div className="p-2 bg-white rounded border"><div className="text-gray-500">Entries</div><div className="font-semibold">{metrics.scheduleCount.toLocaleString()}</div></div>
									<div className="p-2 bg-white rounded border"><div className="text-gray-500">Violation Points</div><div className="font-semibold">{metrics.totalPenalty.toLocaleString()}</div></div>
									<div className="p-2 bg-white rounded border"><div className="text-gray-500">Hard Safe</div><div className={`font-semibold ${metrics.hardCount === 0 ? 'text-green-700' : 'text-red-700'}`}>{metrics.hardCount === 0 ? 'Yes' : 'No'}</div></div>
									<div className="p-2 bg-white rounded border"><div className="text-gray-500">CSR</div><div className="font-semibold">{selectedUpload.evaluation_mode === 'full' ? `${metrics.csr.toFixed(2)}%` : 'Dataset lacking'}</div></div>
								</div>
							)
						})()}

						{selectedUpload.evaluation_mode !== 'full' && missingFieldLines.length > 0 ? (
							<div className="mt-4 rounded border border-amber-200 bg-amber-50 p-3 text-sm">
								<div className="font-semibold text-amber-900 mb-2">Missing Fields Report</div>
								<div className="space-y-1 text-amber-900">
									{missingFieldLines.slice(0, 8).map((line) => (
										<div key={line}>{line}</div>
									))}
									{missingFieldLines.length > 8 ? <div>Open the report to see the remaining rows.</div> : null}
								</div>
							</div>
						) : null}

						{usedUploadOnlyFallback ? (
							<div className="mt-4 rounded border border-blue-200 bg-blue-50 p-3 text-sm text-blue-900">
								This upload reached full evaluation using uploaded-row fallback data for unmatched offerings, rooms, or teachers, so the metrics reflect the uploaded schedule even when the DB had no exact offering match.
							</div>
						) : null}
					</div>
				) : null}

				{uploads.length === 0 ? (
					<p className="mt-4 text-gray-500">No uploads yet.</p>
				) : (
					<div className="overflow-x-auto mt-4">
						<table className="w-full">
							<thead className="bg-gray-100">
								<tr>
									<th className="px-3 py-2 text-left">Select</th>
									<th className="px-3 py-2 text-left">ID</th>
									<th className="px-3 py-2 text-left">Filename</th>
									<th className="px-3 py-2 text-left">Uploaded By</th>
									<th className="px-3 py-2 text-left">School Year</th>
									<th className="px-3 py-2 text-left">Semester</th>
									<th className="px-3 py-2 text-left">Mode</th>
									<th className="px-3 py-2 text-left">Completeness</th>
									<th className="px-3 py-2 text-left">Status</th>
									<th className="px-3 py-2 text-left">Uploaded At</th>
									<th className="px-3 py-2 text-left">Actions</th>
								</tr>
							</thead>
							<tbody>
								{uploads.map((upload) => {
									const isSelected = selectedUploadId === upload.upload_id
									const isMarked = selectedUploadIds.includes(upload.upload_id)
									const isDeleting = deletingUploadIds.includes(upload.upload_id)
									return (
										<tr key={upload.upload_id} className={`border-t hover:bg-gray-50 cursor-pointer ${isSelected ? 'bg-gray-50' : ''}`} onClick={() => handleSelectUpload(upload.upload_id)}>
											<td className="px-3 py-2" onClick={(e) => e.stopPropagation()}>
												<input type="checkbox" checked={isMarked} onChange={() => toggleSelectedUpload(upload.upload_id)} className="h-4 w-4 rounded border-slate-300 text-blue-600 focus:ring-blue-500" />
											</td>
											<td className="px-3 py-2">{upload.upload_id}</td>
											<td className="px-3 py-2">{upload.filename}</td>
											<td className="px-3 py-2">{upload.uploaded_by || '-'}</td>
											<td className="px-3 py-2">{typeof upload.academic_year === 'number' ? `${upload.academic_year}-${upload.academic_year + 1}` : (upload.academic_year || '-')}</td>
											<td className="px-3 py-2">{upload.semester}</td>
											<td className="px-3 py-2 uppercase">{upload.evaluation_mode || 'partial'}</td>
											<td className="px-3 py-2">{Number(upload.completeness_score ?? 0).toFixed(2)}%</td>
											<td className="px-3 py-2">{upload.validation_status || '-'}</td>
											<td className="px-3 py-2">{upload.upload_timestamp ? formatPhilippineDateTime(upload.upload_timestamp) : '-'}</td>
											<td className="px-3 py-2">
												<div className="flex gap-2" onClick={(e) => e.stopPropagation()}>
													<button type="button" className="btn btn-sm" onClick={() => openCompleteness(upload.upload_id)}>{upload.evaluation_mode === 'full' ? 'Rows' : 'Report'}</button>
													{upload.evaluation_mode === 'full' ? (
														<>
															<button type="button" className="btn btn-sm btn-secondary" onClick={() => openViolations(upload.upload_id)}>Violations</button>
															<button type="button" className="btn btn-sm" disabled={downloadingUploadId === upload.upload_id} onClick={() => downloadUploadCsv(upload.upload_id)}>{downloadingUploadId === upload.upload_id ? '...' : 'Download'}</button>
														</>
													) : canReconstruct(upload) ? (
														<button type="button" className="btn btn-sm btn-primary" disabled={reconstructingUploadId === upload.upload_id} onClick={() => reconstructUpload(upload.upload_id)}>
															{reconstructingUploadId === upload.upload_id ? 'Running...' : 'Reconstruct'}
														</button>
													) : null}
													<button type="button" className="btn btn-sm btn-secondary text-red-600 hover:bg-red-50" disabled={isDeleting || isDeletingBatch} onClick={() => void deleteSingleUpload(upload)}>
														{isDeleting ? 'Deleting...' : 'Delete'}
													</button>
												</div>
											</td>
										</tr>
									)
								})}
							</tbody>
						</table>
					</div>
				)}
			</div>

			{showCompletenessModal && (
				<div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50">
					<div className="bg-white rounded-lg shadow-xl max-w-7xl w-full mx-4 max-h-[85vh] flex flex-col">
						<div className="flex items-center justify-between p-4 border-b">
							<div>
								<h3 className="text-lg font-semibold">Raw Upload Completeness</h3>
								<div className="text-sm text-gray-500">Upload #{completenessData?.upload_id} - {completenessData?.filename}</div>
							</div>
							<button onClick={() => setShowCompletenessModal(false)} className="text-gray-500 hover:text-gray-700">X</button>
						</div>

						<div className="p-4 border-b bg-gray-50">
							<div className="grid grid-cols-1 md:grid-cols-5 gap-3 text-sm">
								<div className="p-3 bg-white rounded border"><div className="text-gray-500">Mode</div><div className="font-semibold uppercase">{completenessData?.evaluation_mode || 'partial'}</div></div>
								<div className="p-3 bg-white rounded border"><div className="text-gray-500">Complete Rows</div><div className="font-semibold">{completenessStats.completeRows} / {completenessStats.totalRows}</div></div>
								<div className="p-3 bg-white rounded border"><div className="text-gray-500">Missing Rooms</div><div className="font-semibold">{completenessStats.missingRooms}</div></div>
								<div className="p-3 bg-white rounded border"><div className="text-gray-500">Missing Teachers</div><div className="font-semibold">{completenessStats.missingTeachers}</div></div>
								<div className="p-3 bg-white rounded border"><div className="text-gray-500">Completeness</div><div className="font-semibold">{Number(completenessData?.completeness_score ?? 0).toFixed(2)}%</div></div>
							</div>

							{completenessData?.evaluation_mode !== 'full' && canReconstruct(completenessData) ? (
								<div className="flex gap-2 items-center mt-3">
									<select value={solverChoice} onChange={(e) => setSolverChoice(e.target.value as 'asp' | 'lp')} className="px-2 py-1 border rounded text-sm">
										<option value="asp">ASP</option>
										<option value="lp">LP</option>
									</select>
									<button className="btn btn-primary" disabled={!completenessData || reconstructingUploadId === completenessData.upload_id} onClick={() => completenessData && reconstructUpload(completenessData.upload_id)}>
										{reconstructingUploadId === completenessData?.upload_id ? 'Reconstructing...' : 'Reconstruct for Full Evaluation'}
									</button>
								</div>
							) : (
								<div className="mt-3 text-sm text-gray-600">{completenessData?.evaluation_mode === 'full' ? 'This upload is already fully evaluated. Metrics and violations are available without reconstruction.' : 'All fields are already filled. Review the uploaded rows or the validation report instead of reconstructing.'}</div>
							)}
						</div>

						<div className="p-4 overflow-y-auto flex-1">
							{completenessLoading ? (
								<div className="text-center py-8 text-gray-500">Loading raw rows...</div>
							) : !(completenessData?.raw_rows || []).length ? (
								<div className="text-center py-8 text-gray-500">No raw rows found.</div>
							) : (
								<div className="overflow-x-auto border rounded-lg">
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
												<th className="px-3 py-2 text-left">Action</th>
											</tr>
										</thead>
										<tbody>
											{(completenessData?.raw_rows || []).map((row) => (
												<tr key={row.raw_row_id} className={`border-t ${row.is_valid ? 'bg-white' : 'bg-amber-50'}`}>
													<td className="px-3 py-2">{row.row_index}</td>
													<td className="px-3 py-2"><input className="w-28 px-2 py-1 border rounded" value={row.subject_code || ''} onChange={(e) => updateLocalRawRow(row.raw_row_id, 'subject_code', e.target.value)} /></td>
													<td className="px-3 py-2"><input className="w-24 px-2 py-1 border rounded" value={row.section || ''} onChange={(e) => updateLocalRawRow(row.raw_row_id, 'section', e.target.value)} /></td>
													<td className="px-3 py-2"><input className="w-20 px-2 py-1 border rounded" value={row.day || ''} onChange={(e) => updateLocalRawRow(row.raw_row_id, 'day', e.target.value)} /></td>
													<td className="px-3 py-2"><input className="w-24 px-2 py-1 border rounded" value={row.time_from || ''} onChange={(e) => updateLocalRawRow(row.raw_row_id, 'time_from', e.target.value)} /></td>
													<td className="px-3 py-2"><input className="w-24 px-2 py-1 border rounded" value={row.time_to || ''} onChange={(e) => updateLocalRawRow(row.raw_row_id, 'time_to', e.target.value)} /></td>
													<td className="px-3 py-2"><input className="w-28 px-2 py-1 border rounded" value={row.room || ''} onChange={(e) => updateLocalRawRow(row.raw_row_id, 'room', e.target.value)} /></td>
													<td className="px-3 py-2"><input className="w-48 px-2 py-1 border rounded" value={row.teacher || ''} onChange={(e) => updateLocalRawRow(row.raw_row_id, 'teacher', e.target.value)} /></td>
													<td className="px-3 py-2">
														<div className="font-medium">{row.validation_status || '-'}</div>
														<div className="text-xs text-gray-500 max-w-xs">{row.status_message || '-'}</div>
													</td>
													<td className="px-3 py-2">
														<button className="btn btn-sm btn-secondary" disabled={savingRowId === row.raw_row_id} onClick={() => saveRawRow(row)}>
															{savingRowId === row.raw_row_id ? 'Saving...' : 'Save'}
														</button>
													</td>
												</tr>
											))}
										</tbody>
									</table>
								</div>
							)}
						</div>

						<div className="p-4 border-t flex justify-end">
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
								<h3 className="text-lg font-semibold text-slate-900">Violations for Upload #{violationsData?.upload_id}</h3>
								<p className="mt-1 text-sm text-slate-500">Exact evaluation results, grouped into hard and soft constraints.</p>
							</div>
							<div className="flex items-center gap-2">
								{violationsData?.upload_id ? <button className="btn btn-sm btn-secondary" disabled={downloadingUploadId === violationsData.upload_id} onClick={() => downloadUploadCsv(violationsData.upload_id)}>{downloadingUploadId === violationsData.upload_id ? 'Downloading...' : 'Download CSV'}</button> : null}
								<button onClick={() => setShowViolationsModal(false)} className="text-gray-500 hover:text-gray-700">X</button>
							</div>
						</div>

						<div className="flex-1 overflow-y-auto p-5">
							{violationsLoading ? (
								<div className="text-center py-8 text-gray-500">Loading details...</div>
							) : (
								<>
									{violationsData?.metrics ? (
										<div className="mb-6 grid gap-3 text-sm md:grid-cols-2 xl:grid-cols-4">
											<div className="rounded-xl border border-slate-200 bg-slate-50 p-4"><div className="text-xs font-medium uppercase tracking-[0.16em] text-slate-500">CSR</div><div className="mt-2 text-2xl font-semibold text-slate-900">{Number(violationsData.metrics.csr ?? 0).toFixed(2)}%</div></div>
											<div className="rounded-xl border border-slate-200 bg-slate-50 p-4"><div className="text-xs font-medium uppercase tracking-[0.16em] text-slate-500">Violation Points</div><div className="mt-2 text-2xl font-semibold text-slate-900">{Number(violationsData.metrics.total_penalty_points ?? 0).toLocaleString()}</div><div className="mt-1 text-xs text-slate-500">of {Number(violationsData.metrics.max_penalty_points ?? 0).toLocaleString()} max points</div></div>
											<div className="rounded-xl border border-slate-200 bg-slate-50 p-4"><div className="text-xs font-medium uppercase tracking-[0.16em] text-slate-500">Hard Violations</div><div className={`mt-2 text-2xl font-semibold ${Number(violationsData.metrics.hard_violation_count ?? 0) === 0 ? 'text-green-700' : 'text-red-700'}`}>{Number(violationsData.metrics.hard_violation_count ?? 0).toLocaleString()}</div><div className="mt-1 text-xs text-slate-500">Soft: {Number(violationsData.metrics.soft_violation_count ?? 0).toLocaleString()}</div></div>
											<div className="rounded-xl border border-slate-200 bg-slate-50 p-4"><div className="text-xs font-medium uppercase tracking-[0.16em] text-slate-500">Completeness</div><div className="mt-2 text-2xl font-semibold text-slate-900">{Number(violationsData.metrics.completeness_score ?? 0).toFixed(2)}%</div><div className="mt-1 text-xs text-slate-500">Remaining points: {Number(violationsData.metrics.points ?? 0).toLocaleString()}</div></div>
										</div>
									) : null}
									{(() => {
										const allViolations = Array.isArray(violationsData?.violations) ? violationsData.violations : []
										if (!allViolations.length) {
											return <div className="rounded-xl border border-dashed border-slate-300 bg-slate-50 px-4 py-8 text-center text-sm text-slate-500">No violations found for this upload.</div>
										}

										const allSummary = Array.isArray(violationsData?.summary) ? violationsData.summary : []
										const hardSummary = allSummary.filter((summary: any) => isHardViolation(summary.constraint_type, summary.rule_code))
										const softSummary = allSummary.filter((summary: any) => !isHardViolation(summary.constraint_type, summary.rule_code))
										const hardViolations = allViolations.filter((violation: any) => isHardViolation(violation.constraint_type, violation.rule_code))
										const softViolations = allViolations.filter((violation: any) => !isHardViolation(violation.constraint_type, violation.rule_code))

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