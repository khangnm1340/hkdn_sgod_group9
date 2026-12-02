import { useMutation } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { requestPasswordResetApi } from '../../api/auth';
import { getApiErrorMessage } from '../../lib/api-client';
import { validateEmail } from '../../lib/auth-validation';

export function ForgotPasswordPage() {
  const [email, setEmail] = useState('');
  const [error, setError] = useState<string | undefined>(undefined);
  const [submittedEmail, setSubmittedEmail] = useState<string | null>(null);

  const resetMutation = useMutation({
    mutationFn: requestPasswordResetApi,
    onSuccess: (_, sentEmail) => setSubmittedEmail(sentEmail),
  });

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();

    const emailError = validateEmail(email, 'Please enter your email address.');
    if (emailError) {
      setError(emailError);
      setSubmittedEmail(null);
      return;
    }

    setError(undefined);
    setSubmittedEmail(null);
    resetMutation.mutate(email.trim());
  };

  return (
    <section
      className="auth-card auth-card--forgot"
      aria-labelledby="forgot-heading"
    >
      <h1 id="forgot-heading" className="auth-heading auth-heading--forgot">
        FORGOT PASSWORD?
      </h1>

      <p className="auth-subtitle">
        Enter the email address linked to your account.
        <br />
        We&apos;ll send you a link to reset your password.
      </p>

      {submittedEmail && (
        <p className="auth-success-box" role="status">
          If an account exists for <strong>{submittedEmail}</strong>, a password
          reset link has been sent.
        </p>
      )}

      <form className="auth-form" onSubmit={handleSubmit} noValidate>
        <div className="auth-field-forgot">
          <label htmlFor="forgot-email" className="auth-label--forgot">
            Email address
          </label>
          <input
            id="forgot-email"
            name="email"
            type="email"
            autoComplete="email"
            placeholder="you@example.com"
            aria-invalid={Boolean(error)}
            aria-describedby={error ? 'forgot-email-error' : undefined}
            value={email}
            onChange={(event) => {
              setEmail(event.target.value);
              if (error) setError(undefined);
              if (submittedEmail) setSubmittedEmail(null);
              if (resetMutation.isError) resetMutation.reset();
            }}
            className={`auth-input-forgot${error ? ' auth-input-forgot--error' : ''}`}
          />
          {error && (
            <p id="forgot-email-error" className="auth-error-text" role="alert">
              {error}
            </p>
          )}
        </div>

        {resetMutation.isError && (
          <p className="auth-error-text" role="alert">
            {getApiErrorMessage(resetMutation.error, 'Could not send reset link. Please try again.')}
          </p>
        )}

        <button
          type="submit"
          className="auth-submit-btn auth-submit-btn--forgot"
          disabled={resetMutation.isPending}
        >
          {resetMutation.isPending ? 'Sending...' : 'Send reset link'}
        </button>
      </form>

      <div className="auth-back-wrap">
        <Link to="/login" className="auth-back-link">
          Back to Sign In
        </Link>
      </div>
    </section>
  );
}
