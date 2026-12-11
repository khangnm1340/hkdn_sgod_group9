import { useMutation } from '@tanstack/react-query';
import { Eye, EyeOff } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { getApiErrorMessage } from '../../lib/api-client';
import { useAuth } from '../../lib/auth-context';
import { validateProfile, type ProfileErrors } from '../../lib/auth-validation';
import './ProfileSettingsPage.css';

export function ProfileSettingsPage() {
  const navigate = useNavigate();
  const { user, updateProfile, logout } = useAuth();

  const [firstName, setFirstName] = useState(user?.first_name ?? '');
  const [lastName, setLastName] = useState(user?.last_name ?? '');
  const [oldPassword, setOldPassword] = useState('');
  const [password, setPassword] = useState('');
  const [showOldPassword, setShowOldPassword] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [errors, setErrors] = useState<ProfileErrors>({});
  const [saved, setSaved] = useState(false);

  const updateMutation = useMutation({
    mutationFn: updateProfile,
    onSuccess: (updatedUser) => {
      setFirstName(updatedUser.first_name);
      setLastName(updatedUser.last_name);
      setOldPassword('');
      setPassword('');
      setShowOldPassword(false);
      setShowPassword(false);
      setSaved(true);
    },
  });

  const logoutMutation = useMutation({
    mutationFn: logout,
    onSettled: () => navigate('/login', { replace: true }),
  });

  if (!user) return null;

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();

    const nextErrors = validateProfile(firstName, password, oldPassword);
    if (Object.keys(nextErrors).length > 0) {
      setErrors(nextErrors);
      setSaved(false);
      return;
    }

    setErrors({});
    setSaved(false);
    updateMutation.mutate({
      first_name: firstName.trim(),
      last_name: lastName.trim(),
      ...(password ? { old_password: oldPassword, new_password: password } : {}),
    });
  };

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
              value={user.email}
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
                if (updateMutation.isError) updateMutation.reset();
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
                if (updateMutation.isError) updateMutation.reset();
              }}
              className="profile-input"
            />
          </div>

          <div className="profile-field">
            <label htmlFor="profile-old-password" className="profile-label">
              Current Password
            </label>
            <div className="profile-input-wrap">
              <input
                id="profile-old-password"
                name="oldPassword"
                type={showOldPassword ? 'text' : 'password'}
                autoComplete="current-password"
                placeholder="Required only when changing password"
                aria-invalid={Boolean(errors.oldPassword)}
                aria-describedby={errors.oldPassword ? 'profile-old-password-error' : undefined}
                value={oldPassword}
                onChange={(event) => {
                  setOldPassword(event.target.value);
                  if (errors.oldPassword) setErrors((prev) => ({ ...prev, oldPassword: undefined }));
                  if (saved) setSaved(false);
                  if (updateMutation.isError) updateMutation.reset();
                }}
                className={`profile-input profile-input--password${errors.oldPassword ? ' profile-input--error' : ''}`}
              />
              <button
                type="button"
                className="profile-eye-btn"
                onClick={() => setShowOldPassword((prev) => !prev)}
                aria-label={showOldPassword ? 'Hide current password' : 'Show current password'}
                aria-pressed={showOldPassword}
              >
                {showOldPassword ? (
                  <EyeOff size={18} aria-hidden="true" />
                ) : (
                  <Eye size={18} aria-hidden="true" />
                )}
              </button>
            </div>
            {errors.oldPassword && (
              <p id="profile-old-password-error" className="profile-error-text" role="alert">
                {errors.oldPassword}
              </p>
            )}
          </div>

          <div className="profile-field">
            <label htmlFor="profile-password" className="profile-label">
              New Password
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
                  if (updateMutation.isError) updateMutation.reset();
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

          {updateMutation.isError && (
            <p className="profile-error-text" role="alert">
              {getApiErrorMessage(updateMutation.error, 'Could not update profile. Please try again.')}
            </p>
          )}

          <div className="profile-actions">
            <button
              type="submit"
              className="profile-btn profile-btn--primary"
              disabled={updateMutation.isPending}
            >
              {updateMutation.isPending ? 'Saving...' : 'Save Changes'}
            </button>
            <button
              type="button"
              className="profile-btn profile-btn--secondary"
              disabled={logoutMutation.isPending}
              onClick={() => logoutMutation.mutate()}
            >
              {logoutMutation.isPending ? 'Signing Out...' : 'Sign Out'}
            </button>
          </div>
        </form>
      </div>
    </section>
  );
}
