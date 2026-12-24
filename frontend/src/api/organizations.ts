import { apiClient } from '../lib/api-client';
import {
  mapBackendInvitation,
  mapBackendMember,
  mapBackendOrganization,
  type BackendInvitationPayload,
  type BackendMemberPayload,
  type BackendOrganizationPayload,
  type OrgRole,
} from '../lib/org-store';

export type BackendOrganization = BackendOrganizationPayload;
export type BackendMember = BackendMemberPayload;
export type BackendInvitation = BackendInvitationPayload;
export { mapBackendInvitation, mapBackendMember, mapBackendOrganization };

export interface BackendOrganizationDetail extends BackendOrganization {
  my_role: OrgRole;
}

export async function listOrganizationsApi(): Promise<BackendOrganization[]> {
  const { data } = await apiClient.get<BackendOrganization[]>('/v1/organizations/');
  return data;
}

export async function createOrganizationApi(payload: {
  name: string;
  description?: string;
}): Promise<BackendOrganization> {
  const { data } = await apiClient.post<BackendOrganization>('/v1/organizations/', payload);
  return data;
}

export async function getOrganizationApi(orgId: string): Promise<BackendOrganizationDetail> {
  const { data } = await apiClient.get<BackendOrganizationDetail>(`/v1/organizations/${orgId}/`);
  return data;
}

export async function updateOrganizationApi(
  orgId: string,
  payload: { name?: string; description?: string },
): Promise<BackendOrganization> {
  const { data } = await apiClient.patch<BackendOrganization>(
    `/v1/organizations/${orgId}/`,
    payload,
  );
  return data;
}

export async function deleteOrganizationApi(orgId: string): Promise<void> {
  await apiClient.delete(`/v1/organizations/${orgId}/`);
}

export async function listMembersApi(orgId: string): Promise<BackendMember[]> {
  const { data } = await apiClient.get<BackendMember[]>(`/v1/organizations/${orgId}/members/`);
  return data;
}

export async function updateMemberRoleApi(
  orgId: string,
  userId: number,
  role: OrgRole,
): Promise<BackendMember> {
  const { data } = await apiClient.patch<BackendMember>(
    `/v1/organizations/${orgId}/members/${userId}/`,
    { role },
  );
  return data;
}

export async function removeMemberApi(orgId: string, userId: number): Promise<void> {
  await apiClient.delete(`/v1/organizations/${orgId}/members/${userId}/`);
}

export async function listOrgInvitationsApi(orgId: string): Promise<BackendInvitation[]> {
  const { data } = await apiClient.get<BackendInvitation[]>(
    `/v1/organizations/${orgId}/invitations/`,
  );
  return data;
}

export async function createInvitationApi(
  orgId: string,
  payload: { email: string; role: OrgRole },
): Promise<BackendInvitation> {
  const { data } = await apiClient.post<BackendInvitation>(
    `/v1/organizations/${orgId}/invitations/`,
    payload,
  );
  return data;
}

export async function revokeInvitationApi(
  orgId: string,
  invitationId: string,
): Promise<BackendInvitation> {
  const { data } = await apiClient.post<BackendInvitation>(
    `/v1/organizations/${orgId}/invitations/${invitationId}/revoke/`,
  );
  return data;
}

export async function listInboxInvitationsApi(): Promise<BackendInvitation[]> {
  const { data } = await apiClient.get<BackendInvitation[]>('/v1/invitations/');
  return data;
}

export async function respondInvitationApi(
  invitationId: string,
  decision: 'accept' | 'decline',
): Promise<BackendInvitation> {
  const { data } = await apiClient.post<BackendInvitation>(
    `/v1/invitations/${invitationId}/respond/`,
    { decision },
  );
  return data;
}
