from django.contrib.auth import get_user_model
from django.db import transaction
from django.urls import reverse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from annotations.serializers import AnnotationSerializer
from datasets.models import Dataset, Image
from .models import Job, Task


class TaskCreateSerializer(serializers.ModelSerializer):

    dataset_id = serializers.PrimaryKeyRelatedField(
        source="dataset",
        queryset=Dataset.objects.all(),
    )

    class Meta:
        model = Task
        fields = [
            "id",
            "dataset_id",
            "name",
            "status",
            "created_at",
        ]

        read_only_fields = [
            "id",
            "status",
            "created_at",
        ]

    def validate_name(self, value):

        value = value.strip()

        if not value:
            raise serializers.ValidationError(
                "Task name cannot be empty."
            )

        return value

    def validate_dataset_id(self, dataset):

        user = self.context["request"].user

        if dataset.created_by_id != user.pk:
            raise serializers.ValidationError(
                "Invalid dataset."
            )

        return dataset


class TaskReadSerializer(serializers.ModelSerializer):

    image_count = serializers.IntegerField(
        source="images.count",
        read_only=True,
    )

    class Meta:
        model = Task

        fields = [
            "id",
            "dataset_id",
            "name",
            "status",
            "image_count",
            "created_at",
            "updated_at",
        ]


class ImageUploadSerializer(serializers.Serializer):
    files = serializers.ListField(
        child=serializers.ImageField(),
        allow_empty=False,
    )


class ImageReadSerializer(serializers.ModelSerializer):

    filename = serializers.CharField(
        source="original_filename",
        read_only=True,
    )

    file_url = serializers.SerializerMethodField()

    class Meta:
        model = Image

        fields = [
            "id",
            "filename",
            "width",
            "height",
            "ordinal",
            "size",
            "checksum",
            "file_url",
        ]

    @extend_schema_field(OpenApiTypes.URI)
    def get_file_url(self, image) -> str:

        url = reverse(
            "task-image-file",
            kwargs={"image_id": image.pk},
        )

        request = self.context.get("request")

        return (
            request.build_absolute_uri(url)
            if request
            else url
        )

class TaskImageFrameResponseSerializer(serializers.Serializer):
    task_id = serializers.UUIDField()
    ordinal = serializers.IntegerField()
    total_images = serializers.IntegerField()
    previous_ordinal = serializers.IntegerField(allow_null=True)
    next_ordinal = serializers.IntegerField(allow_null=True)
    image = ImageReadSerializer()
    annotations = AnnotationSerializer(many=True)


class ImageUploadResponseSerializer(serializers.Serializer):
    images = ImageReadSerializer(many=True)
    task_status = serializers.ChoiceField(choices=Task.Status.choices)



class JobCreateSerializer(serializers.Serializer):

    image_ids = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=Image.objects.all(),
        source="images",
        write_only=True,
    )

    assignee_id = serializers.PrimaryKeyRelatedField(
        queryset=get_user_model().objects.filter(
            is_active=True,
        ),
        source="assignee",
        allow_null=True,
        required=False,
    )

    def validate_image_ids(self, images):

        task = self.context["task"]

        if not images:
            raise serializers.ValidationError(
                "Select at least one image for the job."
            )

        if any(
            image.task_id != task.pk
            for image in images
        ):
            raise serializers.ValidationError(
                "Every selected image must belong to this task."
            )

        if len({image.pk for image in images}) != len(images):
            raise serializers.ValidationError(
                "An image may only appear once in a job."
            )

        if any(
            image.job_id is not None
            for image in images
        ):
            raise serializers.ValidationError(
                "Some images are already assigned to another job."
            )

        return images

    def create(self, validated_data):

        images = validated_data.pop("images")
        task = self.context["task"]
        image_ids = [image.pk for image in images]

        with transaction.atomic():

            task = Task.objects.select_for_update().get(
                pk=task.pk,
            )

            available_images = Image.objects.filter(
                pk__in=image_ids,
                task=task,
                job__isnull=True,
            )

            if available_images.count() != len(image_ids):
                raise serializers.ValidationError({
                    "image_ids": [
                        "Some images are no longer available."
                    ]
                })

            job = Job.objects.create(
                task=task,
                **validated_data,
            )

            updated = available_images.update(job=job)

            if updated != len(image_ids):
                raise serializers.ValidationError({
                    "image_ids": [
                        "Could not assign all selected images."
                    ]
                })

        return job


class JobReadSerializer(serializers.ModelSerializer):
    image_count = serializers.IntegerField(source="images.count", read_only=True)
    assignee_email = serializers.SerializerMethodField()
    first_image = serializers.SerializerMethodField()

    class Meta:
        model = Job
        fields = [
            "id",
            "task_id",
            "assignee_id",
            "assignee_email",
            "state",
            "image_count",
            "first_image",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_assignee_email(self, job) -> str | None:
        return job.assignee.email if job.assignee else None

    @extend_schema_field(ImageReadSerializer(allow_null=True))
    def get_first_image(self, job):
        image = job.images.order_by("ordinal").first()
        if image is None:
            return None
        return ImageReadSerializer(image, context=self.context).data


class JobAnnotationsResponseSerializer(serializers.Serializer):
    job_id = serializers.UUIDField()
    annotations = AnnotationSerializer(many=True)


class JobImageFrameResponseSerializer(
    TaskImageFrameResponseSerializer
):

    job_id = serializers.UUIDField()