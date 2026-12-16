import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import { useAuth } from './auth-context';
import {
  createInvitationsBatch,
  createOrganizationRecord,
  deleteOrganizationRecord,
  getMemberRoleForUser,
  leaveOrganizationRecord,
  loadOrgStore,
  removeMemberRecord,
  respondToInvitationRecord,
  revokeInvitationRecord,
  saveOrgStore,
  updateMemberRoleRecord,
  updateOrganizationRecord,
  type Organization,
  type OrgInvitation,
  type OrgRole,
  type OrgStoreState,
} from './org-store';

interface OrgContextValue {
  organizations: Organization[];
  invitations: OrgInvitation[];
  incomingInvitations: OrgInvitation[];
  /** null means Personal workspace */
  activeOrg: Organization | null;
  activeRole: OrgRole | null;
  setActiveOrgId: (orgId: string | null) => void;
  createOrganization: (input: {
    name: string;
    slug?: string;
    description: string;
  }) => Organization;
  updateOrganization: (orgId: string, input: { name: string; description: string }) => void;
  deleteOrganization: (orgId: string) => void;
  leaveOrganization: (orgId: string) => void;
  inviteMembers: (
    orgId: string,
    rows: Array<{ email: string; role: Exclude<OrgRole, 'owner'> }>,
  ) => void;
  respondInvitation: (invitationId: string, decision: 'accepted' | 'declined') => void;
  revokeInvitation: (invitationId: string) => void;
  updateMemberRole: (
    orgId: string,
    memberId: string,
    role: Exclude<OrgRole, 'owner'>,
  ) => void;
  removeMember: (orgId: string, memberId: string) => void;
}

const OrgContext = createContext<OrgContextValue | null>(null);

export function OrgProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const currentUserInfo = useMemo(() => {
    const fullName = user
      ? [user.first_name, user.last_name].filter(Boolean).join(' ') || user.email
      : 'You';
    return {
      id: String(user?.id ?? 'me'),
      name: fullName,
      email: (user?.email ?? 'owner@labelspace.local').toLowerCase(),
    };
  }, [user]);

  const [store, setStore] = useState<OrgStoreState>(() => loadOrgStore(currentUserInfo));
  const storeRef = useRef(store);

  useEffect(() => {
    storeRef.current = store;
    saveOrgStore(store);
  }, [store]);

  const activeOrg = useMemo(() => {
    if (!store.activeOrgId) return null;
    return store.organizations.find((o) => o.id === store.activeOrgId) ?? null;
  }, [store.organizations, store.activeOrgId]);

  const activeRole = useMemo(
    () => getMemberRoleForUser(activeOrg, currentUserInfo.email),
    [activeOrg, currentUserInfo.email],
  );

  const incomingInvitations = useMemo(
    () =>
      store.invitations.filter(
        (inv) =>
          inv.status === 'pending' &&
          (inv.email.toLowerCase() === currentUserInfo.email ||
            inv.id === 'inv-incoming-1'),
      ),
    [store.invitations, currentUserInfo.email],
  );

  const setActiveOrgId = useCallback((orgId: string | null) => {
    setStore((prev) => ({ ...prev, activeOrgId: orgId }));
  }, []);

  const createOrganization = useCallback(
    (input: { name: string; slug?: string; description: string }) => {
      const { nextState, created } = createOrganizationRecord(
        storeRef.current,
        input,
        currentUserInfo,
      );
      storeRef.current = nextState;
      setStore(nextState);
      return created;
    },
    [currentUserInfo],
  );

  const updateOrganization = useCallback(
    (orgId: string, input: { name: string; description: string }) => {
      const nextState = updateOrganizationRecord(storeRef.current, orgId, input);
      storeRef.current = nextState;
      setStore(nextState);
    },
    [],
  );

  const deleteOrganization = useCallback((orgId: string) => {
    setStore((prev) => deleteOrganizationRecord(prev, orgId));
  }, []);

  const leaveOrganization = useCallback(
    (orgId: string) => {
      const nextState = leaveOrganizationRecord(
        storeRef.current,
        orgId,
        currentUserInfo.email,
      );
      storeRef.current = nextState;
      setStore(nextState);
    },
    [currentUserInfo.email],
  );

  const inviteMembers = useCallback(
    (orgId: string, rows: Array<{ email: string; role: Exclude<OrgRole, 'owner'> }>) => {
      const nextState = createInvitationsBatch(
        storeRef.current,
        orgId,
        rows,
        currentUserInfo.email,
      );
      storeRef.current = nextState;
      setStore(nextState);
    },
    [currentUserInfo.email],
  );

  const respondInvitation = useCallback(
    (invitationId: string, decision: 'accepted' | 'declined') => {
      setStore((prev) =>
        respondToInvitationRecord(prev, invitationId, decision, currentUserInfo),
      );
    },
    [currentUserInfo],
  );

  const revokeInvitation = useCallback((invitationId: string) => {
    setStore((prev) => revokeInvitationRecord(prev, invitationId));
  }, []);

  const updateMemberRole = useCallback(
    (orgId: string, memberId: string, role: Exclude<OrgRole, 'owner'>) => {
      setStore((prev) => updateMemberRoleRecord(prev, orgId, memberId, role));
    },
    [],
  );

  const removeMember = useCallback((orgId: string, memberId: string) => {
    setStore((prev) => removeMemberRecord(prev, orgId, memberId));
  }, []);

  const value = useMemo<OrgContextValue>(
    () => ({
      organizations: store.organizations,
      invitations: store.invitations,
      incomingInvitations,
      activeOrg,
      activeRole,
      setActiveOrgId,
      createOrganization,
      updateOrganization,
      deleteOrganization,
      leaveOrganization,
      inviteMembers,
      respondInvitation,
      revokeInvitation,
      updateMemberRole,
      removeMember,
    }),
    [
      store.organizations,
      store.invitations,
      incomingInvitations,
      activeOrg,
      activeRole,
      setActiveOrgId,
      createOrganization,
      updateOrganization,
      deleteOrganization,
      leaveOrganization,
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
