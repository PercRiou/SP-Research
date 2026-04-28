import { useEffect, useState } from 'react'
import { SolverRun, SolverStatistics } from '../api/types'
import { schedulerAPI } from '../api/endpoints'
import { CheckCircle, AlertCircle, Clock, Zap } from 'lucide-react'
import { formatPhilippineDateTime } from '../utils/philippineTime'
import {
  type ExplanationMode,
  buildUserFacingSolverError,
} from '../utils/solverExplanations'

interface Props {
  run: SolverRun
  hideFailureMessage?: boolean
}

export default function SolverProgress({ run, hideFailureMessage = false }: Props) {
  const isRunning = run.status === 'running'
  const isCompleted = run.status === 'completed'
  const isFailed = run.status === 'failed'
  const hasMessage = Boolean((run.error_message || '').trim())

  const formatNumber = (value: number | null | undefined) => Number(value ?? 0).toLocaleString()

  const [stats, setStats] = useState<SolverStatistics | null>(null)
  const [loadingStats, setLoadingStats] = useState(false)
  const [failureMode, setFailureMode] = useState<ExplanationMode>('simplified')
  const userFacingFailure = buildUserFacingSolverError(run.error_message || '')

  useEffect(() => {
    setFailureMode('simplified')
  }, [run.id, run.error_message, run.status])

  useEffect(() => {
    let mounted = true
    const loadStats = async () => {
      try {
        setLoadingStats(true)
        const resp = await schedulerAPI.getStatistics(run.id)
        if (!mounted) return
        setStats(resp)
      } catch (e) {
        console.error('Failed to load solver statistics', e)
      } finally {
        if (mounted) setLoadingStats(false)
      }
    }

    if (isCompleted) {
      loadStats()
    }

    return () => {
      mounted = false
    }
  }, [run, isCompleted])
  return (
    <div className="bg-gradient-to-r from-purple-50 to-blue-50 border border-purple-200 rounded-lg p-6 mb-6">
      <div className="flex items-start justify-between mb-6">
        <div>
          <h3 className="text-xl font-bold mb-2">Schedule #{run.id}</h3>
          <p className="text-gray-600">
            {run.academic_year}-{run.academic_year + 1}, Semester {run.semester}
          </p>
        </div>

        <div className="text-right">
          <div className="flex items-center gap-2 mb-2">
            {isRunning && (
              <div className="animate-spin">
                <Zap size={24} className="text-blue-600" />
              </div>
            )}
            {isCompleted && <CheckCircle size={24} className="text-green-600" />}
            {isFailed && <AlertCircle size={24} className="text-red-600" />}
            {run.status === 'pending' && <Clock size={24} className="text-yellow-600" />}
          </div>
          <p className="font-semibold text-lg">
            {run.status === 'running' && 'In Progress...'}
            {run.status === 'completed' && 'Completed'}
            {run.status === 'failed' && 'Failed'}
            {run.status === 'pending' && 'Pending'}
          </p>
        </div>
      </div>

      {/* Progress Bar */}
      {isRunning && (
        <div className="mb-6">
          <div className="w-full bg-gray-300 rounded-full h-2">
            <div className="bg-gradient-to-r from-blue-500 to-purple-500 h-2 rounded-full w-1/3 animate-pulse" />
          </div>
          <p className="text-sm text-gray-600 mt-2">
            Solver is running... (Check back in a few moments)
          </p>
        </div>
      )}

      {/* Error Message */}
      {isFailed && run.error_message && !hideFailureMessage && (
        <div className="bg-red-50 border border-red-200 rounded-lg p-4 mb-6">
          <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
            <p className="text-red-700 font-semibold">Error</p>
            <div className="inline-flex rounded-lg border border-red-200 bg-white p-0.5">
              <button
                type="button"
                onClick={() => setFailureMode('simplified')}
                className={`rounded-md px-3 py-1.5 text-xs font-medium transition ${
                  failureMode === 'simplified'
                    ? 'bg-red-100 text-red-800'
                    : 'text-gray-600 hover:bg-gray-100'
                }`}
              >
                Simplified
              </button>
              <button
                type="button"
                onClick={() => setFailureMode('technical')}
                className={`rounded-md px-3 py-1.5 text-xs font-medium transition ${
                  failureMode === 'technical'
                    ? 'bg-red-100 text-red-800'
                    : 'text-gray-600 hover:bg-gray-100'
                }`}
              >
                Technical
              </button>
            </div>
          </div>

          {failureMode === 'technical' ? (
            <p className="mt-3 text-red-600 whitespace-pre-wrap">{run.error_message}</p>
          ) : (
            <div className="mt-3 space-y-2 text-sm text-red-800">
              <div>
                <span className="font-semibold">What happened: </span>
                {userFacingFailure.summary}
              </div>
              <div>
                <span className="font-semibold">Why: </span>
                {userFacingFailure.why}
              </div>
              <div>
                <span className="font-semibold">What to change: </span>
                {userFacingFailure.whatToChange}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Warning Message (Completed runs may still carry warnings, e.g., relaxation mode) */}
      {isCompleted && hasMessage && (
        <div className="bg-yellow-50 border border-yellow-200 rounded-lg p-4 mb-6">
          <p className="text-yellow-800 font-semibold">Notice</p>
          <p className="text-yellow-800 whitespace-pre-wrap">{run.error_message}</p>
        </div>
      )}

      {/* Results */}
      {isCompleted && (
        <div className="grid grid-cols-1 items-start md:grid-cols-5 gap-4">
          <div className="bg-white rounded-lg p-4 border border-gray-200 flex flex-col">
            <p className="text-gray-600 text-sm font-medium mb-2">Total Time</p>
            <p className="text-2xl font-bold text-blue-600">
              {stats?.solver_time_seconds?.toFixed(2) ?? run.solver_time_seconds?.toFixed(2)}s
            </p>
          </div>

          <div className="bg-white rounded-lg p-4 border border-gray-200 flex flex-col">
            <p className="text-gray-600 text-sm font-medium mb-2">Total Violations</p>
            <p className={`text-2xl font-bold ${
              (stats?.total_violations || run.total_violations || 0) === 0 ? 'text-green-600' : 'text-yellow-600'
            }`}>
              {formatNumber(stats?.total_violations ?? run.total_violations ?? 0)}
            </p>

            <div className="mt-1 min-h-[2.75rem] text-sm">
              {stats ? (
                <>
                  <p className="text-red-600">Hard: {formatNumber(stats.hard_violations)}</p>
                  <p className="text-yellow-700">Soft: {formatNumber(stats.soft_violations)}</p>
                </>
              ) : null}
            </div>
          </div>

          <div className="bg-white rounded-lg p-4 border border-gray-200 flex flex-col">
            <p className="text-gray-600 text-sm font-medium mb-2">Penalty Points</p>
            <p className={`text-2xl font-bold ${
              (stats?.total_penalty_points || run.total_penalty_points || 0) === 0 ? 'text-green-600' : 'text-red-600'
            }`}>
              {formatNumber(stats?.total_penalty_points ?? run.total_penalty_points ?? 0)}
            </p>

            <div className="mt-1 min-h-[2.75rem] text-sm text-gray-600">
              {(stats?.max_penalty_points ?? 0) > 0 ? (
                <p>of {formatNumber(stats?.max_penalty_points)} max points</p>
              ) : null}
            </div>
          </div>

          <div className="bg-white rounded-lg p-4 border border-gray-200 flex flex-col">
            <p className="text-gray-600 text-sm font-medium mb-2">Maximum Points</p>
            <p className="text-2xl font-bold text-gray-800">
              {formatNumber(stats?.max_penalty_points ?? 0)}
            </p>
          </div>

          <div className="bg-white rounded-lg p-4 border border-gray-200 flex flex-col">
            <p className="text-gray-600 text-sm font-medium mb-2">Constraint Satisfaction</p>
            <p className={`text-2xl font-bold ${
              (stats?.hard_violations ?? 0) > 0
                ? 'text-red-600'
                : (stats?.compliance_percentage ?? 0) >= 95
                  ? 'text-green-600'
                  : (stats?.compliance_percentage ?? 0) >= 80
                    ? 'text-yellow-600'
                    : 'text-red-600'
            }`}>
              {loadingStats ? 'Loading...' : `${(stats?.compliance_percentage ?? 0).toFixed(1)}%`}
            </p>
          </div>
        </div>
      )}

      {/* Metadata */}
      <div className="grid grid-cols-2 gap-4 mt-6 pt-6 border-t border-purple-200">
        <div>
          <p className="text-gray-600 text-sm">Created</p>
          <p className="font-medium">
            {formatPhilippineDateTime(run.created_at)}
          </p>
        </div>
        <div>
          <p className="text-gray-600 text-sm">Last Updated</p>
          <p className="font-medium">
            {formatPhilippineDateTime(run.updated_at)}
          </p>
        </div>
      </div>
    </div>
  )
}
