/** là nơi để check validate auth trước khi gửi request cho be, cũng như hiển thị trạng thái  */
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

function validateNewPassword(password: string): string | undefined {
  if (!password.trim()) return 'Password cannot be blank spaces.';
  if (password.length < 8) return 'Password must be at least 8 characters.';
  return undefined;
}

export interface LoginErrors {
  identifier?: string;
  password?: string;
}

export function validateLogin(identifier: string, password: string): LoginErrors {
  const errors: LoginErrors = {};
  const trimmed = identifier.trim();
  if (!trimmed) {
    errors.identifier = 'Please enter your email or username.';
  } else if (trimmed.includes('@')) {
    if (!EMAIL_RE.test(trimmed)) {
      errors.identifier = 'Please enter a valid email address.';
    }
  } else if (/\s/.test(trimmed)) {
    errors.identifier = 'Username cannot contain spaces.';
  }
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
  oldPassword?: string;
  password?: string;
}

export function validateProfile(
  firstName: string,
  newPassword: string,
  oldPassword = '',
): ProfileErrors {
  const errors: ProfileErrors = {};
  if (!firstName.trim()) errors.firstName = 'First name is required.';
  if (newPassword) {
    if (!oldPassword) {
      errors.oldPassword = 'Please enter your current password.';
    }
    const passwordError = validateNewPassword(newPassword);
    if (passwordError) errors.password = passwordError;
  }
  return errors;
}
