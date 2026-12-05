import { Search, Trash2 } from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { resolveEditorMode } from '../../lib/editor-utils';
import {
  getTasksSnapshot,
  setTasksSnapshot,
  type TaskItem,
} from '../jobs/jobs-data';
import { CreateTaskModal, type NewTaskInput } from './CreateTaskModal';
import './TasksPage.css';

export function TasksPage() {
  const [tasks, setTasks] = useState<TaskItem[]>(() => getTasksSnapshot());
  const [query, setQuery] = useState('');
  const [isCreateOpen, setIsCreateOpen] = useState(false);

  const normalizedQuery = query.trim().toLowerCase();
  const visibleTasks = normalizedQuery
    ? tasks.filter((task) => task.name.toLowerCase().includes(normalizedQuery))
    : tasks;

  const updateTasks = (next: TaskItem[]) => {
    setTasksSnapshot(next);
    setTasks(next);
  };

  const handleCreateTask = (input: NewTaskInput) => {
    updateTasks([
      {
        id: crypto.randomUUID(),
        name: input.name,
        description: input.description || 'No description provided.',
        labelType: resolveEditorMode(`${input.labelName} ${input.name}`),
        imageCount: input.fileCount,
        annotationCount: 0,
        updatedAt: 'Updated just now',
      },
      ...tasks,
    ]);
  };

  const handleDeleteTask = (task: TaskItem) => {
    if (!window.confirm(`Delete task "${task.name}"?`)) return;
    updateTasks(tasks.filter((item) => item.id !== task.id));
  };

  return (
    <section className="tasks-page" aria-label="Tasks Dashboard">
      <div className="tasks-page__toolbar">
        <label className="tasks-page__search">
          <Search size={16} className="tasks-page__search-icon" aria-hidden="true" />
          <input
            type="search"
            placeholder="Search datasets by name..."
            value={query}
            className="tasks-page__search-input"
            onChange={(event) => setQuery(event.target.value)}
          />
        </label>

        <button
          type="button"
          className="tasks-page__create-btn"
          onClick={() => setIsCreateOpen(true)}
        >
          + Create Task
        </button>
      </div>

      <div className="tasks-page__list">
        {visibleTasks.length === 0 ? (
          <div className="tasks-page__empty">No matching datasets found.</div>
        ) : (
          visibleTasks.map((task) => (
            <article key={task.id} className="task-card">
              <div className="task-card__info">
                <h2 className="task-card__title">{task.name}</h2>
                <p className="task-card__desc">{task.description}</p>
                <div className="task-card__stats">
                  {task.imageCount} images · {task.annotationCount} annotations
                </div>
                <div className="task-card__updated">{task.updatedAt}</div>
              </div>

              <div className="task-card__actions">
                <button
                  type="button"
                  aria-label={`Delete ${task.name}`}
                  className="task-card__delete-btn"
                  onClick={() => handleDeleteTask(task)}
                >
                  <Trash2 size={20} strokeWidth={1.8} aria-hidden="true" />
                </button>
                <Link
                  to={`/tasks/${task.id}/jobs`}
                  className="task-card__btn task-card__btn--open"
                >
                  Open Jobs
                </Link>
                <button
                  type="button"
                  className="task-card__btn task-card__btn--export"
                >
                  Export ZIP
                </button>
              </div>
            </article>
          ))
        )}
      </div>

      {isCreateOpen ? (
        <CreateTaskModal
          onClose={() => setIsCreateOpen(false)}
          onCreate={handleCreateTask}
        />
      ) : null}
    </section>
  );
}
