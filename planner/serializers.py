from django.utils import timezone
from django.urls import reverse
from rest_framework import serializers

from . import access
from .models import Attachment, Comment, Completion, Deadline, Notification, PersonalTask, Subject


class SubjectSerializer(serializers.ModelSerializer):
    class Meta:
        model = Subject
        fields = ('id', 'name', 'color', 'group')
        read_only_fields = ('group',)


class DeadlineSerializer(serializers.ModelSerializer):
    subject_name = serializers.CharField(source='subject.name', read_only=True)
    is_done = serializers.SerializerMethodField()
    done_count = serializers.IntegerField(source='completions.count', read_only=True)
    attachments = serializers.SerializerMethodField()

    class Meta:
        model = Deadline
        fields = ('id', 'group', 'subject', 'subject_name', 'title', 'kind', 'description', 'due_at',
                  'priority', 'is_done', 'done_count', 'attachments', 'created_by', 'created_at')
        read_only_fields = ('group', 'created_by', 'created_at')

    def get_attachments(self, obj):
        request = self.context['request']
        return [{'id': a.id, 'name': a.original_name, 'size': a.size,
                 'url': request.build_absolute_uri(reverse('planner:attachment_download', args=[a.id]))}
                for a in obj.attachments.all()]

    def get_is_done(self, obj):
        user = self.context['request'].user
        return obj.completions.filter(student=user).exists()

    def validate_subject(self, subject):
        if not access.publishable_subjects(self.context['request'].user).filter(pk=subject.pk).exists():
            raise serializers.ValidationError('Вы не можете публиковать дедлайны по этому предмету.')
        return subject

    def validate_title(self, title):
        title = title.strip()
        if len(title) < 3:
            raise serializers.ValidationError('Название слишком короткое: минимум 3 символа.')
        return title

    def validate_due_at(self, due):
        if self.instance is None and due < timezone.now():
            raise serializers.ValidationError('Срок сдачи не может быть в прошлом.')
        return due

    def create(self, data):
        data['group'] = data['subject'].group
        data['created_by'] = self.context['request'].user
        return super().create(data)

    def update(self, instance, data):
        if 'subject' in data:
            data['group'] = data['subject'].group
        return super().update(instance, data)


class PersonalTaskSerializer(serializers.ModelSerializer):
    class Meta:
        model = PersonalTask
        fields = ('id', 'title', 'subject', 'notes', 'due_at', 'priority', 'is_done', 'created_at')
        read_only_fields = ('created_at',)

    def validate_subject(self, subject):
        if subject and not access.group_subjects(self.context['request'].user).filter(pk=subject.pk).exists():
            raise serializers.ValidationError('Можно выбрать только предмет своей группы.')
        return subject


class CompletionSerializer(serializers.ModelSerializer):
    on_time = serializers.BooleanField(read_only=True)

    class Meta:
        model = Completion
        fields = ('id', 'deadline', 'student', 'done_at', 'on_time')


class CommentSerializer(serializers.ModelSerializer):
    author_name = serializers.SerializerMethodField()

    class Meta:
        model = Comment
        fields = ('id', 'deadline', 'author', 'author_name', 'text', 'created_at')
        read_only_fields = ('deadline', 'author', 'created_at')

    def get_author_name(self, obj):
        return obj.author.get_full_name() or obj.author.username

    def validate_text(self, text):
        text = text.strip()
        if not text:
            raise serializers.ValidationError('Напишите текст вопроса.')
        return text


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ('id', 'text', 'link', 'is_read', 'created_at')
        read_only_fields = fields
