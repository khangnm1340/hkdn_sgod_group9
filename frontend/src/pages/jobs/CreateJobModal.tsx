interface CreateJobModalProps {
  open: boolean;
  onClose: () => void;
}

export function CreateJobModal({ open, onClose }: CreateJobModalProps) {
  if (!open) return null;

  return (
    <div>
      <div>CreateJobModal</div>
      <button type="button" onClick={onClose}>
        Cancel
      </button>{' '}
      <button type="button" onClick={onClose}>
        Submit
      </button>
    </div>
  );
}
