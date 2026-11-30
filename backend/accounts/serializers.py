from django.contrib.auth import authenticate
from rest_framework import serializers
from .models import AccessToken, User


class RegisterSerializer(serializers.ModelSerializer):
    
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
    
    password = serializers.CharField(write_only=True, required=False, min_length=8)

    class Meta:
        model = User
        fields = ['id', 'email', 'first_name', 'last_name', 'password']
        read_only_fields = ['id', 'email']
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


class AccessTokenSerializer(serializers.ModelSerializer):
    """Trả về metadata của AccessToken (không lộ key khi list)."""

    class Meta:
        model = AccessToken
        fields = ['id', 'description', 'last_used', 'created_at']
        read_only_fields = ['id', 'last_used', 'created_at']


class AccessTokenCreateSerializer(serializers.ModelSerializer):
    """Dùng khi POST — trả về key đầy đủ (chỉ lần tạo)."""

    key = serializers.CharField(read_only=True)

    class Meta:
        model = AccessToken
        fields = ['id', 'description', 'key', 'created_at']
        read_only_fields = ['id', 'key', 'created_at']

    def create(self, validated_data):
        return AccessToken.objects.create(
            user=self.context['request'].user,
            **validated_data,
        )
