from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import OuterRef, Subquery
from django.http import Http404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from datasets.constants import JobStatus
from datasets.models import Job, JobAssignment, JobMode, JobStage

from .models import Invitation, InvitationStatus, Membership, Organization, Role


class OrganizationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Organization
        fields = ("id", "name", "description", "created_at")
        read_only_fields = ("id", "created_at")


class OrganizationDetailSerializer(OrganizationSerializer):
    my_role = serializers.ChoiceField(choices=Role.choices)

    class Meta(OrganizationSerializer.Meta):
        fields = (*OrganizationSerializer.Meta.fields, "my_role")


class MembershipSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source="user.email", read_only=True)
    user_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = Membership
        fields = ("user_id", "email", "role", "created_at")
        read_only_fields = ("created_at",)


class RoleSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=Role.choices)


class InviteSerializer(serializers.Serializer):
    email = serializers.EmailField()
    role = serializers.ChoiceField(choices=Role.choices)


class InvitationSerializer(serializers.ModelSerializer):
    organization_name = serializers.CharField(source="organization.name")
    status = serializers.SerializerMethodField()

    def get_status(self, obj) -> str:
        if obj.status == InvitationStatus.PENDING and obj.expires_at <= timezone.now():
            return InvitationStatus.EXPIRED
        return obj.status

    class Meta:
        model = Invitation
        fields = ("id", "organization_id", "organization_name", "email", "role", "status",
                  "invited_by_id", "created_at", "expires_at", "responded_at")


def organization_for(user, organization_id, *, owner_only=False, lock=False):
    organizations = Organization.objects.select_for_update() if lock else Organization.objects
    organization = organizations.filter(pk=organization_id).first()
    if organization is None:
        raise Http404
    membership = Membership.objects.filter(organization=organization, user=user).first()
    if membership is None:
        raise Http404
    if owner_only and membership.role != Role.OWNER:
        raise PermissionDenied("Only an organization owner can do this.")
    return organization, membership


def conflict(detail):
    return Response({"error": {"code": "conflict", "message": detail}}, status=409)


class OrganizationListView(APIView):
    @extend_schema(responses=OrganizationSerializer(many=True))
    def get(self, request):
        items = Organization.objects.filter(memberships__user=request.user).order_by("name", "id")
        return Response(OrganizationSerializer(items, many=True).data)

    @extend_schema(request=OrganizationSerializer, responses={201: OrganizationSerializer})
    @transaction.atomic
    def post(self, request):
        serializer = OrganizationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        organization = serializer.save()
        Membership.objects.create(organization=organization, user=request.user, role=Role.OWNER)
        return Response(serializer.data, status=201)


class OrganizationDetailView(APIView):
    @extend_schema(responses=OrganizationDetailSerializer)
    def get(self, request, organization_id):
        organization, member = organization_for(request.user, organization_id)
        return Response({**OrganizationSerializer(organization).data, "my_role": member.role})

    @extend_schema(request=OrganizationSerializer, responses=OrganizationSerializer)
    @transaction.atomic
    def patch(self, request, organization_id):
        organization, _ = organization_for(request.user, organization_id, owner_only=True, lock=True)
        serializer = OrganizationSerializer(organization, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    @extend_schema(responses={204: None, 409: None})
    @transaction.atomic
    def delete(self, request, organization_id):
        organization, _ = organization_for(request.user, organization_id, owner_only=True, lock=True)
        if organization.tasks.exists():
            return conflict("Move or delete the organization's tasks before deleting it.")
        organization.delete()
        return Response(status=204)


class MembershipListView(APIView):
    @extend_schema(responses=MembershipSerializer(many=True))
    def get(self, request, organization_id):
        organization, _ = organization_for(request.user, organization_id)
        items = organization.memberships.select_related("user").order_by("user_id")
        return Response(MembershipSerializer(items, many=True).data)


class MembershipDetailView(APIView):
    def _get(self, request, organization_id, user_id):
        organization, _ = organization_for(request.user, organization_id, owner_only=True, lock=True)
        member = organization.memberships.select_related("user").filter(user_id=user_id).first()
        if member is None:
            raise Http404
        return member

    def _last_owner(self, member):
        return member.role == Role.OWNER and not member.organization.memberships.filter(
            role=Role.OWNER,
        ).exclude(pk=member.pk).exists()

    @extend_schema(request=RoleSerializer, responses={200: MembershipSerializer, 409: None})
    @transaction.atomic
    def patch(self, request, organization_id, user_id):
        member = self._get(request, organization_id, user_id)
        serializer = RoleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        role = serializer.validated_data["role"]
        if role != Role.OWNER and self._last_owner(member):
            return conflict("The organization must retain at least one owner.")
        if role == Role.WORKER and member.user.assigned_organization_jobs.filter(
            task__organization_id=organization_id, stage="acceptance",
        ).exclude(state="completed").exists():
            return conflict("Reassign active acceptance jobs before changing this role.")
        member.role = role
        member.save(update_fields=["role"])
        return Response(MembershipSerializer(member).data)

    @extend_schema(responses={204: None, 409: None})
    @transaction.atomic
    def delete(self, request, organization_id, user_id):
        member = self._get(request, organization_id, user_id)
        if self._last_owner(member):
            return conflict("The organization must retain at least one owner.")
        active = Job.objects.filter(task__organization_id=organization_id).exclude(status=JobStatus.COMPLETED)
        if active.filter(assignee=member.user).exists():
            return conflict("Reassign this member's active jobs before removing them.")
        last_annotator = JobAssignment.objects.filter(job_id=OuterRef("pk"), stage=JobStage.ANNOTATION).order_by(
            "-created_at", "-pk",
        ).values("assignee_id")[:1]
        if active.filter(mode=JobMode.MANUAL, stage=JobStage.VALIDATION).alias(
            last_annotator_id=Subquery(last_annotator),
        ).filter(last_annotator_id=member.user_id).exists():
            return conflict("Finish validation before removing the annotator who would receive a returned job.")
        member.delete()
        return Response(status=204)


class OrganizationInvitationView(APIView):
    @extend_schema(responses=InvitationSerializer(many=True))
    def get(self, request, organization_id):
        organization, _ = organization_for(request.user, organization_id, owner_only=True)
        return Response(InvitationSerializer(organization.invitations.order_by("-created_at"), many=True).data)

    @extend_schema(request=InviteSerializer, responses={201: InvitationSerializer, 409: None})
    @transaction.atomic
    def post(self, request, organization_id):
        organization, _ = organization_for(request.user, organization_id, owner_only=True, lock=True)
        serializer = InviteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"].strip().lower()
        recipients = list(get_user_model().objects.filter(email__iexact=email, is_active=True)[:2])
        if len(recipients) != 1:
            raise ValidationError({"email": "Select the address of one active Label Space account."})
        recipient = recipients[0]
        if organization.memberships.filter(user=recipient).exists():
            return conflict("This account is already an organization member.")
        now = timezone.now()
        pending = organization.invitations.filter(recipient=recipient, status=InvitationStatus.PENDING)
        pending.filter(expires_at__lte=now).update(status=InvitationStatus.EXPIRED)
        if pending.exists():
            return conflict("This address already has a pending invitation.")
        invitation = Invitation.objects.create(
            organization=organization, email=email, recipient=recipient, role=serializer.validated_data["role"],
            invited_by=request.user, expires_at=now + timedelta(days=7),
        )
        return Response(InvitationSerializer(invitation).data, status=201)


class InvitationInboxView(APIView):
    @extend_schema(responses=InvitationSerializer(many=True))
    def get(self, request):
        items = Invitation.objects.filter(recipient=request.user).select_related(
            "organization",
        ).order_by("-created_at")
        return Response(InvitationSerializer(items, many=True).data)


class InvitationDecisionSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=("accept", "decline"))


class InvitationDecisionView(APIView):
    @extend_schema(request=InvitationDecisionSerializer, responses={200: InvitationSerializer, 409: None})
    @transaction.atomic
    def post(self, request, invitation_id):
        serializer = InvitationDecisionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        invitation = Invitation.objects.filter(pk=invitation_id, recipient=request.user).first()
        if invitation is None:
            raise Http404
        organization = Organization.objects.select_for_update().filter(pk=invitation.organization_id).first()
        if organization is None:
            raise Http404
        invitation = organization.invitations.filter(pk=invitation_id, recipient=request.user).first()
        if invitation is None:
            raise Http404
        if invitation.status != InvitationStatus.PENDING:
            return conflict("This invitation has already been resolved.")
        now = timezone.now()
        if invitation.expires_at <= now:
            invitation.status = InvitationStatus.EXPIRED
            invitation.save(update_fields=["status"])
            return conflict("This invitation has expired.")
        if serializer.validated_data["decision"] == "accept":
            Membership.objects.get_or_create(
                organization=organization, user=request.user, defaults={"role": invitation.role},
            )
            invitation.status = InvitationStatus.ACCEPTED
        else:
            invitation.status = InvitationStatus.DECLINED
        invitation.responded_at = now
        invitation.save(update_fields=["status", "responded_at"])
        return Response(InvitationSerializer(invitation).data)


class InvitationRevokeView(APIView):
    @extend_schema(request=None, responses={200: InvitationSerializer, 409: None})
    @transaction.atomic
    def post(self, request, organization_id, invitation_id):
        organization, _ = organization_for(request.user, organization_id, owner_only=True, lock=True)
        invitation = organization.invitations.filter(pk=invitation_id).first()
        if invitation is None:
            raise Http404
        if invitation.status != InvitationStatus.PENDING or invitation.expires_at <= timezone.now():
            return conflict("Only a pending invitation can be revoked.")
        invitation.status = InvitationStatus.REVOKED
        invitation.responded_at = timezone.now()
        invitation.save(update_fields=["status", "responded_at"])
        return Response(InvitationSerializer(invitation).data)
