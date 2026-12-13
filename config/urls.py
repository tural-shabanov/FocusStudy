from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path('admin/', admin.site.urls),
    path('accounts/', include('accounts.urls')),
    path('api/', include('planner.api_urls')),
    path('', include('planner.urls')),
]

handler403 = 'planner.errors.forbidden'
handler404 = 'planner.errors.not_found'
