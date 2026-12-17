import assert from 'node:assert/strict';
import test from 'node:test';
import {
  canManageOrg,
  canManageTasksAndJobs,
  checkValidatorDistinct,
  createInvitationsBatch,
  createOrganizationRecord,
  createSeedOrgState,
  mapBackendInvitation,
  mapBackendMember,
  mapBackendOrganization,
  recordImageQc,
  respondToInvitationRecord,
  type JobOrgMeta,
} from '../src/lib/org-store.ts';

test('org store defaults to Personal workspace and creates org with owner role & slug', () => {
  const initial = createSeedOrgState({ id: 'u1', name: 'Chinh', email: 'chinh@example.com' });
  assert.equal(initial.activeOrgId, null);
  assert.equal(canManageTasksAndJobs(null), true);

  const { nextState, created } = createOrganizationRecord(
    initial,
    { name: 'Acme Vision', slug: 'acme-vision', description: 'Team workspace' },
    { id: 'u1', name: 'Chinh', email: 'chinh@example.com' },
  );

  assert.equal(created.slug, 'acme-vision');
  assert.equal(created.members[0].role, 'owner');
  assert.equal(nextState.activeOrgId, created.id);
  assert.equal(canManageOrg('owner'), true);
  assert.equal(canManageTasksAndJobs('worker'), false);
});

test('batch invitations create pending invites and acceptance creates membership', () => {
  const initial = createSeedOrgState({ id: 'u1', name: 'Owner', email: 'owner@example.com' });
  const orgId = initial.organizations[0].id;

  const invited = createInvitationsBatch(
    initial,
    orgId,
    [
      { email: 'w1@example.com', role: 'worker' },
      { email: 's1@example.com', role: 'supervisor' },
    ],
    'owner@example.com',
  );
  const w1Invite = invited.invitations.find((inv) => inv.email === 'w1@example.com');
  assert.ok(w1Invite);

  const accepted = respondToInvitationRecord(invited, w1Invite.id, 'accepted', {
    id: 'u-w1',
    name: 'Worker One',
    email: 'w1@example.com',
  });
  const org = accepted.organizations.find((o) => o.id === orgId);
  assert.ok(org?.members.some((m) => m.email === 'w1@example.com' && m.role === 'worker'));
});

test('validator assignment rejects duplicate worker and image QC requires comment on reject', () => {
  assert.ok(checkValidatorDistinct('a@test.com', 'A@test.com'));
  assert.equal(checkValidatorDistinct('a@test.com', 'b@test.com'), null);

  const meta: JobOrgMeta = {
    annotatorEmail: 'a@test.com',
    validatorEmail: 'b@test.com',
    qcByImage: {},
  };
  assert.throws(
    () =>
      recordImageQc(meta, {
        imageId: 'img-1',
        ordinal: 0,
        status: 'rejected',
        comment: '   ',
        reviewer: 'b@test.com',
      }),
    /comment is required/i,
  );

  const rejected = recordImageQc(meta, {
    imageId: 'img-1',
    ordinal: 0,
    status: 'rejected',
    comment: 'Missing OCR text',
    reviewer: 'b@test.com',
  });
  assert.equal(rejected.qcByImage['img-1'].comment, 'Missing OCR text');
});

test('organization API mappers adapt backend payloads to FE models', () => {
  const member = mapBackendMember({
    user_id: 7,
    email: 'worker@example.com',
    role: 'worker',
    created_at: '2026-01-01T00:00:00Z',
  });
  assert.equal(member.id, '7');
  assert.equal(member.userId, '7');
  assert.equal(member.name, 'worker');

  const inv = mapBackendInvitation({
    id: 'inv-1',
    organization_id: 'org-1',
    organization_name: 'Team A',
    email: 'worker@example.com',
    role: 'supervisor',
    status: 'pending',
    invited_by_id: 2,
    created_at: '2026-01-01T00:00:00Z',
    expires_at: '2026-01-08T00:00:00Z',
    responded_at: null,
  });
  assert.equal(inv.organizationId, 'org-1');
  assert.equal(inv.invitedBy, 'User #2');
  assert.equal(inv.expiresAt, '2026-01-08T00:00:00Z');

  const org = mapBackendOrganization(
    { id: 'org-1', name: 'Team A', description: 'Desc', created_at: '2026-01-01T00:00:00Z' },
    [member],
  );
  assert.equal(org.slug, 'Team A');
  assert.equal(org.members.length, 1);
});
