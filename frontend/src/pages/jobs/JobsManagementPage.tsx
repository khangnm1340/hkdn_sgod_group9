import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import './JobsManagementPage.css';

type JobStatus = 'in-progress' | 'rejected' | 'completed';

interface JobItem {
  id: number;
  projectName: string;
  title: string;
  status: JobStatus;
}

// shortcut: static sample jobs until jobs API exists, replace with TanStack Query fetch when backend endpoints land
const INITIAL_JOBS: JobItem[] = [
  {
    id: 1,
    projectName: 'Street Sign OCR',
    title: 'Street Sign OCR',
    status: 'in-progress',
  },
  {
    id: 2,
    projectName: 'Street Sign OCR',
    title: 'Street Sign Face',
    status: 'in-progress',
  },
];

export function JobsManagementPage() {
  const { projectId = '1' } = useParams();
  const [jobs, setJobs] = useState<JobItem[]>(INITIAL_JOBS);

  const handleStatusChange = (jobId: number, status: JobStatus) => {
    setJobs((prev) =>
      prev.map((job) => (job.id === jobId ? { ...job, status } : job)),
    );
  };

  return (
    <section className="jobs-page" aria-label="Jobs Management">
      <div className="jobs-page__toolbar">
        <button type="button" className="jobs-page__create-btn">
          + Create Job
        </button>
      </div>

      <div className="jobs-page__list">
        {jobs.map((job) => (
          <article key={job.id} className="job-card">
            <div className="job-card__info">
              <div className="job-card__id">Job #{job.id}</div>
              <div className="job-card__breadcrumb">
                Projects / {job.projectName}
              </div>
              <h2 className="job-card__title">{job.title}</h2>

              <div className="job-card__actions">
                <Link
                  to={`/projects/${projectId}/jobs/${job.id}`}
                  className="job-card__btn job-card__btn--open"
                >
                  Open
                </Link>
                <button
                  type="button"
                  className="job-card__btn job-card__btn--secondary"
                >
                  Import annotations
                </button>
                <button
                  type="button"
                  className="job-card__btn job-card__btn--secondary"
                >
                  Export annotations
                </button>
                <button
                  type="button"
                  className="job-card__btn job-card__btn--auto-label"
                >
                  Auto-Label
                </button>
              </div>
            </div>

            <div className="job-card__status">
              <label
                htmlFor={`job-status-${job.id}`}
                className="job-card__status-label"
              >
                Status:
              </label>
              <select
                id={`job-status-${job.id}`}
                className={`job-card__status-select job-card__status-select--${job.status}`}
                value={job.status}
                onChange={(e) =>
                  handleStatusChange(job.id, e.target.value as JobStatus)
                }
              >
                <option value="in-progress">In Progress</option>
                <option value="rejected">Rejected</option>
                <option value="completed">Completed</option>
              </select>
            </div>
          </article>
        ))}
      </div>
    </section>
  );
}
