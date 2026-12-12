from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from rest_framework import serializers

from .models import (
    AuditLog,
    Comment,
    Document,
    DocumentVersion,
    Tag,
    Workspace,
    WorkspaceMember,
)
from .permissions import maybe_simulate_failure

User = get_user_model()


# --------------------------------------------------------------------- users
class UserSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=8)

    class Meta:
        model = User
        fields = ["id", "username", "email", "first_name", "last_name", "password", "date_joined"]
        read_only_fields = ["id", "date_joined"]

    def validate_email(self, value):  # custom validation #1
        value = value.strip().lower()
        qs = User.objects.filter(email__iexact=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return value

    def validate_password(self, value):
        validate_password(value)
        return value

    def create(self, validated_data):
        return User.objects.create_user(**validated_data)

    def update(self, instance, validated_data):
        password = validated_data.pop("password", None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        if password:
            instance.set_password(password)
        instance.save()
        return instance


# ---------------------------------------------------------------- workspaces
class WorkspaceSerializer(serializers.ModelSerializer):
    member_count = serializers.SerializerMethodField()  # SerializerMethodField #1
    owner = serializers.PrimaryKeyRelatedField(read_only=True)

    class Meta:
        model = Workspace
        fields = ["id", "name", "description", "owner", "is_active", "member_count", "created_at"]
        read_only_fields = ["id", "owner", "created_at"]

    def get_member_count(self, obj):
        # Use the annotation from the viewset when present (avoids N+1 queries).
        annotated = getattr(obj, "annotated_member_count", None)
        return annotated if annotated is not None else obj.members.count()

    def validate_name(self, value):  # custom validation #2
        value = value.strip()
        if len(value) < 3:
            raise serializers.ValidationError("Workspace name must be at least 3 characters.")
        request = self.context.get("request")
        if request:
            qs = Workspace.objects.filter(owner=request.user, name__iexact=value)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError("You already own a workspace with this name.")
        return value


class WorkspaceMemberSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)

    class Meta:
        model = WorkspaceMember
        fields = ["id", "workspace", "user", "username", "role", "joined_at"]
        read_only_fields = fields


class AddMemberSerializer(serializers.Serializer):
    user = serializers.UUIDField()
    role = serializers.ChoiceField(
        choices=WorkspaceMember.Role.choices, default=WorkspaceMember.Role.VIEWER
    )


# ----------------------------------------------------------------- documents
class DocumentSerializer(serializers.ModelSerializer):
    tag_names = serializers.SerializerMethodField()  # SerializerMethodField #2
    version_count = serializers.SerializerMethodField()  # SerializerMethodField #3
    created_by = serializers.PrimaryKeyRelatedField(read_only=True)

    class Meta:
        model = Document
        fields = [
            "id", "workspace", "title", "content", "status", "created_by",
            "tag_names", "version_count", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "created_by", "created_at", "updated_at"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance is not None and not isinstance(self.instance, (list, tuple)):
            # A document can't be moved between workspaces after creation.
            self.fields["workspace"].read_only = True
            self.fields["workspace"].required = False

    def get_tag_names(self, obj):
        return [t.name for t in obj.tags.all()]  # uses prefetch_related cache

    def get_version_count(self, obj):
        annotated = getattr(obj, "annotated_version_count", None)
        return annotated if annotated is not None else obj.versions.count()

    def validate_title(self, value):
        value = value.strip()
        if len(value) < 3:
            raise serializers.ValidationError("Title must be at least 3 characters.")
        return value

    def validate_workspace(self, value):
        if not value.is_active:
            raise serializers.ValidationError("This workspace is inactive.")
        return value

    def _snapshot(self, document, user):
        """Create the next DocumentVersion. Must be called inside an atomic block."""
        return DocumentVersion.objects.create(
            document=document,
            version_number=document.versions.count() + 1,
            title=document.title,
            content=document.content,
            created_by=user,
        )

    def create(self, validated_data):
        request = self.context["request"]
        with transaction.atomic():
            document = Document(created_by=request.user, **validated_data)
            document._actor = request.user
            document.save()  # post_save signal writes the AuditLog in this transaction
            self._snapshot(document, request.user)
            maybe_simulate_failure(request)
        return document

    def update(self, instance, validated_data):
        request = self.context["request"]
        with transaction.atomic():
            for attr, value in validated_data.items():
                setattr(instance, attr, value)
            instance._actor = request.user
            instance.save()
            self._snapshot(instance, request.user)
            maybe_simulate_failure(request)
        instance.annotated_version_count = None  # annotation is stale after the new version
        return instance


class DocumentVersionSerializer(serializers.ModelSerializer):
    created_by_username = serializers.CharField(source="created_by.username", read_only=True)

    class Meta:
        model = DocumentVersion
        fields = ["id", "version_number", "title", "content", "created_by_username", "created_at"]


class TagNamesSerializer(serializers.Serializer):
    tags = serializers.ListField(
        child=serializers.CharField(max_length=50), allow_empty=False, max_length=10
    )

    def validate_tags(self, value):
        cleaned = sorted({t.strip().lower() for t in value if t.strip()})
        if not cleaned:
            raise serializers.ValidationError("Provide at least one non-empty tag.")
        return cleaned


# ------------------------------------------------------------------ comments
class CommentSerializer(serializers.ModelSerializer):
    author_username = serializers.CharField(source="author.username", read_only=True)
    reply_count = serializers.SerializerMethodField()

    class Meta:
        model = Comment
        fields = [
            "id", "document", "author", "author_username", "content",
            "parent", "reply_count", "created_at",
        ]
        read_only_fields = ["id", "author", "created_at"]

    def get_reply_count(self, obj):
        annotated = getattr(obj, "annotated_reply_count", None)
        return annotated if annotated is not None else obj.replies.count()

    def validate_content(self, value):
        if not value.strip():
            raise serializers.ValidationError("Comment cannot be empty.")
        return value.strip()

    def validate(self, attrs):
        parent = attrs.get("parent")
        document = attrs.get("document") or (self.instance.document if self.instance else None)
        if parent and document and parent.document_id != document.pk:
            raise serializers.ValidationError(
                {"parent": "The parent comment belongs to a different document."}
            )
        return attrs


# ---------------------------------------------------------------- tags / logs
class TagSerializer(serializers.ModelSerializer):
    document_count = serializers.SerializerMethodField()

    class Meta:
        model = Tag
        fields = ["id", "name", "document_count"]
        read_only_fields = ["id"]

    def get_document_count(self, obj):
        return getattr(obj, "annotated_document_count", None)

    def validate_name(self, value):
        value = value.strip().lower()
        qs = Tag.objects.filter(name=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("This tag already exists.")
        return value


class AuditLogSerializer(serializers.ModelSerializer):
    actor_username = serializers.CharField(source="actor.username", read_only=True)

    class Meta:
        model = AuditLog
        fields = [
            "id", "actor", "actor_username", "action", "model_name",
            "object_id", "workspace", "details", "created_at",
        ]
