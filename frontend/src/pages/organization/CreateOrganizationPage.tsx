import { useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useOrg } from '../../lib/org-context';
import './Organization.css';

export function CreateOrganizationPage() {
  const navigate = useNavigate();
  const { createOrganization } = useOrg();

  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    if (!name.trim()) {
      setError('Organization name is required.');
      return;
    }
    setIsSubmitting(true);
    try {
      await createOrganization({ name, description });
      navigate('/organization', { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create organization.');
    } finally {
      setIsSubmitting(false);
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
            <span className="org-field__label">Organization name *</span>
            <input
              type="text"
              className="org-input"
              placeholder="e.g. Vision Labeling Team"
              value={name}
              onChange={(event) => setName(event.target.value)}
              required
              autoFocus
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
            <button
              type="submit"
              className="org-btn org-btn--primary"
              disabled={isSubmitting}
            >
              {isSubmitting ? 'Creating...' : 'Submit'}
            </button>
          </div>
        </form>
      </div>
    </section>
  );
}
