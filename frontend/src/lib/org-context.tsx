import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';
import {
  createInvitationApi,
  createOrganizationApi,
  deleteOrganizationApi,
  getOrganizationApi,
  listInboxInvitationsApi,
  listMembersApi,
  listOrgInvitationsApi,
  listOrganizationsApi,
  mapBackendInvitation,
  mapBackendMember,
  mapBackendOrganization,
  removeMemberApi,
  respondInvitationApi,
  revokeInvitationApi,
  updateMemberRoleApi,
  updateOrganizationApi,
} from '../api/organizations';
import { getApiErrorMessage } from './api-client';
import { useAuth } from './auth-context';
import type { Organization, OrgInvitation, OrgRole } from './org-store';

const ACTIVE_ORG_STORAGE_KEY = 'label_space_active_org_id';

function loadStoredActiveOrgId(): string | null {
  try {
    return globalThis.localStorage?.getItem(ACTIVE_ORG_STORAGE_KEY) || null;
  } catch {
    return null;
  }
}

function saveStoredActiveOrgId(orgId: string | null): void {
  try {
    if (orgId) {
      globalThis.localStorage?.setItem(ACTIVE_ORG_STORAGE_KEY, orgId);
    } else {
      globalThis.localStorage?.removeItem(ACTIVE_ORG_STORAGE_KEY);
    }
  } catch {
    // ignore storage errors
  }
}

interface OrgContextValue {
  organizations: Organization[];
  invitations: OrgInvitation[];
  incomingInvitations: OrgInvitation[];
  /** null means Personal workspace */
  activeOrg: Organization | null;
  activeRole: OrgRole | null;
  isLoading: boolean;
  setActiveOrgId: (orgId: string | null) => void;
  createOrganization: (input: { name: string; description: string }) => Promise<Organization>;
  updateOrganization: (
    orgId: string,
    input: { name: string; description: string },
  ) => Promise<void>;
  deleteOrganization: (orgId: string) => Promise<void>;
  inviteMembers: (
    orgId: string,
    rows: Array<{ email: string; role: OrgRole }>,
  ) => Promise<number>;
  respondInvitation: (
    invitationId: string,
    decision: 'accept' | 'decline',
  ) => Promise<void>;
  revokeInvitation: (orgId: string, invitationId: string) => Promise<void>;
  updateMemberRole: (orgId: string, userId: number, role: OrgRole) => Promise<void>;
  removeMember: (orgId: string, userId: number) => Promise<void>;
}

const OrgContext = createContext<OrgContextValue | null>(null);

export function OrgProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const { isAuthenticated } = useAuth();
  const [activeOrgId, setActiveOrgIdState] = useState<string | null>(loadStoredActiveOrgId);

  const setActiveOrgId = useCallback((orgId: string | null) => {
    setActiveOrgIdState(orgId);
    saveStoredActiveOrgId(orgId);
  }, []);

  const orgsQuery = useQuery({
    queryKey: ['organizations'],
    queryFn: listOrganizationsApi,
    enabled: isAuthenticated,
  });

  const resolvedActiveOrgId = useMemo(() => {
    if (!isAuthenticated || !activeOrgId) return null;
    if (orgsQuery.isSuccess && !orgsQuery.data.some((o) => o.id === activeOrgId)) {
      return null;
    }
    return activeOrgId;
  }, [isAuthenticated, activeOrgId, orgsQuery.isSuccess, orgsQuery.data]);

  useEffect(() => {
    if (isAuthenticated && orgsQuery.isSuccess && activeOrgId && resolvedActiveOrgId === null) {
      saveStoredActiveOrgId(null);
    }
  }, [isAuthenticated, orgsQuery.isSuccess, activeOrgId, resolvedActiveOrgId]);

  const detailQuery = useQuery({
    queryKey: ['organization', resolvedActiveOrgId],
    queryFn: () => getOrganizationApi(resolvedActiveOrgId!),
    enabled: isAuthenticated && resolvedActiveOrgId !== null,
  });

  const membersQuery = useQuery({
    queryKey: ['organization', resolvedActiveOrgId, 'members'],
    queryFn: () => listMembersApi(resolvedActiveOrgId!),
    enabled: isAuthenticated && resolvedActiveOrgId !== null,
  });

  const activeRole: OrgRole | null = resolvedActiveOrgId ? (detailQuery.data?.my_role ?? null) : null;

  const orgInvitationsQuery = useQuery({
    queryKey: ['organization', resolvedActiveOrgId, 'invitations'],
    queryFn: () => listOrgInvitationsApi(resolvedActiveOrgId!),
    enabled: isAuthenticated && resolvedActiveOrgId !== null && activeRole === 'owner',
  });

  const inboxQuery = useQuery({
    queryKey: ['invitations', 'inbox'],
    queryFn: listInboxInvitationsApi,
    enabled: isAuthenticated,
  });

  const activeMembers = useMemo(
    () => (membersQuery.data ?? []).map(mapBackendMember),
    [membersQuery.data],
  );

  const organizations = useMemo(
    () =>
      (orgsQuery.data ?? []).map((org) =>
        mapBackendOrganization(org, org.id === resolvedActiveOrgId ? activeMembers : []),
      ),
    [orgsQuery.data, resolvedActiveOrgId, activeMembers],
  );

  const activeOrg = useMemo(() => {
    if (!resolvedActiveOrgId) return null;
    const base = detailQuery.data ?? orgsQuery.data?.find((o) => o.id === resolvedActiveOrgId);
    return base ? mapBackendOrganization(base, activeMembers) : null;
  }, [resolvedActiveOrgId, detailQuery.data, orgsQuery.data, activeMembers]);

  const invitations = useMemo(
    () => (orgInvitationsQuery.data ?? []).map(mapBackendInvitation),
    [orgInvitationsQuery.data],
  );

  const incomingInvitations = useMemo(
    () =>
      (inboxQuery.data ?? [])
        .map(mapBackendInvitation)
        .filter((inv) => inv.status === 'pending'),
    [inboxQuery.data],
  );

  const createOrganization = useCallback(
    async (input: { name: string; description: string }) => {
      const trimmedName = input.name.trim();
      if (!trimmedName) {
        throw new Error('Organization name is required.');
      }
      try {
        const created = await createOrganizationApi({
          name: trimmedName,
          description: input.description.trim(),
        });
        await queryClient.invalidateQueries({ queryKey: ['organizations'] });
        setActiveOrgId(created.id);
        return mapBackendOrganization(created);
      } catch (err) {
        throw new Error(getApiErrorMessage(err, 'Failed to create organization.'));
      }
    },
    [queryClient, setActiveOrgId],
  );

  const updateOrganization = useCallback(
    async (orgId: string, input: { name: string; description: string }) => {
      const trimmedName = input.name.trim();
      if (!trimmedName) {
        throw new Error('Organization name is required.');
      }
      try {
        await updateOrganizationApi(orgId, {
          name: trimmedName,
          description: input.description.trim(),
        });
        await Promise.all([
          queryClient.invalidateQueries({ queryKey: ['organizations'] }),
          queryClient.invalidateQueries({ queryKey: ['organization', orgId] }),
        ]);
      } catch (err) {
        throw new Error(getApiErrorMessage(err, 'Failed to update organization.'));
      }
    },
    [queryClient],
  );

  const deleteOrganization = useCallback(
    async (orgId: string) => {
      try {
        await deleteOrganizationApi(orgId);
        if (resolvedActiveOrgId === orgId) {
          setActiveOrgId(null);
        }
        await queryClient.invalidateQueries({ queryKey: ['organizations'] });
      } catch (err) {
        throw new Error(getApiErrorMessage(err, 'Failed to remove organization.'));
      }
    },
    [queryClient, resolvedActiveOrgId, setActiveOrgId],
  );

  const inviteMembers = useCallback(
    async (orgId: string, rows: Array<{ email: string; role: OrgRole }>) => {
      const validRows = rows
        .map((r) => ({ email: r.email.trim().toLowerCase(), role: r.role }))
        .filter((r) => r.email.length > 0);
      if (validRows.length === 0) {
        throw new Error('Enter at least one email address.');
      }

      const seen = new Set<string>();
      const uniqueRows = validRows.filter((row) => {
        if (seen.has(row.email)) return false;
        seen.add(row.email);
        return true;
      });

      let sentCount = 0;
      const errors: string[] = [];
      for (const row of uniqueRows) {
        try {
          await createInvitationApi(orgId, row);
          sentCount += 1;
        } catch (err) {
          errors.push(`${row.email}: ${getApiErrorMessage(err, 'Failed to invite.')}`);
        }
      }

      if (sentCount > 0) {
        await queryClient.invalidateQueries({ queryKey: ['organization', orgId, 'invitations'] });
      }
      if (errors.length > 0) {
        throw new Error(errors.join(' | '));
      }
      return sentCount;
    },
    [queryClient],
  );

  const respondInvitation = useCallback(
    async (invitationId: string, decision: 'accept' | 'decline') => {
      try {
        const updated = await respondInvitationApi(invitationId, decision);
        await Promise.all([
          queryClient.invalidateQueries({ queryKey: ['invitations', 'inbox'] }),
          queryClient.invalidateQueries({ queryKey: ['organizations'] }),
        ]);
        if (decision === 'accept') {
          setActiveOrgId(updated.organization_id);
        }
      } catch (err) {
        throw new Error(getApiErrorMessage(err, `Failed to ${decision} invitation.`));
      }
    },
    [queryClient, setActiveOrgId],
  );

  const revokeInvitation = useCallback(
    async (orgId: string, invitationId: string) => {
      try {
        await revokeInvitationApi(orgId, invitationId);
        await queryClient.invalidateQueries({ queryKey: ['organization', orgId, 'invitations'] });
      } catch (err) {
        throw new Error(getApiErrorMessage(err, 'Failed to revoke invitation.'));
      }
    },
    [queryClient],
  );

  const updateMemberRole = useCallback(
    async (orgId: string, userId: number, role: OrgRole) => {
      try {
        await updateMemberRoleApi(orgId, userId, role);
        await Promise.all([
          queryClient.invalidateQueries({ queryKey: ['organization', orgId, 'members'] }),
          queryClient.invalidateQueries({ queryKey: ['organization', orgId] }),
        ]);
      } catch (err) {
        throw new Error(getApiErrorMessage(err, 'Failed to update member role.'));
      }
    },
    [queryClient],
  );

  const removeMember = useCallback(
    async (orgId: string, userId: number) => {
      try {
        await removeMemberApi(orgId, userId);
        await queryClient.invalidateQueries({ queryKey: ['organization', orgId, 'members'] });
      } catch (err) {
        throw new Error(getApiErrorMessage(err, 'Failed to remove member.'));
      }
    },
    [queryClient],
  );

  const isLoading =
    orgsQuery.isLoading || (resolvedActiveOrgId !== null && detailQuery.isLoading);

  const value = useMemo<OrgContextValue>(
    () => ({
      organizations,
      invitations,
      incomingInvitations,
      activeOrg,
      activeRole,
      isLoading,
      setActiveOrgId,
      createOrganization,
      updateOrganization,
      deleteOrganization,
      inviteMembers,
      respondInvitation,
      revokeInvitation,
      updateMemberRole,
      removeMember,
    }),
    [
      organizations,
      invitations,
      incomingInvitations,
      activeOrg,
      activeRole,
      isLoading,
      setActiveOrgId,
      createOrganization,
      updateOrganization,
      deleteOrganization,
      inviteMembers,
      respondInvitation,
      revokeInvitation,
      updateMemberRole,
      removeMember,
    ],
  );

  return <OrgContext.Provider value={value}>{children}</OrgContext.Provider>;
}

export function useOrg(): OrgContextValue {
  const ctx = useContext(OrgContext);
  if (!ctx) {
    throw new Error('useOrg must be used inside <OrgProvider>');
  }
  return ctx;
}
