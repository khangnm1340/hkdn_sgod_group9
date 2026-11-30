from rest_framework.exceptions import NotFound

def require_dataset_owner(user, dataset):
    """Only Dataset.created_by, the dataset owner, can access its annotations."""
    if not user.is_authenticated or dataset.created_by_id != user.id:
        raise NotFound("Resource not found.")
