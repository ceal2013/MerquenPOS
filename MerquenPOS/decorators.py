import ipaddress
import secrets
from functools import wraps
from django.shortcuts import redirect
from django.contrib import messages


def _detectar_so_web(request):
    """Detecta código de 3 letras del SO a partir del User-Agent."""
    if request is None or not hasattr(request, 'META'):
        return 'DEV'
    ua = str(request.META.get('HTTP_USER_AGENT') or '').lower()
    if 'android' in ua:
        return 'AND'
    if any(tok in ua for tok in ('iphone', 'ipad', 'ipod')):
        return 'IOS'
    if 'windows' in ua:
        return 'WIN'
    if 'macintosh' in ua or 'mac os' in ua:
        return 'MAC'
    if 'linux' in ua:
        return 'LNX'
    return 'DEV'


def _detectar_ip_corta(request):
    """Obtiene el último octeto IPv4 del cliente, 'V6' para IPv6 o '0' si no es válida."""
    if request is None or not hasattr(request, 'META'):
        return '0'
    xff = request.META.get('HTTP_X_FORWARDED_FOR')
    ip_raw = xff.split(',')[0].strip() if xff else str(request.META.get('REMOTE_ADDR') or '').strip()
    if not ip_raw:
        return '0'
    try:
        ip_obj = ipaddress.ip_address(ip_raw)
    except ValueError:
        return '0'
    if isinstance(ip_obj, ipaddress.IPv4Address):
        return str(ip_obj).split('.')[-1]
    if ip_obj.ipv4_mapped:
        return str(ip_obj.ipv4_mapped).split('.')[-1]
    return 'V6'


def generar_web_pc_id(request=None):
    """Genera un identificador único `WEB_<SO>_<IP>_<HEX4>` (<= 20 chars, [A-Z0-9_])."""
    so = _detectar_so_web(request)
    ip_tag = _detectar_ip_corta(request)
    sufijo = secrets.token_hex(2).upper()
    return f"WEB_{so}_{ip_tag}_{sufijo}"[:20]


def obtener_web_pc_id(request):
    """Obtiene o genera `request.session['web_pc_id']` para bloquear mesas en ControlMesas."""
    actual = request.session.get('web_pc_id')
    if isinstance(actual, str):
        limpio = actual.strip()
        if limpio.startswith('WEB_') and 5 <= len(limpio) <= 20:
            if limpio != actual:
                request.session['web_pc_id'] = limpio
            return limpio
    nuevo = generar_web_pc_id(request)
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