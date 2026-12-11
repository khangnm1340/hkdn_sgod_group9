from django.urls import path

from functions.views import (
    NativeFunctionDetailView,
    NativeFunctionPreviewView,
    NativeFunctionsListCreateView,
)

urlpatterns = [
    path("", NativeFunctionsListCreateView.as_view(), name="functions-list-create"),
    path("<uuid:function_id>", NativeFunctionDetailView.as_view(), name="functions-detail"),
    path("<uuid:function_id>/preview", NativeFunctionPreviewView.as_view(), name="functions-preview"),
]
