from django.contrib.auth import get_user_model
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Job, Task
from .serializers import JobCreateSerializer, JobSerializer, TaskSerializer

User = get_user_model()


def _get_task_for_user(pk, user):
    """Return task if user is owner or assigned to at least one job in it, else 404."""
    task = get_object_or_404(Task, pk=pk)
    if task.owner_id != user.id and not task.jobs.filter(assignee=user).exists():
        raise NotFound()
    return task


class TaskListCreateView(APIView):
    """
    GET  /api/tasks/  — List tasks user owns or has a job assigned in.
    POST /api/tasks/  — Create a new task (creator becomes task owner).
    """

    def get(self, request):
        tasks = Task.objects.filter(
            Q(owner=request.user) | Q(jobs__assignee=request.user)
        ).distinct()
        serializer = TaskSerializer(tasks, many=True, context={'request': request})
        return Response(serializer.data)

    def post(self, request):
        serializer = TaskSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        task = serializer.save()
        return Response(
            TaskSerializer(task, context={'request': request}).data,
            status=status.HTTP_201_CREATED,
        )


class TaskDetailView(APIView):
    """
    GET    /api/tasks/<id>/  — View task (owner or job assignee).
    PATCH  /api/tasks/<id>/  — Update task (task owner only).
    DELETE /api/tasks/<id>/  — Delete task (task owner only).
    """

    def get(self, request, pk):
        task = _get_task_for_user(pk, request.user)
        return Response(TaskSerializer(task, context={'request': request}).data)

    def patch(self, request, pk):
        task = _get_task_for_user(pk, request.user)
        if task.owner_id != request.user.id:
            return Response(
                {'detail': 'Chỉ Task Owner mới có quyền chỉnh sửa task.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = TaskSerializer(
            task, data=request.data, partial=True, context={'request': request}
        )
        serializer.is_valid(raise_exception=True)
        task = serializer.save()
        return Response(TaskSerializer(task, context={'request': request}).data)

    def delete(self, request, pk):
        task = _get_task_for_user(pk, request.user)
        if task.owner_id != request.user.id:
            return Response(
                {'detail': 'Chỉ Task Owner mới có quyền xóa task.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        task.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class JobListCreateView(APIView):
    """
    GET  /api/tasks/<task_pk>/jobs/  — List jobs (owner sees all; assignee sees theirs).
    POST /api/tasks/<task_pk>/jobs/  — Create a job and optionally assign a user (owner only).
    """

    def get(self, request, task_pk):
        task = _get_task_for_user(task_pk, request.user)
        if task.owner_id == request.user.id:
            jobs = task.jobs.select_related('assignee')
        else:
            jobs = task.jobs.filter(assignee=request.user).select_related('assignee')
        return Response(JobSerializer(jobs, many=True).data)

    def post(self, request, task_pk):
        task = _get_task_for_user(task_pk, request.user)
        if task.owner_id != request.user.id:
            return Response(
                {'detail': 'Chỉ Task Owner mới có quyền tạo job.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = JobCreateSerializer(data=request.data, context={'task': task})
        serializer.is_valid(raise_exception=True)
        job = serializer.save()
        return Response(JobSerializer(job).data, status=status.HTTP_201_CREATED)


class JobDetailView(APIView):
    """
    GET    /api/jobs/<id>/  — View job (task owner or job assignee).
    PATCH  /api/jobs/<id>/  — Owner can reassign/update status; assignee can update status.
    DELETE /api/jobs/<id>/  — Delete job (task owner only).
    """

    def _get_job(self, pk, user):
        job = get_object_or_404(Job.objects.select_related('task', 'assignee'), pk=pk)
        if job.task.owner_id != user.id and job.assignee_id != user.id:
            raise NotFound()
        return job

    def get(self, request, pk):
        job = self._get_job(pk, request.user)
        return Response(JobSerializer(job).data)

    def patch(self, request, pk):
        job = self._get_job(pk, request.user)
        is_task_owner = job.task.owner_id == request.user.id

        if 'assignee_email' in request.data:
            if not is_task_owner:
                return Response(
                    {'detail': 'Chỉ Task Owner mới có quyền assign user.'},
                    status=status.HTTP_403_FORBIDDEN,
                )
            email = request.data['assignee_email']
            if email is None:
                job.assignee = None
            else:
                try:
                    job.assignee = User.objects.get(email=email)
                except User.DoesNotExist:
                    return Response(
                        {'assignee_email': 'Không tìm thấy user với email này.'},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

        if 'status' in request.data:
            new_status = request.data['status']
            if new_status not in Job.Status.values:
                return Response(
                    {'status': f'Trạng thái không hợp lệ. Chọn: {list(Job.Status.values)}'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            job.status = new_status

        job.save()
        return Response(JobSerializer(job).data)

    def delete(self, request, pk):
        job = self._get_job(pk, request.user)
        if job.task.owner_id != request.user.id:
            return Response(
                {'detail': 'Chỉ Task Owner mới có quyền xóa job.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        job.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
