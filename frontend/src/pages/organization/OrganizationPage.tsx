import { Pencil, Plus, Trash2, UserPlus, X } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useOrg } from '../../lib/org-context';
import { canManageOrg, type OrgRole } from '../../lib/org-store';
import './Organization.css';

interface InviteDraftRow {
  key: string;
  email: string;
  role: Exclude<OrgRole, 'owner'>;
}

function formatDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  });
}

export function OrganizationPage() {
  const navigate = useNavigate();
  const {
    activeOrg,
    activeRole,
    invitations,
    updateOrganization,
    deleteOrganization,
    inviteMembers,
    revokeInvitation,
    updateMemberRole,
    removeMember,
  } = useOrg();

  const [search, setSearch] = useState('');
  const [roleFilter, setRoleFilter] = useState<'all' | OrgRole>('all');
  const [isEditing, setIsEditing] = useState(false);
  const [editName, setEditName] = useState('');
  const [editDesc, setEditDesc] = useState('');
  const [isInviteOpen, setIsInviteOpen] = useState(false);
  const [inviteRows, setInviteRows] = useState<InviteDraftRow[]>([
    { key: 'row-1', email: '', role: 'worker' },
  ]);
  const [inviteError, setInviteError] = useState<string | null>(null);
  const [isBusy, setIsBusy] = useState(false);
  const [feedback, setFeedback] = useState<{ tone: 'info' | 'error'; text: string } | null>(
    null,
  );

  if (!activeOrg) {
    return (
      <section className="org-container" aria-label="Organization">
        <div className="org-card">
          <p className="org-empty">
            You are currently in <strong>Personal workspace</strong>. Select an organization from
            the user menu or{' '}
            <Link to="/organizations/create">create a new organization</Link>.
          </p>
        </div>
      </section>
    );
  }

  const isOwner = canManageOrg(activeRole);
  const ownerMember = activeOrg.members.find((m) => m.role === 'owner');
  const pendingInvites = invitations.filter(
    (inv) => inv.organizationId === activeOrg.id && inv.status === 'pending',
  );

  const query = search.trim().toLowerCase();
  const filteredMembers = activeOrg.members.filter((m) => {
    if (roleFilter !== 'all' && m.role !== roleFilter) return false;
    if (!query) return true;
    return m.name.toLowerCase().includes(query) || m.email.toLowerCase().includes(query);
  });
  const filteredPending = pendingInvites.filter((inv) => {
    if (roleFilter !== 'all' && inv.role !== roleFilter) return false;
    if (!query) return true;
    return inv.email.toLowerCase().includes(query);
  });

  const openEdit = () => {
    setEditName(activeOrg.name);
    setEditDesc(activeOrg.description);
    setIsEditing(true);
  };

  const handleSaveOrg = async (event: FormEvent) => {
    event.preventDefault();
    setFeedback(null);
    setIsBusy(true);
    try {
      await updateOrganization(activeOrg.id, { name: editName, description: editDesc });
      setIsEditing(false);
      setFeedback({ tone: 'info', text: 'Organization details updated.' });
    } catch (err) {
      setFeedback({
        tone: 'error',
        text: err instanceof Error ? err.message : 'Failed to update organization.',
      });
    } finally {
      setIsBusy(false);
    }
  };

  const handleRemoveOrg = async () => {
    if (!window.confirm(`Remove organization "${activeOrg.name}"? This cannot be undone.`)) {
      return;
    }
    setFeedback(null);
    setIsBusy(true);
    try {
      await deleteOrganization(activeOrg.id);
      navigate('/tasks', { replace: true });
    } catch (err) {
      setFeedback({
        tone: 'error',
        text: err instanceof Error ? err.message : 'Failed to remove organization.',
      });
    } finally {
      setIsBusy(false);
    }
  };

  const handleInviteSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setInviteError(null);
    setIsBusy(true);
    try {
      const count = await inviteMembers(
        activeOrg.id,
        inviteRows.map(({ email, role }) => ({ email, role })),
      );
      setInviteRows([{ key: `row-${Date.now()}`, email: '', role: 'worker' }]);
      setIsInviteOpen(false);
      setFeedback({
        tone: 'info',
        text: `Sent ${count} ${count === 1 ? 'invitation' : 'invitations'}.`,
      });
    } catch (err) {
      setInviteError(err instanceof Error ? err.message : 'Failed to send invitations.');
    } finally {
      setIsBusy(false);
    }
  };

  const handleRoleChange = async (
    userId: number,
    memberEmail: string,
    nextRole: Exclude<OrgRole, 'owner'>,
  ) => {
    setFeedback(null);
    setIsBusy(true);
    try {
      await updateMemberRole(activeOrg.id, userId, nextRole);
      setFeedback({
        tone: 'info',
        text: `Updated ${memberEmail}'s role to ${nextRole}.`,
      });
    } catch (err) {
      setFeedback({
        tone: 'error',
        text: err instanceof Error ? err.message : 'Failed to update member role.',
      });
    } finally {
      setIsBusy(false);
    }
  };

  const handleRemoveMember = async (userId: number, memberEmail: string) => {
    setFeedback(null);
    setIsBusy(true);
    try {
      await removeMember(activeOrg.id, userId);
      setFeedback({
        tone: 'info',
        text: `Removed ${memberEmail} from organization.`,
      });
    } catch (err) {
      setFeedback({
        tone: 'error',
        text: err instanceof Error ? err.message : 'Failed to remove member.',
      });
    } finally {
      setIsBusy(false);
    }
  };

  const handleRevokeInvitation = async (invitationId: string, email: string) => {
    setFeedback(null);
    setIsBusy(true);
    try {
      await revokeInvitation(activeOrg.id, invitationId);
      setFeedback({
        tone: 'info',
        text: `Revoked invitation for ${email}.`,
      });
    } catch (err) {
      setFeedback({
        tone: 'error',
        text: err instanceof Error ? err.message : 'Failed to revoke invitation.',
      });
    } finally {
      setIsBusy(false);
    }
  };

  return (
    <section className="org-container" aria-label={`Organization ${activeOrg.name}`}>
      {feedback ? (
        <p
          className={`org-alert${feedback.tone === 'error' ? ' org-alert--error' : ''}`}
          role={feedback.tone === 'error' ? 'alert' : 'status'}
        >
          {feedback.text}
        </p>
      ) : null}

      {/* Organization Top Bar */}
      <div className="org-card">
        <div className="org-topbar">
          <div className="org-topbar__info">
            <div className="org-title-row">
              <h1 className="org-heading">{activeOrg.name}</h1>
              {activeRole ? (
                <span className={`org-tag org-tag--${activeRole}`}>{activeRole}</span>
              ) : null}
            </div>
            <p className="org-desc">
              {activeOrg.description || 'No description provided.'}
            </p>
            <span className="org-meta">
              Created on {formatDate(activeOrg.createdAt)}
              {ownerMember ? ` · Owner: ${ownerMember.name} (${ownerMember.email})` : ''}
            </span>
          </div>

          <div className="org-topbar__actions">
            {isOwner ? (
              <>
                <button type="button" className="org-btn" disabled={isBusy} onClick={openEdit}>
                  <Pencil size={14} aria-hidden="true" />
                  Edit
                </button>
                <button
                  type="button"
                  className="org-btn org-btn--primary"
                  disabled={isBusy}
                  onClick={() => {
                    setInviteError(null);
                    setIsInviteOpen(true);
                  }}
                >
                  <UserPlus size={15} aria-hidden="true" />
                  Invite members
                </button>
                <button
                  type="button"
                  className="org-btn org-btn--danger"
                  disabled={isBusy}
                  onClick={() => void handleRemoveOrg()}
                >
                  <Trash2 size={14} aria-hidden="true" />
                  Remove organization
                </button>
              </>
            ) : null /* shortcut: BE has no self-leave endpoint for non-owners yet */}
          </div>
        </div>

        {isEditing ? (
          <form
            className="org-form"
            style={{ marginTop: '16px', paddingTop: '16px', borderTop: '1px solid #e5e7eb' }}
            onSubmit={handleSaveOrg}
          >
            <label className="org-field">
              <span className="org-field__label">Organization Name *</span>
              <input
                type="text"
                className="org-input"
                value={editName}
                onChange={(event) => setEditName(event.target.value)}
                required
              />
            </label>
            <label className="org-field">
              <span className="org-field__label">Description</span>
              <textarea
                rows={2}
                className="org-textarea"
                value={editDesc}
                onChange={(event) => setEditDesc(event.target.value)}
              />
            </label>
            <div className="org-form__footer">
              <button type="button" className="org-btn" onClick={() => setIsEditing(false)}>
                Cancel
              </button>
              <button type="submit" className="org-btn org-btn--primary">
                Save
              </button>
            </div>
          </form>
        ) : null}
      </div>

      {/* Members & Pending Invitations List */}
      <div className="org-card">
        <div className="org-members-header">
          <div className="org-members-filters">
            <input
              type="search"
              className="org-input org-members-search"
              placeholder="Search members by name or email..."
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
            <select
              aria-label="Filter members by role"
              className="org-select"
              value={roleFilter}
              onChange={(event) => setRoleFilter(event.target.value as 'all' | OrgRole)}
            >
              <option value="all">All roles</option>
              <option value="owner">Owner</option>
              <option value="supervisor">Supervisor</option>
              <option value="worker">Worker</option>
            </select>
          </div>
          <span className="org-meta">
            {activeOrg.members.length} members
            {pendingInvites.length > 0 ? ` · ${pendingInvites.length} invited` : ''}
          </span>
        </div>

        <div className="org-member-list">
          {filteredMembers.length === 0 && filteredPending.length === 0 ? (
            <p className="org-empty">No matching members found.</p>
          ) : (
            <>
              {filteredMembers.map((member) => (
                <div key={member.id} className="org-member-row">
                  <div className="org-member-row__identity">
                    <span className="org-member-row__name">{member.name}</span>
                    <span className="org-member-row__email">{member.email}</span>
                  </div>

                  <span className="org-member-row__status">
                    Joined {formatDate(member.joinedAt)}
                  </span>

                  <div>
                    {isOwner && member.role !== 'owner' ? (
                      <select
                        aria-label={`Role for ${member.email}`}
                        className="org-select"
                        style={{ width: '100%' }}
                        disabled={isBusy}
                        value={member.role}
                        onChange={(event) => {
                          const nextRole = event.target.value as Exclude<OrgRole, 'owner'>;
                          void handleRoleChange(Number(member.userId), member.email, nextRole);
                        }}
                      >
                        <option value="worker">Worker</option>
                        <option value="supervisor">Supervisor</option>
                      </select>
                    ) : (
                      <span className={`org-tag org-tag--${member.role}`}>{member.role}</span>
                    )}
                  </div>

                  <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                    {isOwner && member.role !== 'owner' ? (
                      <button
                        type="button"
                        className="org-btn org-btn--danger org-btn--icon"
                        aria-label={`Remove ${member.email}`}
                        title="Remove member"
                        disabled={isBusy}
                        onClick={() => void handleRemoveMember(Number(member.userId), member.email)}
                      >
                        <Trash2 size={14} aria-hidden="true" />
                      </button>
                    ) : null}
                  </div>
                </div>
              ))}

              {filteredPending.map((inv) => (
                <div key={inv.id} className="org-member-row">
                  <div className="org-member-row__identity">
                    <span className="org-member-row__name">{inv.email}</span>
                    <span className="org-member-row__email">Invited by {inv.invitedBy}</span>
                  </div>

                  <span className="org-member-row__status">
                    <span className="org-tag org-tag--pending">Invited</span>
                    {formatDate(inv.createdAt)}
                  </span>

                  <div>
                    <span className={`org-tag org-tag--${inv.role}`}>{inv.role}</span>
                  </div>

                  <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                    {isOwner ? (
                      <button
                        type="button"
                        className="org-btn org-btn--danger org-btn--icon"
                        aria-label={`Revoke invitation for ${inv.email}`}
                        title="Revoke invitation"
                        disabled={isBusy}
                        onClick={() => void handleRevokeInvitation(inv.id, inv.email)}
                      >
                        <Trash2 size={14} aria-hidden="true" />
                      </button>
                    ) : null}
                  </div>
                </div>
              ))}
            </>
          )}
        </div>
      </div>

      {/* Invite Members Modal (multi-row email + role) */}
      {isInviteOpen ? (
        <div
          className="org-modal-backdrop"
          onClick={(event) => {
            if (event.target === event.currentTarget) setIsInviteOpen(false);
          }}
        >
          <form
            className="org-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="org-invite-title"
            onSubmit={handleInviteSubmit}
          >
            <h2 id="org-invite-title" className="org-modal__title">
              Invite new users to {activeOrg.name}
            </h2>

            {inviteError ? (
              <p className="org-alert org-alert--error" role="alert">
                {inviteError}
              </p>
            ) : null}

            <div className="org-invite-rows">
              {inviteRows.map((row, idx) => (
                <div key={row.key} className="org-invite-row">
                  <input
                    type="email"
                    className="org-input"
                    placeholder="Enter an email address"
                    aria-label={`Invitee email ${idx + 1}`}
                    value={row.email}
                    required={idx === 0}
                    onChange={(event) =>
                      setInviteRows((prev) =>
                        prev.map((item) =>
                          item.key === row.key ? { ...item, email: event.target.value } : item,
                        ),
                      )
                    }
                  />
                  <select
                    className="org-select"
                    aria-label={`Invitee role ${idx + 1}`}
                    value={row.role}
                    onChange={(event) =>
                      setInviteRows((prev) =>
                        prev.map((item) =>
                          item.key === row.key
                            ? { ...item, role: event.target.value as Exclude<OrgRole, 'owner'> }
                            : item,
                        ),
                      )
                    }
                  >
                    <option value="worker">Worker</option>
                    <option value="supervisor">Supervisor</option>
                  </select>
                  {inviteRows.length > 1 ? (
                    <button
                      type="button"
                      className="org-btn org-btn--icon"
                      aria-label="Remove row"
                      onClick={() =>
                        setInviteRows((prev) => prev.filter((item) => item.key !== row.key))
                      }
                    >
                      <X size={14} aria-hidden="true" />
                    </button>
                  ) : (
                    <span />
                  )}
                </div>
              ))}
            </div>

            <div>
              <button
                type="button"
                className="org-btn"
                onClick={() =>
                  setInviteRows((prev) => [
                    ...prev,
                    { key: `row-${Date.now()}-${prev.length}`, email: '', role: 'worker' },
                  ])
                }
              >
                <Plus size={14} aria-hidden="true" />
                Invite more
              </button>
            </div>

            <div className="org-form__footer">
              <button type="button" className="org-btn" onClick={() => setIsInviteOpen(false)}>
                Cancel
              </button>
              <button type="submit" className="org-btn org-btn--primary">
                OK
              </button>
            </div>
          </form>
        </div>
      ) : null}
    </section>
  );
}
