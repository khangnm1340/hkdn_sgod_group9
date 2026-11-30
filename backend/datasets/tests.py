from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

User = get_user_model()


def _make_user(email):
    return User.objects.create_user(
        username=email,
        email=email,
        password='password123',
        first_name='Test',
        last_name='User',
    )


def _auth(client, user):
    token, _ = Token.objects.get_or_create(user=user)
    client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')


class TaskAndJobTests(APITestCase):
    def setUp(self):
        self.owner = _make_user('owner@example.com')
        self.worker = _make_user('worker@example.com')
        self.outsider = _make_user('outsider@example.com')

    def test_create_task_and_assign_job(self):
        _auth(self.client, self.owner)
        task_resp = self.client.post(
            reverse('task-list'),
            {'name': 'OCR Batch 1', 'description': 'Test task'},
            format='json',
        )
        self.assertEqual(task_resp.status_code, status.HTTP_201_CREATED)
        self.assertTrue(task_resp.data['is_owner'])
        task_id = task_resp.data['id']

        # Owner creates a job and assigns worker
        job_resp = self.client.post(
            reverse('job-list', args=[task_id]),
            {'assignee_email': self.worker.email},
            format='json',
        )
        self.assertEqual(job_resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(job_resp.data['assignee_email'], self.worker.email)
        job_id = job_resp.data['id']

        # Worker can see the task and their job, but cannot edit/delete the task
        _auth(self.client, self.worker)
        self.assertEqual(self.client.get(reverse('task-detail', args=[task_id])).status_code, status.HTTP_200_OK)
        self.assertEqual(
            self.client.patch(reverse('task-detail', args=[task_id]), {'name': 'Hacked'}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )
        # Worker can update job status, but cannot reassign
        self.assertEqual(
            self.client.patch(reverse('job-detail', args=[job_id]), {'status': 'in_progress'}, format='json').status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            self.client.patch(reverse('job-detail', args=[job_id]), {'assignee_email': self.outsider.email}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Outsider cannot see task or job
        _auth(self.client, self.outsider)
        self.assertEqual(self.client.get(reverse('task-detail', args=[task_id])).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.get(reverse('job-detail', args=[job_id])).status_code, status.HTTP_404_NOT_FOUND)
