import React, { useState, useEffect, useRef } from 'react';
import { useLang } from '../context/LangContext.jsx';

const RECAPTCHA_SITE_KEY = '6Ld3m24tAAAAAGwFxVJF8nU_x9TLboC9ORznIafo';

export default function LoginPage({ onLogin, isLoading, error }) {
  const { t } = useLang();
  const [badgeNumber, setBadgeNumber] = useState('');
  const [password, setPassword] = useState('');
  const [showPw, setShowPw] = useState(false);
  const [captchaRequired, setCaptchaRequired] = useState(false);
  const [recaptchaToken, setRecaptchaToken] = useState(null);
  const captchaContainerRef = useRef(null);

  const canSubmit = badgeNumber.trim().length > 0 && password.length > 0 && !isLoading;

  // Load Google reCAPTCHA script dynamically when CAPTCHA is required
  useEffect(() => {
    if (captchaRequired) {
      const scriptId = 'google-recaptcha-script';
      if (!document.getElementById(scriptId)) {
        const script = document.createElement('script');
        script.id = scriptId;
        script.src = 'https://www.google.com/recaptcha/api.js?onload=onCaptchaLoad&render=explicit';
        script.async = true;
        script.defer = true;
        document.head.appendChild(script);
      }

      window.onCaptchaLoad = () => {
        if (window.grecaptcha && captchaContainerRef.current) {
          try {
            window.grecaptcha.render(captchaContainerRef.current, {
              sitekey: RECAPTCHA_SITE_KEY,
              callback: (token) => setRecaptchaToken(token),
              'expired-callback': () => setRecaptchaToken(null),
            });
          } catch (e) {
            // Already rendered
          }
        }
      };

      if (window.grecaptcha && captchaContainerRef.current) {
        window.onCaptchaLoad();
      }
    }
  }, [captchaRequired]);

  async function handleSubmit(e) {
    e.preventDefault();
    if (!canSubmit) return;
    const res = await onLogin(badgeNumber.trim(), password, recaptchaToken);
    if (res && res.captchaRequired) {
      setCaptchaRequired(true);
    }
  }

  const isRateLimited = error && (error.includes('temporarily locked') || error.includes('Too many login attempts') || error.includes('429'));

  return (
    <div id="login-panel" style={{ display: 'block', opacity: 1, transform: 'translateY(0)' }}>
      <form onSubmit={handleSubmit} noValidate>
        <section className="login-card">
          <h2>{t('Authorized Sign In', 'ಅಧಿಕೃತ ಸೈನ್ ಇನ್')}</h2>

          {isRateLimited && (
            <div
              style={{
                background: 'rgba(239, 68, 68, 0.12)',
                border: '1px solid rgba(239, 68, 68, 0.4)',
                borderRadius: '8px',
                padding: '12px 16px',
                marginBottom: '16px',
                color: '#f87171',
                fontSize: '0.875rem',
                lineHeight: '1.4',
                display: 'flex',
                alignItems: 'flex-start',
                gap: '10px',
              }}
              role="alert"
            >
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" style={{ flexShrink: 0, marginTop: '2px' }}>
                <path d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
              </svg>
              <div>
                <strong>{t('Security Lockout Active', 'ಸುರಕ್ಷತಾ ಲಾಕ್‌ಔಟ್ ಸಕ್ರಿಯವಾಗಿದೆ')}</strong>
                <p style={{ margin: '4px 0 0 0', opacity: 0.9 }}>{error}</p>
              </div>
            </div>
          )}
          
          <div className="form-group">
            <label className="form-label">{t('Badge number', 'ಬ್ಯಾಡ್ಜ್ ಸಂಖ್ಯೆ')}</label>
            <input
              className="form-input"
              type="text"
              placeholder="e.g. 3254123"
              value={badgeNumber}
              onChange={(e) => setBadgeNumber(e.target.value)}
              disabled={isLoading || isRateLimited}
              autoComplete="username"
              spellCheck="false"
            />
          </div>

          <div className="form-group">
            <label className="form-label">{t('Password', 'ಗುಪ್ತಪದ')}</label>
            <div className="password-wrap">
              <input
                className="form-input"
                type={showPw ? 'text' : 'password'}
                placeholder={t('Enter your password', 'ನಿಮ್ಮ ಗುಪ್ತಪದವನ್ನು ನಮೂದಿಸಿ')}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                disabled={isLoading || isRateLimited}
                autoComplete="current-password"
              />
              <button
                type="button"
                className="eye-btn"
                onClick={() => setShowPw(!showPw)}
                aria-label="Toggle password"
                disabled={isLoading || isRateLimited}
              >
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round">
                  <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z" />
                  <circle cx="12" cy="12" r="3" />
                </svg>
              </button>
            </div>
          </div>

          {captchaRequired && (
            <div className="form-group" style={{ marginTop: '16px', display: 'flex', justifyContent: 'center' }}>
              <div ref={captchaContainerRef} />
            </div>
          )}

          <button
            type="submit"
            className="sign-in-btn"
            disabled={!canSubmit || isRateLimited || (captchaRequired && !recaptchaToken)}
          >
            {t(isLoading ? 'Authenticating…' : 'Sign in', isLoading ? 'ದೃಢೀಕರಿಸಲಾಗುತ್ತಿದೆ…' : 'ಸೈನ್ ಇನ್')}
          </button>

          {error && !isRateLimited && (
            <p className="login-error" role="alert" style={{ marginTop: '12px', textAlign: 'center', color: '#c64545', fontSize: '0.875rem' }}>
              {error}
            </p>
          )}

          <div className="system-notice">
            <p>
              <span>
                {t(
                  'This system is for authorized KSP personnel only. Unauthorized access is a punishable offence under the ',
                  'ಈ ವ್ಯವಸ್ಥೆಯು ಅಧಿಕೃತ ಕೆ.ಎಸ್.ಪಿ ಸಿಬ್ಬಂದಿಗೆ ಮಾತ್ರ ಸೀಮಿತವಾಗಿದೆ. ಅನಧಿಕೃತ ಪ್ರವೇಶವು '
                )}
              </span>
              <a href="#" onClick={(e) => e.preventDefault()}>
                {t('Information Technology Act, 2000', 'ಮಾಹಿತಿ ತಂತ್ರಜ್ಞಾನ ಕಾಯ್ದೆ, ೨೦೦೦')}
              </a>
              <span>
                {t(
                  ' and Karnataka Police Act. All sessions are monitored and logged.',
                  ' ಮತ್ತು ಕರ್ನಾಟಕ ಪೊಲೀಸ್ ಕಾಯ್ದೆಯಡಿ ಶಿಕ್ಷಾರ್ಹ ಅಪರಾಧವಾಗಿದೆ. ಎಲ್ಲಾ ಸೆಷನ್‌ಗಳನ್ನು ಮೇಲ್ವಿಚಾರಣೆ ಮಾಡಲಾಗುತ್ತದೆ ಮತ್ತು ರೆಕಾರ್ಡ್ ಮಾಡಲಾಗುತ್ತದೆ.'
                )}
              </span>
            </p>
          </div>
        </section>
      </form>
    </div>
  );
}
