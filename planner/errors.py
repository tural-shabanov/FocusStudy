from django.shortcuts import render


def forbidden(request, exception=None):
    return render(request, 'errors/error.html', {'code': 403, 'title': 'Нет доступа',
                                                 'text': str(exception) or 'У вас нет прав на это действие.'}, status=403)


def not_found(request, exception=None):
    return render(request, 'errors/error.html', {'code': 404, 'title': 'Не найдено',
                                                 'text': 'Такой страницы или записи нет.'}, status=404)
