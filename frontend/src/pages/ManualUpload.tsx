import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, CheckCircle2, FileSpreadsheet, Sparkles, Trash2, UploadCloud, Wand2 } from 'lucide-react'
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
									<div className="rounded-2xl border border-slate-200 bg-white/80 px-4 py-3">Complete rows get evaluated directly.</div>
									<div className="rounded-2xl border border-slate-200 bg-white/80 px-4 py-3">Missing room or teacher stays editable.</div>
									<div className="rounded-2xl border border-slate-200 bg-white/80 px-4 py-3">Reconstruction now lives on its own page.</div>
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
							<div className="rounded-full bg-blue-50 px-3 py-1 text-xs font-semibold text-blue-700">{partialCount} partial upload(s)</div>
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
							<Link to="/manual-reconstruct" className="inline-flex w-full items-center justify-center gap-2 rounded-2xl border border-slate-200 bg-white px-5 py-3 text-sm font-semibold text-slate-700 transition hover:border-slate-300 hover:bg-slate-50">
								Go to Manual Reconstruction
								<ArrowRight size={16} />
							</Link>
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

				{recentUploads.length === 0 ? (
					<div className="mt-6 rounded-[1.5rem] border border-dashed border-slate-300 bg-slate-50 px-6 py-10 text-center text-sm text-slate-500">
						No uploads yet. Start with the checker drop zone above.
					</div>
				) : (
					<div className="mt-6 space-y-3">
						{recentUploads.map((upload) => {
							const needsReconstruction = Number(upload.completeness_score ?? 0) < 100
							const gapSummary = summarizeUploadGaps(upload)
							const checkerMetric = getCheckerMetricSummary(upload)
							const targetPath = needsReconstruction
								? `/manual-reconstruct?uploadId=${upload.upload_id}`
								: `/manual-reconstruct?uploadId=${upload.upload_id}&view=violations`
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
												<div className={`rounded-full px-3 py-1 text-xs font-semibold ${needsReconstruction ? 'bg-amber-100 text-amber-800' : 'bg-blue-50 text-blue-700'}`}>
													{needsReconstruction ? 'Incomplete upload' : 'Complete upload'}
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
