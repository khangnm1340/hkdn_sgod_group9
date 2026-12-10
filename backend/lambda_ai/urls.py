from django.urls import path

from lambda_ai.views import (
    LambdaFunctionDetailView,
    LambdaFunctionInvokeView,
    LambdaFunctionsListView,
)

urlpatterns = [
    path("functions", LambdaFunctionsListView.as_view(), name="lambda-functions-list"),
    path("functions/<str:func_id>", LambdaFunctionDetailView.as_view(), name="lambda-function-detail"),
    path("functions/<str:func_id>/invoke", LambdaFunctionInvokeView.as_view(), name="lambda-function-invoke"),
]
