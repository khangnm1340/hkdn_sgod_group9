import { useMutation } from '@tanstack/react-query';
import { Eye, EyeOff } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { getApiErrorMessage } from '../../lib/api-client';
import { useAuth } from '../../lib/auth-context';
import { validateLogin, type LoginErrors } from '../../lib/auth-validation';

export function LoginPage() {
  const navigate = useNavigate();
  const { login } = useAuth();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [errors, setErrors] = useState<LoginErrors>({});

  const loginMutation = useMutation({
    mutationFn: login,
    onSuccess: () => navigate('/projects', { replace: true }),
  });

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();

    const nextErrors = validateLogin(email, password);
    if (Object.keys(nextErrors).length > 0) {
      setErrors(nextErrors);
      return;
    }

    setErrors({});
    loginMutation.mutate({ email: email.trim(), password });
  };

  return (
    <section className="auth-card" aria-labelledby="login-heading">
      <h1 id="login-heading" className="auth-heading">
        WELCOME TO
        <span className="auth-heading__brand">LABEL SPACE</span>
      </h1>

      <form className="auth-form" onSubmit={handleSubmit} noValidate>
        <div className="auth-field-underline">
          <input
            id="login-email"
            name="email"
            type="email"
            autoComplete="email"
            placeholder="Email"
            aria-label="Email"
            aria-invalid={Boolean(errors.email)}
            aria-describedby={errors.email ? 'login-email-error' : undefined}
            value={email}
            onChange={(event) => {
              setEmail(event.target.value);
              if (errors.email) setErrors((prev) => ({ ...prev, email: undefined }));
              if (loginMutation.isError) loginMutation.reset();
            }}
            className={`auth-input-underline${errors.email ? ' auth-input-underline--error' : ''}`}
          />
          {errors.email && (
            <p id="login-email-error" className="auth-error-text" role="alert">
              {errors.email}
            </p>
          )}
        </div>

        <div className="auth-field-underline auth-field-underline--password">
          <div className="auth-input-wrap">
            <input
              id="login-password"
              name="password"
              type={showPassword ? 'text' : 'password'}
              autoComplete="current-password"
              placeholder="Password"
              aria-label="Password"
              aria-invalid={Boolean(errors.password)}
              aria-describedby={errors.password ? 'login-password-error' : undefined}
              value={password}
              onChange={(event) => {
                setPassword(event.target.value);
                if (errors.password) setErrors((prev) => ({ ...prev, password: undefined }));
                if (loginMutation.isError) loginMutation.reset();
              }}
              className={`auth-input-underline${errors.password ? ' auth-input-underline--error' : ''}`}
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
            <p id="login-password-error" className="auth-error-text" role="alert">
              {errors.password}
            </p>
          )}
        </div>

        <div className="auth-forgot-row">
          <Link to="/forgot-password" className="auth-forgot-link">
            Forgot Password?
          </Link>
        </div>

        {loginMutation.isError && (
          <p className="auth-error-text" role="alert">
            {getApiErrorMessage(loginMutation.error, 'Invalid email or password.')}
          </p>
        )}

        <div className="auth-submit-wrap">
          <button
            type="submit"
            className="auth-submit-btn"
            disabled={loginMutation.isPending}
          >
            {loginMutation.isPending ? 'Signing In...' : 'Sign In'}
          </button>
        </div>
      </form>

      <p className="auth-footer">
        Don&apos;t have an account?
        <Link to="/register" className="auth-footer-link">
          Sign up
        </Link>
      </p>
    </section>
  );
}
