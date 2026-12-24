export type OrgRole = 'owner' | 'supervisor' | 'worker';
export type InvitationStatus = 'pending' | 'accepted' | 'declined' | 'revoked' | 'expired';
export type ImageQcStatus = 'pending' | 'accepted' | 'rejected';

export interface OrgMember {
  id: string;
  userId: string;
  name: string;
  email: string;
  role: OrgRole;
  joinedAt: string;
}

export interface OrgInvitation {
  id: string;
  organizationId: string;
  organizationName: string;
  email: string;
  role: OrgRole;
  invitedBy: string;
  status: InvitationStatus;
  createdAt: string;
  expiresAt?: string;
}

export interface Organization {
  id: string;
  slug: string;
  name: string;
  description: string;
  createdAt: string;
  members: OrgMember[];
}

export interface ImageQcDecision {
  imageId: string;
  ordinal: number;
  status: ImageQcStatus;
  comment: string;
  updatedBy: string;
  updatedAt: string;
}

export interface JobOrgMeta {
  annotatorEmail: string;
  validatorEmail: string;
  qcByImage: Record<string, ImageQcDecision>;
}

export interface OrgStoreState {
  organizations: Organization[];
  invitations: OrgInvitation[];
  /** null = Personal workspace (default) */
  activeOrgId: string | null;
}

const ORG_STORE_KEY = 'label_space_orgs_v1';
const JOB_ORG_META_KEY = 'label_space_job_org_meta_v1';

export interface BackendOrganizationPayload {
  id: string;
  name: string;
  description: string;
  created_at: string;
}

export interface BackendMemberPayload {
  user_id: number;
  email: string;
  role: OrgRole;
  created_at: string;
}

export interface BackendInvitationPayload {
  id: string;
  organization_id: string;
  organization_name: string;
  email: string;
  role: OrgRole;
  status: InvitationStatus;
  invited_by_id: number | null;
  created_at: string;
  expires_at: string;
  responded_at: string | null;
}

export function mapBackendMember(member: BackendMemberPayload): OrgMember {
  return {
    id: String(member.user_id),
    userId: String(member.user_id),
    // shortcut: BE MembershipSerializer returns email only (no user name field)
    name: member.email.split('@')[0] || member.email,
    email: member.email,
    role: member.role,
    joinedAt: member.created_at,
  };
}

export function mapBackendInvitation(inv: BackendInvitationPayload): OrgInvitation {
  return {
    id: inv.id,
    organizationId: inv.organization_id,
    organizationName: inv.organization_name,
    email: inv.email,
    role: inv.role,
    // shortcut: BE InvitationSerializer returns invited_by_id only (no inviter email/name)
    invitedBy: inv.invited_by_id ? `User #${inv.invited_by_id}` : 'Organization owner',
    status: inv.status,
    createdAt: inv.created_at,
    expiresAt: inv.expires_at,
  };
}

export function mapBackendOrganization(
  org: BackendOrganizationPayload,
  members: OrgMember[] = [],
): Organization {
  return {
    id: org.id,
    // shortcut: BE Organization has no slug field; mirror name for compatibility
    slug: org.name,
    name: org.name,
    description: org.description,
    createdAt: org.created_at,
    members,
  };
}

export function toOrgSlug(name: string): string {
  const cleaned = name
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '');
  return cleaned || 'org';
}

// shortcut: frontend-only mock store until backend/organizations API is connected
export function createSeedOrgState(currentUser?: {
  id?: number | string;
  email?: string;
  name?: string;
}): OrgStoreState {
  const userId = String(currentUser?.id ?? 'me');
  const userEmail = (currentUser?.email ?? 'owner@labelspace.local').toLowerCase();
  const userName = currentUser?.name?.trim() || userEmail.split('@')[0] || 'You';
  const now = new Date().toISOString();

  return {
    activeOrgId: null,
    organizations: [
      {
        id: 'org-vision-team',
        slug: 'vision-team',
        name: 'Vision Labeling Team',
        description: 'OCR & Face annotation workspace.',
        createdAt: now,
        members: [
          {
            id: 'mem-1',
            userId,
            name: userName,
            email: userEmail,
            role: 'owner',
            joinedAt: now,
          },
          {
            id: 'mem-2',
            userId: 'u-sup-1',
            name: 'Linh Nguyen',
            email: 'linh.supervisor@labelspace.local',
            role: 'supervisor',
            joinedAt: now,
          },
          {
            id: 'mem-3',
            userId: 'u-worker-a',
            name: 'An Tran',
            email: 'an.worker@labelspace.local',
            role: 'worker',
            joinedAt: now,
          },
          {
            id: 'mem-4',
            userId: 'u-worker-b',
            name: 'Binh Le',
            email: 'binh.worker@labelspace.local',
            role: 'worker',
            joinedAt: now,
          },
        ],
      },
    ],
    invitations: [
      {
        id: 'inv-incoming-1',
        organizationId: 'org-street-ocr',
        organizationName: 'Street Sign OCR',
        email: userEmail,
        role: 'supervisor',
        invitedBy: 'huy.owner@labelspace.local',
        status: 'pending',
        createdAt: now,
      },
    ],
  };
}

export function loadOrgStore(currentUser?: {
  id?: number | string;
  email?: string;
  name?: string;
}): OrgStoreState {
  try {
    const raw = globalThis.localStorage?.getItem(ORG_STORE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as OrgStoreState;
      if (Array.isArray(parsed.organizations) && Array.isArray(parsed.invitations)) {
        return parsed;
      }
    }
  } catch {
    // ignore storage errors
  }
  return createSeedOrgState(currentUser);
}

export function saveOrgStore(state: OrgStoreState): void {
  try {
    globalThis.localStorage?.setItem(ORG_STORE_KEY, JSON.stringify(state));
  } catch {
    // ignore storage errors
  }
}

export function getMemberRoleForUser(
  org: Organization | null | undefined,
  userEmail?: string | null,
): OrgRole | null {
  if (!org) return null;
  if (userEmail) {
    const normalized = userEmail.trim().toLowerCase();
    const matched = org.members.find((m) => m.email.toLowerCase() === normalized);
    if (matched) return matched.role;
  }
  const seeded = org.members.find((m) => m.userId === 'me');
  return seeded?.role ?? org.members[0]?.role ?? null;
}

export function canManageOrg(role: OrgRole | null): boolean {
  return role === 'owner';
}

export function canManageTasksAndJobs(role: OrgRole | null): boolean {
  return role === null || role === 'owner' || role === 'supervisor';
}

export function createOrganizationRecord(
  state: OrgStoreState,
  input: { name: string; slug?: string; description: string },
  creator: { id: string; name: string; email: string },
): { nextState: OrgStoreState; created: Organization } {
  const trimmedName = input.name.trim();
  if (!trimmedName) {
    throw new Error('Organization name is required.');
  }
  const slug = toOrgSlug(input.slug?.trim() || trimmedName);
  if (state.organizations.some((org) => org.slug === slug)) {
    throw new Error(`Short name "${slug}" already exists.`);
  }
  const now = new Date().toISOString();
  const created: Organization = {
    id: `org-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
    slug,
    name: trimmedName,
    description: input.description.trim(),
    createdAt: now,
    members: [
      {
        id: `mem-${Date.now()}`,
        userId: creator.id,
        name: creator.name,
        email: creator.email.toLowerCase(),
        role: 'owner',
        joinedAt: now,
      },
    ],
  };

  return {
    created,
    nextState: {
      ...state,
      organizations: [created, ...state.organizations],
      activeOrgId: created.id,
    },
  };
}

export function updateOrganizationRecord(
  state: OrgStoreState,
  orgId: string,
  input: { name: string; description: string },
): OrgStoreState {
  const trimmedName = input.name.trim();
  if (!trimmedName) {
    throw new Error('Organization name is required.');
  }
  return {
    ...state,
    organizations: state.organizations.map((org) =>
      org.id === orgId
        ? { ...org, name: trimmedName, description: input.description.trim() }
        : org,
    ),
  };
}

export function deleteOrganizationRecord(state: OrgStoreState, orgId: string): OrgStoreState {
  const remaining = state.organizations.filter((org) => org.id !== orgId);
  return {
    ...state,
    organizations: remaining,
    invitations: state.invitations.filter((inv) => inv.organizationId !== orgId),
    activeOrgId: state.activeOrgId === orgId ? null : state.activeOrgId,
  };
}

export function leaveOrganizationRecord(
  state: OrgStoreState,
  orgId: string,
  userEmail: string,
): OrgStoreState {
  const normalized = userEmail.trim().toLowerCase();
  const remaining = state.organizations.filter((org) => org.id !== orgId);
  const target = state.organizations.find((org) => org.id === orgId);
  if (!target) return state;
  const self = target.members.find((m) => m.email.toLowerCase() === normalized);
  if (self?.role === 'owner') {
    throw new Error('Owner cannot leave the organization. Remove it instead.');
  }
  return {
    ...state,
    organizations: remaining,
    activeOrgId: state.activeOrgId === orgId ? null : state.activeOrgId,
  };
}

export function createInvitationsBatch(
  state: OrgStoreState,
  organizationId: string,
  rows: Array<{ email: string; role: Exclude<OrgRole, 'owner'> }>,
  invitedBy: string,
): OrgStoreState {
  const org = state.organizations.find((o) => o.id === organizationId);
  if (!org) throw new Error('Organization not found.');

  const validRows = rows
    .map((r) => ({ email: r.email.trim().toLowerCase(), role: r.role }))
    .filter((r) => r.email.length > 0);
  if (validRows.length === 0) {
    throw new Error('Enter at least one email address.');
  }

  const seen = new Set<string>();
  const newInvites: OrgInvitation[] = [];
  const now = new Date().toISOString();

  for (const row of validRows) {
    if (!row.email.includes('@')) {
      throw new Error(`Invalid email address: "${row.email}".`);
    }
    if (seen.has(row.email)) continue;
    seen.add(row.email);

    if (org.members.some((m) => m.email.toLowerCase() === row.email)) {
      throw new Error(`"${row.email}" is already a member.`);
    }
    if (
      state.invitations.some(
        (inv) =>
          inv.organizationId === org.id &&
          inv.email.toLowerCase() === row.email &&
          inv.status === 'pending',
      )
    ) {
      throw new Error(`Pending invitation already exists for "${row.email}".`);
    }

    newInvites.push({
      id: `inv-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      organizationId: org.id,
      organizationName: org.name,
      email: row.email,
      role: row.role,
      invitedBy,
      status: 'pending',
      createdAt: now,
    });
  }

  return {
    ...state,
    invitations: [...newInvites, ...state.invitations],
  };
}

export function respondToInvitationRecord(
  state: OrgStoreState,
  invitationId: string,
  decision: 'accepted' | 'declined',
  responder: { id: string; name: string; email: string },
): OrgStoreState {
  const target = state.invitations.find((inv) => inv.id === invitationId);
  if (!target || target.status !== 'pending') return state;

  const updatedInvitations = state.invitations.map((inv) =>
    inv.id === invitationId ? { ...inv, status: decision } : inv,
  );
  if (decision === 'declined') {
    return { ...state, invitations: updatedInvitations };
  }

  const now = new Date().toISOString();
  const newMember: OrgMember = {
    id: `mem-${Date.now()}-${Math.random().toString(36).slice(2, 5)}`,
    userId: responder.id,
    name: responder.name,
    email: responder.email.toLowerCase(),
    role: target.role,
    joinedAt: now,
  };

  const existingOrg = state.organizations.find((o) => o.id === target.organizationId);
  let nextOrgs: Organization[];
  if (existingOrg) {
    const already = existingOrg.members.some(
      (m) => m.email.toLowerCase() === newMember.email,
    );
    nextOrgs = state.organizations.map((org) =>
      org.id === existingOrg.id && !already
        ? { ...org, members: [...org.members, newMember] }
        : org,
    );
  } else {
    const joinedOrg: Organization = {
      id: target.organizationId,
      slug: toOrgSlug(target.organizationName),
      name: target.organizationName,
      description: 'Joined via invitation.',
      createdAt: target.createdAt,
      members: [
        {
          id: `mem-owner-${target.organizationId}`,
          userId: `owner-${target.organizationId}`,
          name: target.invitedBy.split('@')[0] || 'Owner',
          email: target.invitedBy,
          role: 'owner',
          joinedAt: target.createdAt,
        },
        newMember,
        {
          id: `mem-w1-${target.organizationId}`,
          userId: `w1-${target.organizationId}`,
          name: 'Nam Vu',
          email: 'nam.worker@labelspace.local',
          role: 'worker',
          joinedAt: target.createdAt,
        },
        {
          id: `mem-w2-${target.organizationId}`,
          userId: `w2-${target.organizationId}`,
          name: 'Trang Ho',
          email: 'trang.worker@labelspace.local',
          role: 'worker',
          joinedAt: target.createdAt,
        },
      ],
    };
    nextOrgs = [joinedOrg, ...state.organizations];
  }

  return {
    ...state,
    organizations: nextOrgs,
    invitations: updatedInvitations,
    activeOrgId: target.organizationId,
  };
}

export function revokeInvitationRecord(state: OrgStoreState, invitationId: string): OrgStoreState {
  return {
    ...state,
    invitations: state.invitations.filter((inv) => inv.id !== invitationId),
  };
}

export function updateMemberRoleRecord(
  state: OrgStoreState,
  orgId: string,
  memberId: string,
  role: Exclude<OrgRole, 'owner'>,
): OrgStoreState {
  return {
    ...state,
    organizations: state.organizations.map((org) =>
      org.id === orgId
        ? {
            ...org,
            members: org.members.map((m) =>
              m.id === memberId && m.role !== 'owner' ? { ...m, role } : m,
            ),
          }
        : org,
    ),
  };
}

export function removeMemberRecord(
  state: OrgStoreState,
  orgId: string,
  memberId: string,
): OrgStoreState {
  return {
    ...state,
    organizations: state.organizations.map((org) =>
      org.id === orgId
        ? {
            ...org,
            members: org.members.filter((m) => !(m.id === memberId && m.role !== 'owner')),
          }
        : org,
    ),
  };
}

// --- Per-Job Assignment & Image QC metadata ---

function readJobMetaMap(): Record<string, JobOrgMeta> {
  try {
    const raw = globalThis.localStorage?.getItem(JOB_ORG_META_KEY);
    if (raw) return JSON.parse(raw) as Record<string, JobOrgMeta>;
  } catch {
    // ignore storage errors
  }
  return {};
}

function writeJobMetaMap(map: Record<string, JobOrgMeta>): void {
  try {
    globalThis.localStorage?.setItem(JOB_ORG_META_KEY, JSON.stringify(map));
  } catch {
    // ignore storage errors
  }
}

export function getJobOrgMeta(jobId: string): JobOrgMeta {
  return (
    readJobMetaMap()[jobId] ?? {
      annotatorEmail: '',
      validatorEmail: '',
      qcByImage: {},
    }
  );
}

export function saveJobOrgMeta(jobId: string, meta: JobOrgMeta): void {
  const map = readJobMetaMap();
  map[jobId] = meta;
  writeJobMetaMap(map);
}

export function checkValidatorDistinct(
  annotatorEmail: string,
  validatorEmail: string,
): string | null {
  const a = annotatorEmail.trim().toLowerCase();
  const v = validatorEmail.trim().toLowerCase();
  if (a && v && a === v) {
    return 'Validation assignee must be a different worker from the Annotation assignee.';
  }
  return null;
}

export function recordImageQc(
  meta: JobOrgMeta,
  input: {
    imageId: string;
    ordinal: number;
    status: Exclude<ImageQcStatus, 'pending'>;
    comment?: string;
    reviewer: string;
  },
): JobOrgMeta {
  const comment = (input.comment ?? '').trim();
  if (input.status === 'rejected' && !comment) {
    throw new Error('QC comment is required when rejecting an image.');
  }
  return {
    ...meta,
    qcByImage: {
      ...meta.qcByImage,
      [input.imageId]: {
        imageId: input.imageId,
        ordinal: input.ordinal,
        status: input.status,
        comment: input.status === 'rejected' ? comment : '',
        updatedBy: input.reviewer,
        updatedAt: new Date().toISOString(),
      },
    },
  };
}
