import { useState } from 'react';
import { Link } from 'react-router-dom';
import { CreateProjectModal } from './CreateProjectModal';

export function ProjectsPage() {
  const [isCreateOpen, setIsCreateOpen] = useState(false);

  return (
    <div>
      <div>ProjectsPage</div>
      <button type="button" onClick={() => setIsCreateOpen(true)}>
        + Create Project
      </button>{' '}
      | <Link to="/projects/1/jobs">Open Jobs</Link>
      <CreateProjectModal open={isCreateOpen} onClose={() => setIsCreateOpen(false)} />
    </div>
  );
}
