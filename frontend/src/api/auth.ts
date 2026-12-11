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

export interface ConfirmPasswordResetPayload {
  uid: string;
  token: string;
  new_password: string;
}

export async function getMeApi(): Promise<AuthUser> {
  const { data } = await apiClient.get<AuthUser>('/users/self');
  return data;
}

export async function loginApi(payload: LoginPayload): Promise<AuthUser> {
  const { data } = await apiClient.post<AuthUser>('/auth/login', payload);
  return data;
}

export async function registerApi(payload: RegisterPayload): Promise<AuthUser> {
  const { data } = await apiClient.post<AuthUser>('/auth/register', payload);
  return data;
}

export async function logoutApi(): Promise<void> {
  await apiClient.post('/auth/logout');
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
  await apiClient.post('/auth/password/change', payload);
}

export async function requestPasswordResetApi(email: string): Promise<void> {
  await apiClient.post('/auth/password/reset', { email });
}

export async function confirmPasswordResetApi(
  payload: ConfirmPasswordResetPayload,
): Promise<void> {
  await apiClient.post('/auth/password/reset/confirm', payload);
}
