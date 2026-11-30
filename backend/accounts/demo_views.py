from django.shortcuts import render


def demo_auth_lab_view(request):
    return render(request, "demo/auth_lab.html")


def demo_login_view(request):
    return demo_auth_lab_view(request)


def demo_tokens_view(request):
    return demo_auth_lab_view(request)


def demo_permission_check_view(request):
    return demo_auth_lab_view(request)
