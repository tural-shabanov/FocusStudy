from django.urls import include, path
from django.views.generic import TemplateView
from rest_framework.authtoken.views import obtain_auth_token
from rest_framework.routers import DefaultRouter

from . import api

router = DefaultRouter()
router.register('deadlines', api.DeadlineViewSet, basename='deadline')
router.register('tasks', api.PersonalTaskViewSet, basename='task')
router.register('subjects', api.SubjectViewSet, basename='subject')
router.register('notifications', api.NotificationViewSet, basename='notification')

urlpatterns = [
    path('docs/', TemplateView.as_view(template_name='planner/api_docs.html'), name='api-docs'),
    path('token/', obtain_auth_token, name='api-token'),
    path('me/', api.me, name='api-me'),
    path('', include(router.urls)),
]
