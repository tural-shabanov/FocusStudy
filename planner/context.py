def unread_notifications(request):
    """Число непрочитанных уведомлений для колокольчика в шапке."""
    if not request.user.is_authenticated:
        return {}
    return {'unread_count': request.user.notifications.filter(is_read=False).count()}
