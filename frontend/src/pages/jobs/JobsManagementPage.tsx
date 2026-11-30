import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { CreateJobModal } from './CreateJobModal';

export function JobsManagementPage() {
  const { projectId = '1' } = useParams();
  const [isCreateOpen, setIsCreateOpen] = useState(false);

  return (
    <div>
      <div>JobsManagementPage</div>
      <button type="button" onClick={() => setIsCreateOpen(true)}>
        + Create Job
      </button>{' '}
      | <Link to={`/projects/${projectId}/jobs/1`}>Open Job #1</Link>
      <CreateJobModal open={isCreateOpen} onClose={() => setIsCreateOpen(false)} />
    </div>
  );
}
