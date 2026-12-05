import { useState, type FormEvent } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { confirmPasswordReset } from '../../api/client';
import { Eye, EyeOff } from '../../components/EyeIcons';
import { authErrorMessage, validateNewPassword } from '../../lib/auth-validation';

/** Opened from the link in the reset email: /reset-password?uid=…&token=… */
export function ResetPasswordPage() {
  const [params] = useSearchParams();
  const uid = params.get('uid') ?? '';
  const token = params.get('token') ?? '';
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | undefined>(undefined);
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const passwordError = password ? validateNewPassword(password) : 'Please enter a new password.';
    if (passwordError) {
      setError(passwordError);
      return;
    }
    setError(undefined);
    setBusy(true);
    try {
      await confirmPasswordReset(uid, token, password);
      setDone(true);
    } catch (err) {
      setError(authErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="auth-card auth-card--forgot" aria-labelledby="reset-heading">
      <h1 id="reset-heading" className="auth-heading auth-heading--forgot">
        RESET PASSWORD
      </h1>

      {!uid || !token ? (
        <p className="auth-subtitle">
          This reset link is incomplete. Open the link from the email again, or request a new one.
        </p>
      ) : done ? (
        <p className="auth-success-box" role="status">
          Your password has been reset. You can sign in with the new password now.
        </p>
      ) : (
        <>
          <p className="auth-subtitle">Choose a new password for your account.</p>
          <form className="auth-form" onSubmit={handleSubmit} noValidate>
            <div className="auth-field-forgot">
              <label htmlFor="reset-password" className="auth-label--forgot">
                New password
              </label>
              <div className="auth-input-wrap">
                <input
                  id="reset-password"
                  name="password"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete="new-password"
                  placeholder="Min. 8 characters"
                  aria-invalid={Boolean(error)}
                  aria-describedby={error ? 'reset-password-error' : undefined}
                  value={password}
                  onChange={(event) => {
                    setPassword(event.target.value);
                    if (error) setError(undefined);
                  }}
                  className={`auth-input-forgot${error ? ' auth-input-forgot--error' : ''}`}
                />
                <button
                  type="button"
                  className="auth-eye-btn"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  aria-pressed={showPassword}
                >
                  {showPassword ? <EyeOff size={18} aria-hidden="true" /> : <Eye size={18} aria-hidden="true" />}
                </button>
              </div>
              {error && (
                <p id="reset-password-error" className="auth-error-text" role="alert">
                  {error}
                </p>
              )}
            </div>

            <button type="submit" className="auth-submit-btn auth-submit-btn--forgot" disabled={busy}>
              {busy ? 'Saving…' : 'Set new password'}
            </button>
          </form>
        </>
      )}

      <div className="auth-back-wrap">
        <Link to={done ? '/login' : '/forgot-password'} className="auth-back-link">
          {done ? 'Back to Sign In' : 'Request a new link'}
        </Link>
      </div>
    </section>
  );
}
