import { apiClient } from '../lib/api-client';

export interface AuthUser {
  id: string | number;
  email: string;
  first_name: string;
  last_name: string;
}

export interface LoginPayload {
  email?: string;
  username?: string;
  password: string;
}

export interface RegisterPayload {
  email: string;
  username?: string;
  password: string;
  first_name: string;
  last_name?: string;
}

export interface UpdateProfilePayload {
  first_name?: string;
  last_name?: string;
  old_password?: string;
  new_password?: string;
}

export interface ChangePasswordPayload {
  old_password: string;
  new_password: string;
}

export async function getMeApi(): Promise<AuthUser> {
  const { data } = await apiClient.get<AuthUser>('/users/self');
  return data;
}

export async function loginApi(payload: LoginPayload): Promise<AuthUser> {
  await apiClient.post('/auth/login/', payload);
  return getMeApi();
}

function deriveUsernameFromEmail(email: string): string {
  const cleaned = email
    .trim()
    .toLowerCase()
    .replace('@', '_')
    .replace(/[^a-z0-9._+-]/g, '_')
    .replace(/_+/g, '_')
    .replace(/^_|_$/g, '');
  return (cleaned || `user_${Date.now()}`).slice(0, 150);
}

export async function registerApi(payload: RegisterPayload): Promise<AuthUser> {
  const username = payload.username?.trim() || deriveUsernameFromEmail(payload.email);
  await apiClient.post('/auth/registration/', {
    username,
    email: payload.email,
    password1: payload.password,
    password2: payload.password,
  });

  // dj-rest-auth creates the session automatically when ACCOUNT_EMAIL_VERIFICATION="none";
  // ensure session exists before patching first_name / last_name.
  let me: AuthUser;
  try {
    me = await getMeApi();
  } catch {
    me = await loginApi({ email: payload.email, password: payload.password });
  }

  if (payload.first_name || payload.last_name) {
    await updateProfileApi({
      first_name: payload.first_name,
      last_name: payload.last_name ?? '',
    });
    return getMeApi();
  }

  return me;
}

export async function logoutApi(): Promise<void> {
  await apiClient.post('/auth/logout/');
}

export async function updateProfileApi(
  payload: Pick<UpdateProfilePayload, 'first_name' | 'last_name'>,
): Promise<Pick<AuthUser, 'first_name' | 'last_name'>> {
  const { data } = await apiClient.patch<Pick<AuthUser, 'first_name' | 'last_name'>>(
    '/users/self',
    payload,
  );
  return data;
}

export async function changePasswordApi(
  payload: ChangePasswordPayload,
): Promise<void> {
  await apiClient.post('/auth/password/change/', {
    old_password: payload.old_password,
    new_password1: payload.new_password,
    new_password2: payload.new_password,
  });
}
