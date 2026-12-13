from django.contrib import admin

from .models import Completion, Deadline, PersonalTask, StudyGroup, Subject


@admin.register(StudyGroup)
class StudyGroupAdmin(admin.ModelAdmin):
    list_display = ('name', 'join_code', 'created_at')
    search_fields = ('name',)


@admin.register(Subject)
class SubjectAdmin(admin.ModelAdmin):
    list_display = ('name', 'group', 'teacher', 'color')
    list_filter = ('group',)


@admin.register(Deadline)
class DeadlineAdmin(admin.ModelAdmin):
    list_display = ('title', 'subject', 'group', 'kind', 'due_at', 'priority', 'created_by')
    list_filter = ('group', 'kind', 'priority')
    search_fields = ('title',)
    date_hierarchy = 'due_at'


@admin.register(Completion)
class CompletionAdmin(admin.ModelAdmin):
    list_display = ('deadline', 'student', 'done_at')


@admin.register(PersonalTask)
class PersonalTaskAdmin(admin.ModelAdmin):
    list_display = ('title', 'owner', 'due_at', 'priority', 'is_done')
    list_filter = ('is_done', 'priority')
