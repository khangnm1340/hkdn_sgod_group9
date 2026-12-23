import { Check, X } from 'lucide-react';
import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useOrg } from '../../lib/org-context';
import './Organization.css';

function formatDate(iso?: string): string {
  if (!iso) return '';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  });
}

export function InvitationsPage() {
  const navigate = useNavigate();
  const { incomingInvitations, respondInvitation } = useOrg();
  const [busyId, setBusyId] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ tone: 'info' | 'error'; text: string } | null>(null);

  const handleDecision = async (
    invitationId: string,
    orgName: string,
    decision: 'accept' | 'decline',
  ) => {
    setFeedback(null);
    setBusyId(invitationId);
    try {
      await respondInvitation(invitationId, decision);
      if (decision === 'accept') {
        navigate('/organization');
      } else {
        setFeedback({ tone: 'info', text: `Declined invitation to "${orgName}".` });
      }
    } catch (err) {
      setFeedback({
        tone: 'error',
        text: err instanceof Error ? err.message : `Failed to ${decision} invitation.`,
      });
    } finally {
      setBusyId(null);
    }
  };

  return (
    <section
      className="org-container org-container--narrow"
      aria-label="Organization Invitations"
    >
      <h1 className="org-heading">Invitations</h1>

      {feedback ? (
        <p
          className={`org-alert${feedback.tone === 'error' ? ' org-alert--error' : ''}`}
          role={feedback.tone === 'error' ? 'alert' : 'status'}
        >
          {feedback.text}
        </p>
      ) : null}

      <div className="org-member-list">
        {incomingInvitations.length === 0 ? (
          <p className="org-empty">You have no pending organization invitations.</p>
        ) : (
          incomingInvitations.map((inv) => {
            const isBusy = busyId === inv.id;
            return (
              <div key={inv.id} className="org-invitation-card">
                <div className="org-member-row__identity">
                  <span className="org-member-row__name">
                    {inv.organizationName}{' '}
                    <span className={`org-tag org-tag--${inv.role}`} style={{ marginLeft: '6px' }}>
                      {inv.role}
                    </span>
                  </span>
                  <span className="org-member-row__email">
                    Invited by {inv.invitedBy}
                    {inv.expiresAt ? ` · Expires ${formatDate(inv.expiresAt)}` : ''}
                  </span>
                </div>

                <div className="org-topbar__actions">
                  <button
                    type="button"
                    className="org-btn org-btn--primary"
                    disabled={isBusy}
                    onClick={() => void handleDecision(inv.id, inv.organizationName, 'accept')}
                  >
                    <Check size={14} aria-hidden="true" />
                    Accept
                  </button>
                  <button
                    type="button"
                    className="org-btn"
                    disabled={isBusy}
                    onClick={() => void handleDecision(inv.id, inv.organizationName, 'decline')}
                  >
                    <X size={14} aria-hidden="true" />
                    Decline
                  </button>
                </div>
              </div>
            );
          })
        )}
      </div>
    </section>
  );
}
