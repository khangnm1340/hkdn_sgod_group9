import { apiClient } from '../lib/api-client';

export interface AuthUser {
  id: string | number;
  email: string;
  first_name: string;
  last_name: string;
}

export interface LoginPayload {
  email: string;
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
  password?: string;
}

export async function getCsrfApi(): Promise<void> {
  await apiClient.get('/auth/csrf/');
}

export async function getMeApi(): Promise<AuthUser> {
  const { data } = await apiClient.get<AuthUser>('/auth/me/');
  return data;
}

export async function loginApi(payload: LoginPayload): Promise<AuthUser> {
  const { data } = await apiClient.post<AuthUser>('/auth/login/', payload);
  return data;
}

export async function registerApi(payload: RegisterPayload): Promise<AuthUser> {
  const { data } = await apiClient.post<AuthUser>('/auth/register/', payload);
  return data;
}

export async function logoutApi(): Promise<void> {
  await apiClient.post('/auth/logout/');
}

export async function updateProfileApi(
  payload: UpdateProfilePayload,
): Promise<AuthUser> {
  const { data } = await apiClient.patch<AuthUser>('/auth/me/', payload);
  return data;
}

export async function requestPasswordResetApi(email: string): Promise<void> {
  await apiClient.post('/auth/password-reset/', { email });
}
