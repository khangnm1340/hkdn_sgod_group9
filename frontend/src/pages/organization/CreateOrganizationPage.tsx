import { useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useOrg } from '../../lib/org-context';
import { toOrgSlug } from '../../lib/org-store';
import './Organization.css';

export function CreateOrganizationPage() {
  const navigate = useNavigate();
  const { createOrganization } = useOrg();

  const [shortName, setShortName] = useState('');
  const [fullName, setFullName] = useState('');
  const [description, setDescription] = useState('');
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    const resolvedName = fullName.trim() || shortName.trim();
    if (!shortName.trim() && !fullName.trim()) {
      setError('Short name is required.');
      return;
    }
    try {
      createOrganization({
        name: resolvedName,
        slug: shortName.trim() || toOrgSlug(resolvedName),
        description,
      });
      navigate('/organization', { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create organization.');
    }
  };

  return (
    <section
      className="org-container org-container--narrow"
      aria-label="Create a new organization"
    >
      <h1 className="org-heading">Create a new organization</h1>

      <div className="org-card">
        <form className="org-form" onSubmit={handleSubmit}>
          {error ? (
            <p className="org-alert org-alert--error" role="alert">
              {error}
            </p>
          ) : null}

          <label className="org-field">
            <span className="org-field__label">Short name *</span>
            <input
              type="text"
              className="org-input"
              placeholder="e.g. vision-team"
              value={shortName}
              onChange={(event) => setShortName(event.target.value)}
              required
              autoFocus
            />
            <span className="org-field__hint">
              Unique short identifier shown in the top menu (slug).
            </span>
          </label>

          <label className="org-field">
            <span className="org-field__label">Full name</span>
            <input
              type="text"
              className="org-input"
              placeholder="e.g. Vision Labeling Team"
              value={fullName}
              onChange={(event) => setFullName(event.target.value)}
            />
          </label>

          <label className="org-field">
            <span className="org-field__label">Description</span>
            <textarea
              rows={3}
              className="org-textarea"
              placeholder="Optional description of this organization..."
              value={description}
              onChange={(event) => setDescription(event.target.value)}
            />
          </label>

          <div className="org-form__footer">
            <Link to="/tasks" className="org-btn">
              Cancel
            </Link>
            <button type="submit" className="org-btn org-btn--primary">
              Submit
            </button>
          </div>
        </form>
      </div>
    </section>
  );
}
