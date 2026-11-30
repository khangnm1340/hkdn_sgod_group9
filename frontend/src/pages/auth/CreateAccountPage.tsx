import { Eye, EyeOff } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../../lib/auth-context';
import { validateRegister, type RegisterErrors } from '../../lib/auth-validation';

export function CreateAccountPage() {
  const navigate = useNavigate();
  const { login } = useAuth();
  const [firstName, setFirstName] = useState('');
  const [lastName, setLastName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [errors, setErrors] = useState<RegisterErrors>({});

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();

    const nextErrors = validateRegister(firstName, email, password);
    if (Object.keys(nextErrors).length > 0) {
      setErrors(nextErrors);
      return;
    }

    setErrors({});
    // shortcut: mock registration without backend API, replace when POST /api/v1/auth/register/ is wired
    login({
      id: 'dev-user',
      email: email.trim(),
      first_name: firstName.trim(),
      last_name: lastName.trim(),
    });
    navigate('/projects');
  };

  return (
    <section
      className="auth-card auth-card--register"
      aria-labelledby="register-heading"
    >
      <h1 id="register-heading" className="auth-heading auth-heading--register">
        CREATE ACCOUNT
      </h1>

      <form className="auth-form" onSubmit={handleSubmit} noValidate>
        <div className="auth-row-2col">
          <div className="auth-field-box">
            <label htmlFor="register-first-name" className="auth-label">
              First Name
            </label>
            <input
              id="register-first-name"
              name="firstName"
              type="text"
              autoComplete="given-name"
              placeholder="Alex"
              aria-invalid={Boolean(errors.firstName)}
              aria-describedby={errors.firstName ? 'register-first-name-error' : undefined}
              value={firstName}
              onChange={(event) => {
                setFirstName(event.target.value);
                if (errors.firstName) setErrors((prev) => ({ ...prev, firstName: undefined }));
              }}
              className={`auth-input-box${errors.firstName ? ' auth-input-box--error' : ''}`}
            />
            {errors.firstName && (
              <p id="register-first-name-error" className="auth-error-text" role="alert">
                {errors.firstName}
              </p>
            )}
          </div>

          <div className="auth-field-box">
            <label htmlFor="register-last-name" className="auth-label">
              Last Name
            </label>
            <input
              id="register-last-name"
              name="lastName"
              type="text"
              autoComplete="family-name"
              value={lastName}
              onChange={(event) => setLastName(event.target.value)}
              className="auth-input-box"
            />
          </div>
        </div>

        <div className="auth-field-box">
          <label htmlFor="register-email" className="auth-label">
            Email
          </label>
          <input
            id="register-email"
            name="email"
            type="email"
            autoComplete="email"
            placeholder="alex@example.com"
            aria-invalid={Boolean(errors.email)}
            aria-describedby={errors.email ? 'register-email-error' : undefined}
            value={email}
            onChange={(event) => {
              setEmail(event.target.value);
              if (errors.email) setErrors((prev) => ({ ...prev, email: undefined }));
            }}
            className={`auth-input-box${errors.email ? ' auth-input-box--error' : ''}`}
          />
          {errors.email && (
            <p id="register-email-error" className="auth-error-text" role="alert">
              {errors.email}
            </p>
          )}
        </div>

        <div className="auth-field-box">
          <label htmlFor="register-password" className="auth-label">
            Password
          </label>
          <div className="auth-input-wrap">
            <input
              id="register-password"
              name="password"
              type={showPassword ? 'text' : 'password'}
              autoComplete="new-password"
              placeholder="Min. 8 characters"
              aria-invalid={Boolean(errors.password)}
              aria-describedby={errors.password ? 'register-password-error' : undefined}
              value={password}
              onChange={(event) => {
                setPassword(event.target.value);
                if (errors.password) setErrors((prev) => ({ ...prev, password: undefined }));
              }}
              className={`auth-input-box auth-input-box--password${errors.password ? ' auth-input-box--error' : ''}`}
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
          {errors.password && (
            <p id="register-password-error" className="auth-error-text" role="alert">
              {errors.password}
            </p>
          )}
        </div>

        <div className="auth-submit-wrap">
          <button type="submit" className="auth-submit-btn">
            Sign Up
          </button>
        </div>
      </form>

      <p className="auth-footer">
        Already have an account?
        <Link to="/login" className="auth-footer-link">
          Sign in
        </Link>
      </p>
    </section>
  );
}
