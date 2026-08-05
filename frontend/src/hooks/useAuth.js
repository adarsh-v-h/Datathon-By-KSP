import { useCallback, useState } from 'react'
import {
  login as apiLogin,
  logout as apiLogout,
  isLoggedIn,
  getOfficer,
} from '../api/auth.js'

export function useAuth() {
  const [isAuthenticated, setIsAuthenticated] = useState(isLoggedIn())
  const [officer, setOfficer] = useState(getOfficer())
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState(null)
  const [captchaRequired, setCaptchaRequired] = useState(false)

  const login = useCallback(async (badgeNumber, password, recaptchaToken = null) => {
    setError(null)
    setIsLoading(true)
    try {
      const result = await apiLogin(badgeNumber, password, recaptchaToken)
      if (result.success) {
        setIsAuthenticated(true)
        setOfficer(result.officer || null)
        setCaptchaRequired(false)
        return { success: true }
      }
      setError(result.message || 'Login failed.')
      if (result.captchaRequired) {
        setCaptchaRequired(true)
      }
      return result
    } finally {
      setIsLoading(false)
    }
  }, [])

  const logout = useCallback(async () => {
    await apiLogout()
    setIsAuthenticated(false)
    setOfficer(null)
    setError(null)
    setCaptchaRequired(false)
  }, [])

  return { isAuthenticated, officer, isLoading, error, captchaRequired, login, logout }
}
