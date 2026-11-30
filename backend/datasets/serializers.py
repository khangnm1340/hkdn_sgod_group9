from django.contrib.auth import get_user_model
from rest_framework import serializers

from .models import Job, Task

User = get_user_model()


class TaskSerializer(serializers.ModelSerializer):
    owner_email = serializers.EmailField(source='owner.email', read_only=True)
    is_owner = serializers.SerializerMethodField()
    job_count = serializers.SerializerMethodField()

    class Meta:
        model = Task
        fields = [
            'id', 'name', 'description',
            'owner', 'owner_email', 'is_owner', 'job_count',
            'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'owner', 'owner_email', 'is_owner', 'job_count', 'created_at', 'updated_at']

    def get_is_owner(self, obj):
        request = self.context.get('request')
        if not request or not request.user.is_authenticated:
            return False
        return obj.owner_id == request.user.id

    def get_job_count(self, obj):
        return obj.jobs.count()

    def create(self, validated_data):
        return Task.objects.create(
            owner=self.context['request'].user,
            **validated_data,
        )


class JobSerializer(serializers.ModelSerializer):
    task_id = serializers.UUIDField(source='task.id', read_only=True)
    assignee_email = serializers.EmailField(source='assignee.email', read_only=True, default=None)

    class Meta:
        model = Job
        fields = [
            'id', 'task_id', 'assignee', 'assignee_email',
            'status', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'task_id', 'assignee_email', 'created_at', 'updated_at']


class JobCreateSerializer(serializers.Serializer):
    assignee_email = serializers.EmailField(required=False, allow_null=True)

    def validate_assignee_email(self, value):
        if value is None:
            return None
        try:
            return User.objects.get(email=value)
        except User.DoesNotExist:
            raise serializers.ValidationError('Không tìm thấy user với email này.')

    def create(self, validated_data):
        return Job.objects.create(
            task=self.context['task'],
            assignee=validated_data.get('assignee_email'),
        )
