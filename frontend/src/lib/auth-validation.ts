import { ApiError } from '../api/client';

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function validateEmail(
  email: string,
  emptyMessage = 'Please enter your email.',
): string | undefined {
  const trimmed = email.trim();
  if (!trimmed) return emptyMessage;
  if (!EMAIL_RE.test(trimmed)) return 'Please enter a valid email address.';
  return undefined;
}

export function validateNewPassword(password: string): string | undefined {
  if (!password.trim()) return 'Password cannot be blank spaces.';
  if (password.length < 8) return 'Password must be at least 8 characters.';
  return undefined;
}

export interface LoginErrors {
  email?: string;
  password?: string;
}

export function validateLogin(email: string, password: string): LoginErrors {
  const errors: LoginErrors = {};
  const emailError = validateEmail(email);
  if (emailError) errors.email = emailError;
  if (!password) errors.password = 'Please enter your password.';
  return errors;
}

export interface RegisterErrors {
  firstName?: string;
  email?: string;
  password?: string;
}

export function validateRegister(
  firstName: string,
  email: string,
  password: string,
): RegisterErrors {
  const errors: RegisterErrors = {};
  if (!firstName.trim()) errors.firstName = 'First name is required.';

  const emailError = validateEmail(email);
  if (emailError) errors.email = emailError;

  if (!password) {
    errors.password = 'Please enter a password.';
  } else {
    const passwordError = validateNewPassword(password);
    if (passwordError) errors.password = passwordError;
  }

  return errors;
}

export interface ProfileErrors {
  firstName?: string;
  password?: string;
}

export function validateProfile(
  firstName: string,
  newPassword: string,
): ProfileErrors {
  const errors: ProfileErrors = {};
  if (!firstName.trim()) errors.firstName = 'First name is required.';
  if (newPassword) {
    const passwordError = validateNewPassword(newPassword);
    if (passwordError) errors.password = passwordError;
  }
  return errors;
}

/** Text for an error from the auth API (login, register, profile, password reset). */
export function authErrorMessage(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.code === 'invalid_credentials') return 'Incorrect email or password.';
    return err.message;
  }
  if (err instanceof TypeError) return 'Cannot reach the server. Is the backend running?';
  return err instanceof Error ? err.message : 'Something went wrong. Please try again.';
}
