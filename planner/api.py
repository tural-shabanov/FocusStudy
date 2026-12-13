"""REST API: /api/... Доступ по сессии (браузер) или по токену (мобильное приложение)."""
from django.utils import timezone
from rest_framework import mixins, permissions, status, viewsets
from rest_framework.decorators import action, api_view
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from . import access, services
from .models import Completion
from .serializers import (CommentSerializer, CompletionSerializer, DeadlineSerializer, NotificationSerializer,
                          PersonalTaskSerializer, SubjectSerializer)


class DeadlinePermission(permissions.BasePermission):
    """Читать могут все участники группы, менять: староста группы или преподаватель предмета."""

    def has_permission(self, request, view):
        if request.method == 'POST' and view.action == 'create':
            return request.user.profile.can_publish
        return True

    def has_object_permission(self, request, view, obj):
        if request.method in permissions.SAFE_METHODS or view.action in ('done', 'comments'):
            return True
        return access.can_edit_deadline(request.user, obj)


class DeadlineViewSet(viewsets.ModelViewSet):
    serializer_class = DeadlineSerializer
    permission_classes = [permissions.IsAuthenticated, DeadlinePermission]

    def perform_create(self, serializer):
        deadline = serializer.save()
        services.on_deadline_created(deadline, self.request.user)

    def perform_update(self, serializer):
        old_due, old_title = serializer.instance.due_at, serializer.instance.title
        deadline = serializer.save()
        services.on_deadline_changed(deadline, old_due, old_title, self.request.user)

    def perform_destroy(self, instance):
        group, title = instance.group, instance.title
        for a in instance.attachments.all():
            a.delete()
        instance.delete()
        services.on_deadline_deleted(group, title, self.request.user)

    @action(detail=True, methods=['get', 'post'])
    def comments(self, request, pk=None):
        """GET: вопросы к дедлайну, POST: задать вопрос."""
        deadline = self.get_object()
        if request.method == 'GET':
            return Response(CommentSerializer(deadline.comments.select_related('author'), many=True).data)
        ser = CommentSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        comment = ser.save(deadline=deadline, author=request.user)
        services.on_comment(comment)
        return Response(CommentSerializer(comment).data, status=status.HTTP_201_CREATED)

    def get_queryset(self):
        qs = access.visible_deadlines(self.request.user).prefetch_related('completions', 'attachments')
        qs = access.search(qs, self.request.query_params.get('q', '').strip())
        if subject := self.request.query_params.get('subject'):
            qs = qs.filter(subject_id=subject)
        if self.request.query_params.get('upcoming') == '1':
            qs = qs.filter(due_at__gte=timezone.now())
        return qs

    @action(detail=True, methods=['post', 'delete'])
    def done(self, request, pk=None):
        """POST: отметить сдачу, DELETE: снять отметку."""
        deadline = self.get_object()
        if not access.can_mark_done(request.user, deadline):
            raise PermissionDenied('Отмечать сдачу могут только студенты этой группы.')
        if request.method == 'DELETE':
            Completion.objects.filter(deadline=deadline, student=request.user).delete()
            return Response(status=status.HTTP_204_NO_CONTENT)
        completion, created = Completion.objects.get_or_create(deadline=deadline, student=request.user)
        return Response(CompletionSerializer(completion).data,
                        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class PersonalTaskViewSet(viewsets.ModelViewSet):
    serializer_class = PersonalTaskSerializer

    def get_queryset(self):
        return access.own_tasks(self.request.user)

    def perform_create(self, serializer):
        serializer.save(owner=self.request.user)


class SubjectViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = SubjectSerializer

    def get_queryset(self):
        return access.group_subjects(self.request.user)


@api_view(['GET'])
def me(request):
    p = request.user.profile
    return Response({
        'id': request.user.id,
        'username': request.user.username,
        'full_name': request.user.get_full_name(),
        'role': p.role,
        'group': p.group.name if p.group else None,
        'can_publish': p.can_publish,
    })


class NotificationViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    serializer_class = NotificationSerializer

    def get_queryset(self):
        qs = self.request.user.notifications.all()
        if self.request.query_params.get('unread') == '1':
            qs = qs.filter(is_read=False)
        return qs

    @action(detail=False, methods=['post'], url_path='read-all')
    def read_all(self, request):
        updated = request.user.notifications.filter(is_read=False).update(is_read=True)
        return Response({'marked': updated})
