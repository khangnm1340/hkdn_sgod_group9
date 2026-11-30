from __future__ import annotations

import hashlib
import secrets
import uuid
from typing import Any

from django.conf import settings
from django.db import models
from django.utils import timezone


class PersonalAccessToken(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="access_tokens",
    )
    name = models.CharField(max_length=128)
    token_hash = models.CharField(max_length=64, unique=True, db_index=True)
    prefix = models.CharField(max_length=16, default="sgod")
    read_only = models.BooleanField(default=False)
    expiry_date = models.DateTimeField(null=True, blank=True)
    last_used = models.DateTimeField(null=True, blank=True)
    created_date = models.DateTimeField(auto_now_add=True)
    updated_date = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_date"]

    def __str__(self) -> str:
        return f"{self.name} ({self.user.email})"

    @property
    def is_expired(self) -> bool:
        return bool(self.expiry_date and timezone.now() > self.expiry_date)

    @classmethod
    def hash_token(cls, raw_token: str) -> str:
        return hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest()

    @classmethod
    def create_token(
        cls,
        user: Any,
        name: str,
        expiry_date: Any = None,
        read_only: bool = False,
    ) -> tuple[PersonalAccessToken, str]:
        raw_token = f"sgod_{secrets.token_urlsafe(32)}"
        token_hash = cls.hash_token(raw_token)
        instance = cls.objects.create(
            user=user,
            name=name,
            token_hash=token_hash,
            prefix=raw_token[:8],
            expiry_date=expiry_date,
            read_only=read_only,
        )
        return instance, raw_token
