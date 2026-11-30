from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

User = get_user_model()


class AccountsAPITests(APITestCase):
    def setUp(self):
        self.register_url = reverse('auth-register')
        self.login_url = reverse('auth-login')
        self.logout_url = reverse('auth-logout')
        self.forgot_password_url = reverse('auth-password-reset')
        self.profile_url = reverse('users-self')
        self.access_tokens_url = reverse('access-tokens-list')

        self.user_data = {
            'first_name': 'Alex',
            'last_name': 'Nguyen',
            'email': 'alex@example.com',
            'password': 'password123',
        }

    def test_register_success(self):
        resp = self.client.post(self.register_url, self.user_data, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertIn('key', resp.data)
        self.assertEqual(resp.data['user']['email'], self.user_data['email'])
        self.assertNotIn('role', resp.data['user'])

    def test_register_short_password_fails(self):
        resp = self.client.post(self.register_url, {**self.user_data, 'password': '123'}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_login_and_logout(self):
        self.client.post(self.register_url, self.user_data, format='json')
        login_resp = self.client.post(
            self.login_url,
            {'email': self.user_data['email'], 'password': self.user_data['password']},
            format='json',
        )
        self.assertEqual(login_resp.status_code, status.HTTP_200_OK)
        token = login_resp.data['key']

        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token}')
        logout_resp = self.client.post(self.logout_url)
        self.assertEqual(logout_resp.status_code, status.HTTP_200_OK)

        # Token should be revoked
        profile_resp = self.client.get(self.profile_url)
        self.assertEqual(profile_resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_profile_get_and_patch(self):
        reg = self.client.post(self.register_url, self.user_data, format='json')
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {reg.data['key']}")

        get_resp = self.client.get(self.profile_url)
        self.assertEqual(get_resp.status_code, status.HTTP_200_OK)

        patch_resp = self.client.patch(self.profile_url, {'first_name': 'Bob'}, format='json')
        self.assertEqual(patch_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_resp.data['user']['first_name'], 'Bob')

    def test_access_token_crud(self):
        reg = self.client.post(self.register_url, self.user_data, format='json')
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {reg.data['key']}")

        # Create
        create_resp = self.client.post(self.access_tokens_url, {'description': 'My Browser'}, format='json')
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED)
        self.assertIn('key', create_resp.data)
        token_id = create_resp.data['id']

        # List (key not exposed)
        list_resp = self.client.get(self.access_tokens_url)
        self.assertEqual(len(list_resp.data), 1)
        self.assertNotIn('key', list_resp.data[0])

        # Delete
        del_resp = self.client.delete(reverse('access-tokens-detail', args=[token_id]))
        self.assertEqual(del_resp.status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(self.client.get(self.access_tokens_url).data, [])
