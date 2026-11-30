from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from .models import User
from .models import AccessToken, User
from .serializers import (
    AccessTokenCreateSerializer,
    AccessTokenSerializer,
    ForgotPasswordSerializer,
    LoginSerializer,
    RegisterSerializer,
    UserProfileSerializer,
)


class RegisterView(APIView):
    
    permission_classes = [AllowAny]
    serializer_class = RegisterSerializer

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        token, _ = Token.objects.get_or_create(user=user)
        return Response({
            'key': token.key,
            'user': UserProfileSerializer(user).data
        }, status=status.HTTP_201_CREATED)


class LoginView(APIView):
    
    permission_classes = [AllowAny]
    serializer_class = LoginSerializer

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data['user']
        token, _ = Token.objects.get_or_create(user=user)
        return Response({
            'key': token.key,
            'user': UserProfileSerializer(user).data
        }, status=status.HTTP_200_OK)


class UserProfileView(APIView):
    
    serializer_class = UserProfileSerializer

    def get(self, request):
        serializer = UserProfileSerializer(request.user)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def patch(self, request):
        serializer = UserProfileSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({
            'message': 'The account information has been successfully updated',
            'user': serializer.data
        }, status=status.HTTP_200_OK)


class LogoutView(APIView):
    
    def post(self, request):
        if request.auth:
            request.auth.delete()
        return Response({'detail': 'Đăng xuất thành công.'}, status=status.HTTP_200_OK)


class ForgotPasswordView(APIView):
    
    permission_classes = [AllowAny]
    serializer_class = ForgotPasswordSerializer

    def post(self, request):
        serializer = ForgotPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data['email']

        
        
        return Response({
            'detail': f'If an account exists for {email}, a password reset link has been sent.'
        }, status=status.HTTP_200_OK)


class AccessTokenListCreateView(APIView):
    """GET/POST /api/access_tokens — Liệt kê và tạo session/API token."""

    def get(self, request):
        tokens = AccessToken.objects.filter(user=request.user)
        serializer = AccessTokenSerializer(tokens, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = AccessTokenCreateSerializer(
            data=request.data, context={'request': request}
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class AccessTokenDetailView(APIView):
    """GET/DELETE /api/access_tokens/<id> — Xem hoặc thu hồi token."""

    def get_object(self, pk, user):
        try:
            return AccessToken.objects.get(pk=pk, user=user)
        except AccessToken.DoesNotExist:
            return None

    def get(self, request, pk):
        token = self.get_object(pk, request.user)
        if token is None:
            return Response({'detail': 'Không tìm thấy token.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(AccessTokenSerializer(token).data)

    def delete(self, request, pk):
        token = self.get_object(pk, request.user)
        if token is None:
            return Response({'detail': 'Không tìm thấy token.'}, status=status.HTTP_404_NOT_FOUND)
        token.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
