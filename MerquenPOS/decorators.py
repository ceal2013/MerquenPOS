import secrets
from functools import wraps
from django.shortcuts import redirect
from django.contrib import messages


def generar_web_pc_id():
    """Genera un identificador único de estación web con prefijo WEB_ (16 <= 20 chars)."""
    return f"WEB_{secrets.token_hex(6).upper()}"


def obtener_web_pc_id(request):
    """Obtiene o genera `request.session['web_pc_id']` para bloquear mesas en ControlMesas."""
    actual = request.session.get('web_pc_id')
    if isinstance(actual, str):
        limpio = actual.strip()
        if limpio.startswith('WEB_') and 5 <= len(limpio) <= 20:
            if limpio != actual:
                request.session['web_pc_id'] = limpio
            return limpio
    nuevo = generar_web_pc_id()
    request.session['web_pc_id'] = nuevo
    return nuevo


def custom_login_required(view_func):
    """
    Verifica la existencia de 'usuario_activo' en la sesión.
    Si no existe, redirige al login con un mensaje de error.
    """
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if 'usuario_activo' not in request.session:
            messages.error(request, "Debe iniciar sesión para acceder a esta sección.")
            return redirect('login')
        obtener_web_pc_id(request)
        return view_func(request, *args, **kwargs)
    return _wrapped_view