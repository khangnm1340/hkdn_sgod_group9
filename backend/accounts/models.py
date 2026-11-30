import secrets

from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    email = models.EmailField(unique=True)
    username = models.CharField(max_length=150, blank=True, null=True)

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['first_name', 'last_name']

    def __str__(self):
        return self.email


class AccessToken(models.Model):
    """Session / Personal API token — user có thể tạo, xem danh sách và thu hồi."""

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='access_tokens',
    )
    key = models.CharField(max_length=64, unique=True, editable=False)
    description = models.CharField(max_length=255, blank=True, default='')
    last_used = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def save(self, *args, **kwargs):
        if not self.key:
            self.key = secrets.token_hex(32)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Token({self.user.email}, {self.description or self.key[:8]})"
