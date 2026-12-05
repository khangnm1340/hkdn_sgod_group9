import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { ApiError, getMe, logout, updateMe } from '../../api/client';
import { Eye, EyeOff } from '../../components/EyeIcons';
import { authErrorMessage, validateProfile, type ProfileErrors } from '../../lib/auth-validation';
import './ProfileSettingsPage.css';

export function ProfileSettingsPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const me = useQuery({ queryKey: ['me'], queryFn: getMe });

  const [firstName, setFirstName] = useState('');
  const [lastName, setLastName] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [errors, setErrors] = useState<ProfileErrors>({});
  const [formError, setFormError] = useState('');
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (me.data) {
      setFirstName(me.data.first_name);
      setLastName(me.data.last_name);
    }
  }, [me.data]);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();

    const nextErrors = validateProfile(firstName, password);
    if (Object.keys(nextErrors).length > 0) {
      setErrors(nextErrors);
      setSaved(false);
      return;
    }

    setErrors({});
    setFormError('');
    setBusy(true);
    try {
      // PATCH /auth/me/ — the name, plus the new password when one was typed
      const user = await updateMe({
        first_name: firstName.trim(),
        last_name: lastName.trim(),
        ...(password ? { password } : {}),
      });
      queryClient.setQueryData(['me'], user);
      setPassword('');
      setShowPassword(false);
      setSaved(true);
    } catch (err) {
      const message = authErrorMessage(err);
      if (err instanceof ApiError && err.field === 'password') setErrors({ password: message });
      else if (err instanceof ApiError && err.field === 'first_name') setErrors({ firstName: message });
      else setFormError(message);
      setSaved(false);
    } finally {
      setBusy(false);
    }
  };

  const handleSignOut = () => {
    logout();
    queryClient.clear();
    navigate('/login');
  };

  if (me.isPending) return <p className="hint">Loading…</p>;
  if (me.isError) return <div className="note r" role="alert">{me.error.message}</div>;
  const currentUser = me.data;

  return (
    <section className="profile-page" aria-label="Profile Settings">
      <div className="profile-toast-row">
        {saved && (
          <div className="profile-toast" role="status">
            The account information has been successfully updated
          </div>
        )}
      </div>

      <div className="profile-card">
        <form className="profile-form" onSubmit={handleSubmit} noValidate>
          <div className="profile-field">
            <label htmlFor="profile-email" className="profile-label">
              Email (Login Identifier)
            </label>
            <input
              id="profile-email"
              name="email"
              type="email"
              value={currentUser.email}
              readOnly
              aria-readonly="true"
              className="profile-input profile-input--readonly"
            />
          </div>

          <div className="profile-field">
            <label htmlFor="profile-first-name" className="profile-label">
              First Name
            </label>
            <input
              id="profile-first-name"
              name="firstName"
              type="text"
              autoComplete="given-name"
              aria-invalid={Boolean(errors.firstName)}
              aria-describedby={errors.firstName ? 'profile-first-name-error' : undefined}
              value={firstName}
              onChange={(event) => {
                setFirstName(event.target.value);
                if (errors.firstName) setErrors((prev) => ({ ...prev, firstName: undefined }));
                if (saved) setSaved(false);
              }}
              className={`profile-input${errors.firstName ? ' profile-input--error' : ''}`}
            />
            {errors.firstName && (
              <p id="profile-first-name-error" className="profile-error-text" role="alert">
                {errors.firstName}
              </p>
            )}
          </div>

          <div className="profile-field">
            <label htmlFor="profile-last-name" className="profile-label">
              Last Name
            </label>
            <input
              id="profile-last-name"
              name="lastName"
              type="text"
              autoComplete="family-name"
              value={lastName}
              onChange={(event) => {
                setLastName(event.target.value);
                if (saved) setSaved(false);
              }}
              className="profile-input"
            />
          </div>

          <div className="profile-field">
            <label htmlFor="profile-password" className="profile-label">
              Change Password
            </label>
            <div className="profile-input-wrap">
              <input
                id="profile-password"
                name="password"
                type={showPassword ? 'text' : 'password'}
                autoComplete="new-password"
                aria-invalid={Boolean(errors.password)}
                aria-describedby={errors.password ? 'profile-password-error' : undefined}
                value={password}
                onChange={(event) => {
                  setPassword(event.target.value);
                  if (errors.password) setErrors((prev) => ({ ...prev, password: undefined }));
                  if (saved) setSaved(false);
                }}
                className={`profile-input profile-input--password${errors.password ? ' profile-input--error' : ''}`}
              />
              <button
                type="button"
                className="profile-eye-btn"
                onClick={() => setShowPassword((prev) => !prev)}
                aria-label={showPassword ? 'Hide password' : 'Show password'}
                aria-pressed={showPassword}
              >
                {showPassword ? (
                  <EyeOff size={18} aria-hidden="true" />
                ) : (
                  <Eye size={18} aria-hidden="true" />
                )}
              </button>
            </div>
            {errors.password && (
              <p id="profile-password-error" className="profile-error-text" role="alert">
                {errors.password}
              </p>
            )}
          </div>

          {formError && (
            <p className="profile-error-text" role="alert">
              {formError}
            </p>
          )}

          <div className="profile-actions">
            <button type="submit" className="profile-btn profile-btn--primary" disabled={busy}>
              {busy ? 'Saving…' : 'Save Changes'}
            </button>
            <button
              type="button"
              className="profile-btn profile-btn--secondary"
              onClick={handleSignOut}
            >
              Sign Out
            </button>
          </div>
        </form>
      </div>
    </section>
  );
}
