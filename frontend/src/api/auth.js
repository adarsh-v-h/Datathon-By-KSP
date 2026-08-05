// Auth API. Token is persisted in localStorage to survive page refreshes.

import { API_BASE } from '../config.js'

let _token = typeof window !== 'undefined' ? localStorage.getItem('ksp_auth_token') : null
let _officer = null

if (typeof window !== 'undefined') {
  try {
    const raw = localStorage.getItem('ksp_officer_profile')
    if (raw) {
      _officer = JSON.parse(raw)
    }
  } catch (e) {
    // ignore parsing errors
  }
}

export function getToken() {
  return _token
}

export function getOfficer() {
  return _officer
}

export function setToken(token, officer) {
  _token = token || null
  _officer = officer || null
  if (typeof window !== 'undefined') {
    if (_token) {
      localStorage.setItem('ksp_auth_token', _token)
    } else {
      localStorage.removeItem('ksp_auth_token')
    }
    if (_officer) {
      localStorage.setItem('ksp_officer_profile', JSON.stringify(_officer))
    } else {
      localStorage.removeItem('ksp_officer_profile')
    }
  }
}

export function clearToken() {
  _token = null
  _officer = null
  if (typeof window !== 'undefined') {
    localStorage.removeItem('ksp_auth_token')
    localStorage.removeItem('ksp_officer_profile')
    for (let i = localStorage.length - 1; i >= 0; i--) {
      const key = localStorage.key(i)
      if (key && (key.startsWith('ksp_analytics_cache_') || key.startsWith('ksp_ticker_'))) {
        localStorage.removeItem(key)
      }
    }
  }
}

export function isLoggedIn() {
  return _token !== null
}

/**
 * POST /api/auth/login
 * Returns { success: boolean, message?: string, officer?: object, captchaRequired?: boolean, retryAfter?: number }.
 */
export async function login(badgeNumber, password, recaptchaToken = null) {
  try {
    const payload = {
      badge_number: badgeNumber,
      password,
    }
    if (recaptchaToken) {
      payload.recaptcha_token = recaptchaToken
    }

    const response = await fetch(`${API_BASE}/api/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })

    const data = await response.json().catch(() => ({}))

    if (response.status === 429) {
      const retryAfterHeader = response.headers.get('Retry-After')
      const seconds = retryAfterHeader ? parseInt(retryAfterHeader, 10) : 900
      const minutes = Math.max(1, Math.ceil(seconds / 60))
      return {
        success: false,
        message: data.detail || `Too many login attempts. Account temporarily locked. Please try again in ${minutes} minutes.`,
        retryAfter: seconds,
      }
    }

    if (response.status === 400 && (response.headers.get('X-Captcha-Required') || (data.detail && data.detail.includes('CAPTCHA')))) {
      return {
        success: false,
        message: data.detail || 'CAPTCHA verification required due to recent failed login attempts.',
        captchaRequired: true,
      }
    }

    if (response.status === 401) {
      return { success: false, message: 'Invalid badge number or password.' }
    }

    if (!response.ok) {
      return { success: false, message: data.detail || 'Login failed. Please try again.' }
    }

    if (!data?.access_token) {
      return { success: false, message: 'Login failed. Invalid token received.' }
    }

    setToken(data.access_token, data.officer || null)
    return { success: true, officer: data.officer || null }
  } catch (err) {
    return {
      success: false,
      message: 'Cannot reach the server. Please check network connection.',
    }
  }
}

export async function logout() {
  const token = _token
  clearToken()
  if (!token) return
  try {
    await fetch(`${API_BASE}/api/auth/logout`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}` },
    })
  } catch (err) {
    // Stateless logout
  }
}
