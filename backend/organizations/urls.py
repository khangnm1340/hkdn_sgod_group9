from django.urls import path

from . import views


urlpatterns = [
    path("organizations/", views.OrganizationListView.as_view(), name="organization-list"),
    path("organizations/<uuid:organization_id>/", views.OrganizationDetailView.as_view(), name="organization-detail"),
    path("organizations/<uuid:organization_id>/members/", views.MembershipListView.as_view(), name="organization-members"),
    path("organizations/<uuid:organization_id>/members/<int:user_id>/", views.MembershipDetailView.as_view(), name="organization-member"),
    path("organizations/<uuid:organization_id>/invitations/", views.OrganizationInvitationView.as_view(), name="organization-invitations"),
    path("organizations/<uuid:organization_id>/invitations/<uuid:invitation_id>/revoke/", views.InvitationRevokeView.as_view(), name="organization-invitation-revoke"),
    path("invitations/", views.InvitationInboxView.as_view(), name="invitation-inbox"),
    path("invitations/<uuid:invitation_id>/respond/", views.InvitationDecisionView.as_view(), name="invitation-decision"),
]
