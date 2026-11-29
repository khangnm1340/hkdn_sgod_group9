from django.urls import path
from .views import (
    RegisterView,
    LoginView,
    LogoutView,
    UserProfileView,
    ForgotPasswordView,
)

urlpatterns = [
    path('auth/register', RegisterView.as_view(), name='auth-register'),
    path('auth/login', LoginView.as_view(), name='auth-login'),
    path('auth/logout', LogoutView.as_view(), name='auth-logout'),
    path('auth/password/reset', ForgotPasswordView.as_view(), name='auth-password-reset'),
    path('users/self', UserProfileView.as_view(), name='users-self'),
]
