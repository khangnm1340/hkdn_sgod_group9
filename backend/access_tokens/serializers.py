from __future__ import annotations

from typing import Any

from rest_framework import serializers

from .models import PersonalAccessToken


class AccessTokenReadSerializer(serializers.ModelSerializer):
    class Meta:
        model = PersonalAccessToken
        fields = (
            "id",
            "name",
            "prefix",
            "read_only",
            "expiry_date",
            "created_date",
            "last_used",
        )
        read_only_fields = (
            "id",
            "prefix",
            "created_date",
            "last_used",
        )


class AccessTokenCreateSerializer(serializers.ModelSerializer):
    token = serializers.CharField(read_only=True)

    class Meta:
        model = PersonalAccessToken
        fields = (
            "id",
            "name",
            "expiry_date",
            "read_only",
            "token",
            "created_date",
        )
        read_only_fields = ("id", "token", "created_date")

    def create(self, validated_data: dict[str, Any]) -> PersonalAccessToken:
        user = self.context["request"].user
        instance, raw_token = PersonalAccessToken.create_token(
            user=user,
            name=validated_data["name"],
            expiry_date=validated_data.get("expiry_date"),
            read_only=validated_data.get("read_only", False),
        )
        instance.token = raw_token
        return instance


class AccessTokenUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = PersonalAccessToken
        fields = ("name", "expiry_date", "read_only")
