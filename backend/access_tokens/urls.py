from django.urls import path

from .views import (
    AccessTokenDetailView,
    AccessTokenListCreateView,
    AccessTokenSelfView,
)

urlpatterns = [
    path("", AccessTokenListCreateView.as_view(), name="access_tokens_list_create"),
    path("self", AccessTokenSelfView.as_view(), name="access_tokens_self"),
    path("<uuid:pk>", AccessTokenDetailView.as_view(), name="access_tokens_detail"),
]
