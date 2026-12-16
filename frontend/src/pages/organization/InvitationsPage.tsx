import { Check, X } from 'lucide-react';
import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useOrg } from '../../lib/org-context';
import './Organization.css';

export function InvitationsPage() {
  const navigate = useNavigate();
  const { incomingInvitations, respondInvitation } = useOrg();
  const [feedback, setFeedback] = useState<string | null>(null);

  return (
    <section
      className="org-container org-container--narrow"
      aria-label="Organization Invitations"
    >
      <h1 className="org-heading">Invitations</h1>

      {feedback ? (
        <p className="org-alert" role="status">
          {feedback}
        </p>
      ) : null}

      <div className="org-member-list">
        {incomingInvitations.length === 0 ? (
          <p className="org-empty">You have no pending organization invitations.</p>
        ) : (
          incomingInvitations.map((inv) => (
            <div key={inv.id} className="org-invitation-card">
              <div className="org-member-row__identity">
                <span className="org-member-row__name">
                  {inv.organizationName}{' '}
                  <span className={`org-tag org-tag--${inv.role}`} style={{ marginLeft: '6px' }}>
                    {inv.role}
                  </span>
                </span>
                <span className="org-member-row__email">Invited by {inv.invitedBy}</span>
              </div>

              <div className="org-topbar__actions">
                <button
                  type="button"
                  className="org-btn org-btn--primary"
                  onClick={() => {
                    respondInvitation(inv.id, 'accepted');
                    navigate('/organization');
                  }}
                >
                  <Check size={14} aria-hidden="true" />
                  Accept
                </button>
                <button
                  type="button"
                  className="org-btn"
                  onClick={() => {
                    respondInvitation(inv.id, 'declined');
                    setFeedback(`Declined invitation to "${inv.organizationName}".`);
                  }}
                >
                  <X size={14} aria-hidden="true" />
                  Decline
                </button>
              </div>
            </div>
          ))
        )}
      </div>
    </section>
  );
}
