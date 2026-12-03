import { Search, Trash2 } from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { CreateProjectModal, type NewProjectInput } from './CreateProjectModal';
import './ProjectsPage.css';

interface ProjectItem {
  id: string;
  name: string;
  description: string;
  imageCount: number;
  annotationCount: number;
  updatedAt: string;
}

// shortcut: static sample projects until datasets API exists, replace with TanStack Query fetch when backend endpoints land
const INITIAL_PROJECTS: ProjectItem[] = [
  {
    id: '1',
    name: 'Street Sign OCR',
    description: 'Urban street signs and pedestrian face anonymization boxes.',
    imageCount: 128,
    annotationCount: 412,
    updatedAt: 'Updated 4h ago',
  },
  {
    id: '2',
    name: 'License Plate OCR v2',
    description: 'Parking entrance images for OCR and driver face boxes.',
    imageCount: 250,
    annotationCount: 101,
    updatedAt: 'Updated 2h ago',
  },
];

export function ProjectsPage() {
  const [projects, setProjects] = useState<ProjectItem[]>(INITIAL_PROJECTS);
  const [query, setQuery] = useState('');
  const [isCreateOpen, setIsCreateOpen] = useState(false);

  const normalizedQuery = query.trim().toLowerCase();
  const visibleProjects = normalizedQuery
    ? projects.filter((project) => project.name.toLowerCase().includes(normalizedQuery))
    : projects;

  const handleCreateProject = (input: NewProjectInput) => {
    setProjects((prev) => [
      {
        id: crypto.randomUUID(),
        name: input.name,
        description: input.description || 'No description provided.',
        imageCount: input.fileCount,
        annotationCount: 0,
        updatedAt: 'Updated just now',
      },
      ...prev,
    ]);
  };

  const handleDeleteProject = (project: ProjectItem) => {
    if (!window.confirm(`Delete project "${project.name}"?`)) return;
    setProjects((prev) => prev.filter((item) => item.id !== project.id));
  };

  return (
    <section className="projects-page" aria-label="Projects Dashboard">
      <div className="projects-page__toolbar">
        <label className="projects-page__search">
          <Search size={16} className="projects-page__search-icon" aria-hidden="true" />
          <input
            type="search"
            placeholder="Search datasets by name..."
            value={query}
            className="projects-page__search-input"
            onChange={(event) => setQuery(event.target.value)}
          />
        </label>

        <button
          type="button"
          className="projects-page__create-btn"
          onClick={() => setIsCreateOpen(true)}
        >
          + Create Project
        </button>
      </div>

      <div className="projects-page__list">
        {visibleProjects.length === 0 ? (
          <div className="projects-page__empty">No matching datasets found.</div>
        ) : (
          visibleProjects.map((project) => (
            <article key={project.id} className="project-card">
              <div className="project-card__info">
                <h2 className="project-card__title">{project.name}</h2>
                <p className="project-card__desc">{project.description}</p>
                <div className="project-card__stats">
                  {project.imageCount} images · {project.annotationCount} annotations
                </div>
                <div className="project-card__updated">{project.updatedAt}</div>
              </div>

              <div className="project-card__actions">
                <button
                  type="button"
                  aria-label={`Delete ${project.name}`}
                  className="project-card__delete-btn"
                  onClick={() => handleDeleteProject(project)}
                >
                  <Trash2 size={20} strokeWidth={1.8} aria-hidden="true" />
                </button>
                <Link
                  to={`/projects/${project.id}/jobs`}
                  className="project-card__btn project-card__btn--open"
                >
                  Open Jobs
                </Link>
                <button
                  type="button"
                  className="project-card__btn project-card__btn--export"
                >
                  Export ZIP
                </button>
              </div>
            </article>
          ))
        )}
      </div>

      {isCreateOpen ? (
        <CreateProjectModal
          onClose={() => setIsCreateOpen(false)}
          onCreate={handleCreateProject}
        />
      ) : null}
    </section>
  );
}
