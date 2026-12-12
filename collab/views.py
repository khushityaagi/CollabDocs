from datetime import datetime, time
from django.utils import timezone
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Count, Max, Q
from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_date, parse_datetime
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAdminUser, IsAuthenticated
from rest_framework.response import Response
from rest_framework import status

from .models import (
    AuditLog,
    Comment,
    Document,
    DocumentVersion,
    Tag,
    Workspace,
    WorkspaceMember,
)
from .permissions import (
    ADMIN_ONLY,
    ANY_MEMBER,
    CAN_EDIT,
    get_role,
    maybe_simulate_failure,
    member_workspace_ids,
    require_role,
)
from .serializers import (
    AddMemberSerializer,
    AuditLogSerializer,
    CommentSerializer,
    DocumentSerializer,
    DocumentVersionSerializer,
    TagNamesSerializer,
    TagSerializer,
    UserSerializer,
    WorkspaceMemberSerializer,
    WorkspaceSerializer,
)

User = get_user_model()


# ------------------------------------------------------------------- helpers
def _parse_when(raw, name):
    value = parse_datetime(raw) or parse_date(raw)

    if value is None:
        raise ValidationError({
            name: "Use ISO format, e.g. 2026-01-31 or 2026-01-31T10:00:00Z."
        })

    if not isinstance(value, datetime):
        value = datetime.combine(value, time.min)

    if timezone.is_naive(value):
        value = timezone.make_aware(value)

    return value

def apply_date_range(qs, params, field, after_param, before_param):
    """gte / lte lookups driven by query params."""
    if params.get(after_param):
        qs = qs.filter(**{f"{field}__gte": _parse_when(params[after_param], after_param)})
    if params.get(before_param):
        qs = qs.filter(**{f"{field}__lte": _parse_when(params[before_param], before_param)})
    return qs


def csv_param(params, key):
    return [v.strip() for v in params.get(key, "").split(",") if v.strip()]


# --------------------------------------------------------------------- users
class UserViewSet(viewsets.ModelViewSet):
    queryset = User.objects.all()
    serializer_class = UserSerializer

    def get_permissions(self):
        if self.action == "create":
            return [AllowAny()]  # registration
        return [IsAuthenticated()]

    def get_queryset(self):
        qs = User.objects.all().order_by("username")
        search = self.request.query_params.get("search")
        if search:
            qs = qs.filter(Q(username__icontains=search) | Q(email__icontains=search))
        return qs

    def get_object(self):
        obj = super().get_object()
        if self.action in ("update", "partial_update", "destroy") and obj != self.request.user:
            raise PermissionDenied("You can only modify your own account.")
        return obj


# ---------------------------------------------------------------- workspaces
class WorkspaceViewSet(viewsets.ModelViewSet):
    queryset = Workspace.objects.all()
    serializer_class = WorkspaceSerializer

    def get_queryset(self):
        params = self.request.query_params
        qs = (
            Workspace.objects.filter(id__in=member_workspace_ids(self.request.user))
            .select_related("owner")
            .annotate(annotated_member_count=Count("members", distinct=True))
        )
        if params.get("is_active") in ("true", "false"):
            qs = qs.filter(is_active=params["is_active"] == "true")
        if params.get("search"):
            qs = qs.filter(name__icontains=params["search"])
        return apply_date_range(qs, params, "created_at", "created_after", "created_before")

    def get_object(self):
        obj = super().get_object()
        if self.action in ("update", "partial_update", "destroy"):
            require_role(self.request.user, obj, ADMIN_ONLY)
        return obj

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        # Workspace + owner membership + audit row: all or nothing.
        with transaction.atomic():
            workspace = serializer.save(owner=request.user)
            WorkspaceMember.objects.create(
                workspace=workspace, user=request.user, role=WorkspaceMember.Role.ADMIN
            )
            AuditLog.objects.create(
                actor=request.user,
                action=AuditLog.Action.CREATED,
                model_name="Workspace",
                object_id=workspace.pk,
                workspace=workspace,
                details={"name": workspace.name},
            )
            maybe_simulate_failure(request)
        return Response(self.get_serializer(workspace).data, status=status.HTTP_201_CREATED)

    def perform_update(self, serializer):
        with transaction.atomic():
            workspace = serializer.save()
            AuditLog.objects.create(
                actor=self.request.user,
                action=AuditLog.Action.UPDATED,
                model_name="Workspace",
                object_id=workspace.pk,
                workspace=workspace,
                details={"name": workspace.name, "is_active": workspace.is_active},
            )

    def destroy(self, request, *args, **kwargs):
        """Soft delete: flips is_active to False."""
        workspace = self.get_object()
        with transaction.atomic():
            workspace.is_active = False
            workspace.save(update_fields=["is_active", "updated_at"])
            AuditLog.objects.create(
                actor=request.user,
                action=AuditLog.Action.DELETED,
                model_name="Workspace",
                object_id=workspace.pk,
                workspace=workspace,
                details={"soft_delete": True},
            )
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["get", "post"], url_path="members")
    def members(self, request, pk=None):
        workspace = self.get_object()

        if request.method == "GET":
            members = (
                WorkspaceMember.objects.filter(workspace=workspace)
                .select_related("user", "workspace")
                .order_by("joined_at")
            )
            return Response(WorkspaceMemberSerializer(members, many=True).data)

        require_role(request.user, workspace, ADMIN_ONLY)
        body = AddMemberSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        try:
            user = User.objects.get(pk=body.validated_data["user"])
        except User.DoesNotExist:
            return Response(
                {"error": "User not found.", "details": {"user": "No user with this id."},
                 "status_code": 404},
                status=status.HTTP_404_NOT_FOUND,
            )
        try:
            with transaction.atomic():
                member = WorkspaceMember.objects.create(
                    workspace=workspace, user=user, role=body.validated_data["role"]
                )
                AuditLog.objects.create(
                    actor=request.user,
                    action=AuditLog.Action.MEMBER_ADDED,
                    model_name="WorkspaceMember",
                    object_id=member.pk,
                    workspace=workspace,
                    details={"user": str(user.pk), "role": member.role},
                )
        except IntegrityError:
            return Response(
                {"error": "This user is already a member of the workspace.",
                 "details": {"user": str(user.pk)}, "status_code": 409},
                status=status.HTTP_409_CONFLICT,
            )
        member = WorkspaceMember.objects.select_related("user", "workspace").get(pk=member.pk)
        return Response(WorkspaceMemberSerializer(member).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["get"])
    def stats(self, request, pk=None):
        workspace = self.get_object()
        docs = Document.objects.filter(workspace=workspace)

        doc_totals = docs.aggregate(
            total=Count("id"),
            drafts=Count("id", filter=Q(status=Document.Status.DRAFT)),
            published=Count("id", filter=Q(status=Document.Status.PUBLISHED)),
            archived=Count("id", filter=Q(status=Document.Status.ARCHIVED)),
        )
        members_by_role = {
            row["role"]: row["total"]
            for row in WorkspaceMember.objects.filter(workspace=workspace)
            .values("role")
            .annotate(total=Count("id"))
        }
        top_authors = list(
            docs.values("created_by__username")
            .annotate(documents=Count("id"))
            .order_by("-documents")[:5]
        )
        return Response(
            {
                "workspace": workspace.name,
                "documents": doc_totals,
                "members_by_role": members_by_role,
                "total_members": sum(members_by_role.values()),
                "total_comments": Comment.objects.filter(document__workspace=workspace).count(),
                "total_versions": DocumentVersion.objects.filter(
                    document__workspace=workspace
                ).count(),
                "top_authors": top_authors,
            }
        )


# ----------------------------------------------------------------- documents
class DocumentViewSet(viewsets.ModelViewSet):
    queryset = Document.objects.all()
    serializer_class = DocumentSerializer

    def get_queryset(self):
        params = self.request.query_params
        qs = (
            Document.objects.filter(workspace_id__in=member_workspace_ids(self.request.user))
            .select_related("workspace", "created_by")
            .prefetch_related("tags")
        )
        if params.get("workspace"):
            qs = qs.filter(workspace_id=params["workspace"])

        statuses = csv_param(params, "status")
        if statuses:
            qs = qs.filter(status__in=statuses)

        tags = csv_param(params, "tag")
        if tags:
            qs = qs.filter(tags__name__in=[t.lower() for t in tags])

        if params.get("created_by"):
            qs = qs.filter(created_by_id=params["created_by"])

        if params.get("title"):
            qs = qs.filter(title__icontains=params["title"])

        # OR search across title / content / tag name
        q = params.get("q")
        if q:
            qs = qs.filter(
                Q(title__icontains=q) | Q(content__icontains=q) | Q(tags__name__icontains=q)
            )

        qs = apply_date_range(qs, params, "created_at", "created_after", "created_before")
        qs = apply_date_range(qs, params, "updated_at", "updated_after", "updated_before")

        qs = qs.annotate(annotated_version_count=Count("versions", distinct=True))
        if tags or q:
            qs = qs.distinct()  # joins on tags can duplicate rows
        return qs.order_by("-updated_at")

    def get_object(self):
        obj = super().get_object()
        if self.action in ("update", "partial_update"):
            require_role(self.request.user, obj.workspace, CAN_EDIT)
        elif self.action == "destroy":
            require_role(self.request.user, obj.workspace, ADMIN_ONLY)
        return obj

    def perform_create(self, serializer):
        require_role(self.request.user, serializer.validated_data["workspace"], CAN_EDIT)
        serializer.save()

    def perform_destroy(self, instance):
        with transaction.atomic():
            AuditLog.objects.create(
                actor=self.request.user,
                action=AuditLog.Action.DELETED,
                model_name="Document",
                object_id=instance.pk,
                workspace=instance.workspace,
                details={"title": instance.title},
            )
            instance.delete()

    @action(detail=True, methods=["get"])
    def versions(self, request, pk=None):
        document = self.get_object()
        versions = DocumentVersion.objects.filter(document=document).select_related("created_by")
        minimum = request.query_params.get("version_number__gte")
        if minimum:
            if not minimum.isdigit():
                raise ValidationError({"version_number__gte": "Must be a positive integer."})
            versions = versions.filter(version_number__gte=int(minimum))
        return Response(DocumentVersionSerializer(versions, many=True).data)

    @action(detail=True, methods=["get"])
    def summary(self, request, pk=None):
        qs = self.get_queryset().annotate(
            version_total=Count("versions", distinct=True),
            comment_total=Count("comments", distinct=True),
            tag_total=Count("tags", distinct=True),
            commenter_total=Count("comments__author", distinct=True),
            latest_version=Max("versions__version_number"),
        )
        doc = get_object_or_404(qs, pk=pk)
        return Response(
            {
                "id": doc.pk,
                "title": doc.title,
                "status": doc.status,
                "workspace": doc.workspace.name,
                "created_by": doc.created_by.username if doc.created_by else None,
                "versions": doc.version_total,
                "latest_version_number": doc.latest_version,
                "comments": doc.comment_total,
                "unique_commenters": doc.commenter_total,
                "tags": doc.tag_total,
                "updated_at": doc.updated_at,
            }
        )

    @action(detail=True, methods=["get", "post"])
    def tags(self, request, pk=None):
        document = self.get_object()
        if request.method == "GET":
            return Response(TagSerializer(document.tags.all(), many=True).data)

        require_role(request.user, document.workspace, CAN_EDIT)
        body = TagNamesSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        with transaction.atomic():
            tags = [Tag.objects.get_or_create(name=n)[0] for n in body.validated_data["tags"]]
            document.tags.add(*tags)
        return Response(
            {"document": document.pk, "tags": sorted(t.name for t in document.tags.all())},
            status=status.HTTP_201_CREATED,
        )


# ------------------------------------------------------------------ comments
class CommentViewSet(viewsets.ModelViewSet):
    queryset = Comment.objects.all()
    serializer_class = CommentSerializer

    def get_queryset(self):
        params = self.request.query_params
        qs = (
            Comment.objects.filter(
                document__workspace_id__in=member_workspace_ids(self.request.user)
            )
            .select_related("author", "document", "parent")
            .annotate(annotated_reply_count=Count("replies", distinct=True))
            .order_by("-created_at", "-pk")
        )
        if params.get("document"):
            qs = qs.filter(document_id=params["document"])
        if params.get("author"):
            qs = qs.filter(author_id=params["author"])
        if params.get("top_level") == "true":
            qs = qs.filter(parent__isnull=True)
        if params.get("parent"):
            qs = qs.filter(parent_id=params["parent"])
        if params.get("search"):
            qs = qs.filter(content__icontains=params["search"])
        return apply_date_range(qs, params, "created_at", "created_after", "created_before")

    def get_object(self):
        obj = super().get_object()
        if self.action in ("update", "partial_update", "destroy"):
            is_author = obj.author_id == self.request.user.pk
            is_admin = get_role(self.request.user, obj.document.workspace_id) == "admin"
            if not (is_author or is_admin):
                raise PermissionDenied("Only the author or a workspace admin can change this.")
        return obj

    def perform_create(self, serializer):
        document = serializer.validated_data["document"]
        require_role(self.request.user, document.workspace, ANY_MEMBER)
        serializer.save(author=self.request.user)

    
    @action(detail=True, methods=["post"])
    def reply(self, request, pk=None):
        parent = self.get_object()

        data = request.data.copy()
        data["document"] = str(parent.document_id)
        data["parent"] = str(parent.pk)

        serializer = self.get_serializer(data=data)
        serializer.is_valid(raise_exception=True)

        self.perform_create(serializer)

        return Response(
            serializer.data,
            status=status.HTTP_201_CREATED
        )



# ---------------------------------------------------------------------- tags
class TagViewSet(viewsets.ModelViewSet):
    queryset = Tag.objects.all()
    serializer_class = TagSerializer

    def get_permissions(self):
        if self.action in ("update", "partial_update", "destroy"):
            return [IsAdminUser()]
        return [IsAuthenticated()]

    def get_queryset(self):
        visible = member_workspace_ids(self.request.user)
        qs = Tag.objects.annotate(
            annotated_document_count=Count(
                "documents", filter=Q(documents__workspace_id__in=visible), distinct=True
            )
        )
        names = csv_param(self.request.query_params, "name__in")
        if names:
            qs = qs.filter(name__in=[n.lower() for n in names])
        if self.request.query_params.get("search"):
            qs = qs.filter(name__icontains=self.request.query_params["search"])
        return qs.order_by("-annotated_document_count", "name")


# ---------------------------------------------------------------- audit logs
class AuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = AuditLog.objects.all()
    serializer_class = AuditLogSerializer

    def get_queryset(self):
        params = self.request.query_params
        user = self.request.user
        qs = AuditLog.objects.filter(
            Q(workspace_id__in=member_workspace_ids(user)) | Q(actor=user)
        ).select_related("actor", "workspace")

        if params.get("model_name"):
            qs = qs.filter(model_name__iexact=params["model_name"])
        actions = csv_param(params, "action")
        if actions:
            qs = qs.filter(action__in=actions)
        if params.get("object_id"):
            qs = qs.filter(object_id=params["object_id"])
        if params.get("actor"):
            qs = qs.filter(actor_id=params["actor"])
        if params.get("workspace"):
            qs = qs.filter(workspace_id=params["workspace"])
        return apply_date_range(qs, params, "created_at", "created_after", "created_before")
