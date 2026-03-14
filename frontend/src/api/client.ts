import axios, { AxiosInstance, InternalAxiosRequestConfig, AxiosError } from 'axios'

const DEFAULT_API_BASE_URL = '/api'
const ENV_API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || '').trim()

const isLocalhostHost = (hostname: string) =>
  hostname === 'localhost' || hostname === '127.0.0.1' || hostname === '0.0.0.0'

let apiBaseUrl = ENV_API_BASE_URL || DEFAULT_API_BASE_URL

// If the env forces localhost but the UI is opened on a different host/IP,
// prefer the current hostname so LAN access works without extra config.
if (
  ENV_API_BASE_URL &&
  !isLocalhostHost(window.location.hostname) &&
  /localhost|127\.0\.0\.1|0\.0\.0\.0/.test(apiBaseUrl)
) {
  apiBaseUrl = `${window.location.protocol}//${window.location.hostname}:8000/api`
}

const API_BASE_URL = apiBaseUrl

const axiosInstance: AxiosInstance = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
  paramsSerializer: {
    indexes: null,
  },
})

// Add token to requests if available
axiosInstance.interceptors.request.use((config: InternalAxiosRequestConfig) => {
  const token = localStorage.getItem('auth_token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
}, (error: AxiosError) => {
  return Promise.reject(error)
})

// Handle response errors
axiosInstance.interceptors.response.use(
  (response: any) => response,
  (error: AxiosError) => {
    // If we have no response at all, this is almost always a network/baseURL issue
    // (backend not running, wrong port, CORS/proxy, etc.). Normalize to a {detail}
    // shape so pages can show a useful message.
    if (!error.response) {
      const baseURL = (error.config as any)?.baseURL || API_BASE_URL
      const detail = `Cannot reach API server (${baseURL}). Is the backend running?`

      return Promise.reject({
        ...error,
        response: {
          status: 0,
          statusText: 'Network Error',
          headers: {},
          config: error.config,
          data: { detail },
        } as any,
      })
    }

    if (error.response?.status === 401) {
      localStorage.removeItem('auth_token')
      window.location.href = '/login'
    }
    return Promise.reject(error)
  }
)

export default axiosInstance
