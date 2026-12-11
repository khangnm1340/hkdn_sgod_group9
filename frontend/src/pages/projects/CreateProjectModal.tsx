interface CreateProjectModalProps {
  open: boolean;
  onClose: () => void;
}

export function CreateProjectModal({ open, onClose }: CreateProjectModalProps) {
  if (!open) return null;

  return (
    <div>
      <div>CreateProjectModal</div>
      <button type="button" onClick={onClose}>
        Cancel
      </button>{' '}
      <button type="button" onClick={onClose}>
        Submit &amp; Continue
      </button>
    </div>
  );
}
