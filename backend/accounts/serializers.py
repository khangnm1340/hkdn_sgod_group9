from django.contrib.auth import authenticate
from rest_framework import serializers
from .models import User


class RegisterSerializer(serializers.ModelSerializer):
    """Khớp màn hình CREATE ACCOUNT: First Name, Last Name, Email, Password (min 8 chars)"""
    password = serializers.CharField(write_only=True, min_length=8)

    class Meta:
        model = User
        fields = ['first_name', 'last_name', 'email', 'password']

    def create(self, validated_data):
        user = User.objects.create_user(
            username=validated_data['email'],  
            email=validated_data['email'],
            first_name=validated_data.get('first_name', ''),
            last_name=validated_data.get('last_name', ''),
            password=validated_data['password'],
        )
        return user


class LoginSerializer(serializers.Serializer):
    """Khớp màn hình WELCOME TO LABEL SPACE: Email & Password"""
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)

    def validate(self, attrs):
        user = authenticate(
            username=attrs.get('email'),  
            password=attrs.get('password')
        )
        if not user:
            raise serializers.ValidationError('Email hoặc mật khẩu không chính xác.')
        if not user.is_active:
            raise serializers.ValidationError('Tài khoản này đã bị vô hiệu hóa.')

        attrs['user'] = user
        return attrs


class UserProfileSerializer(serializers.ModelSerializer):
    """Khớp màn hình 03 · Profile Settings & Header góc phải (Alex Nguyen / alex@example.com)"""
    password = serializers.CharField(write_only=True, required=False, min_length=8)

    class Meta:
        model = User
        fields = ['id', 'email', 'first_name', 'last_name', 'role', 'password']
        read_only_fields = ['id', 'email', 'role']  
    def update(self, instance, validated_data):
        password = validated_data.pop('password', None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        if password:
            instance.set_password(password)
        instance.save()
        return instance


class ForgotPasswordSerializer(serializers.Serializer):
    """Khớp màn hình FORGOT PASSWORD?: Email address"""
    email = serializers.EmailField()
