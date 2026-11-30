from django.shortcuts import render


def demo_login_view(request):
    return render(request, "demo/login.html")


def demo_tokens_view(request):
    return render(request, "demo/tokens.html")


def demo_permission_check_view(request):
    return render(request, "demo/permission_check.html")
