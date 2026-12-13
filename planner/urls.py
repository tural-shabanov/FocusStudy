from django.urls import path
from django.views.generic import RedirectView

from . import views, views_extra as extra, views_groups as groups

app_name = 'planner'

urlpatterns = [
    path('', views.dashboard, name='dashboard'),
    path('deadlines/', views.deadline_list, name='deadline_list'),
    path('deadlines/new/', views.deadline_create, name='deadline_create'),
    path('deadlines/<int:pk>/', views.deadline_detail, name='deadline_detail'),
    path('deadlines/<int:pk>/edit/', views.deadline_update, name='deadline_update'),
    path('deadlines/<int:pk>/delete/', views.deadline_delete, name='deadline_delete'),
    path('deadlines/<int:pk>/toggle/', views.deadline_toggle, name='deadline_toggle'),
    path('deadlines/<int:pk>/files/', extra.attachment_upload, name='attachment_upload'),
    path('deadlines/<int:pk>/comments/', extra.comment_add, name='comment_add'),
    path('files/<int:pk>/', extra.attachment_download, name='attachment_download'),
    path('files/<int:pk>/delete/', extra.attachment_delete, name='attachment_delete'),
    path('comments/<int:pk>/delete/', extra.comment_delete, name='comment_delete'),
    path('group/', groups.group_home, name='group'),
    path('group/connect/', groups.group_connect, name='group_connect'),
    path('groups/<int:pk>/', groups.group_detail, name='group_detail'),
    path('students/<int:pk>/', groups.student_card, name='student_card'),
    path('subjects/<int:pk>/unlink/', groups.subject_unlink, name='subject_unlink'),
    path('group/new-code/', extra.group_new_code, name='group_new_code'),
    path('group/members/<int:pk>/remove/', extra.group_remove_member, name='group_remove_member'),
    path('subjects/', RedirectView.as_view(pattern_name='planner:group'), name='subject_list'),
    path('subjects/new/', extra.subject_create, name='subject_create'),
    path('subjects/<int:pk>/delete/', views.subject_delete, name='subject_delete'),
    path('notifications/', extra.notification_list, name='notification_list'),
    path('notifications/<int:pk>/', extra.notification_open, name='notification_open'),
    path('notifications/read-all/', extra.notification_read_all, name='notification_read_all'),
    path('calendar/', extra.calendar_month, name='calendar'),
    path('calendar/export.ics', extra.calendar_ics, name='calendar_ics'),
    path('calendar/feed/<uuid:token>.ics', extra.calendar_feed, name='calendar_feed'),
    path('calendar/feed/reset/', extra.calendar_feed_reset, name='calendar_feed_reset'),
    path('stats/', extra.stats, name='stats'),
    path('stats/export.xlsx', groups.stats_export, name='stats_export'),
]
