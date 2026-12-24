from django.urls import path
from . import views

urlpatterns = [
    # --- PANTALLAS PRINCIPALES ---
    path('mesas/', views.seleccion_mesas_view, name='seleccion_mesas'),
    path('mesa/<str:punto>/<str:numero>/', views.abrir_mesa_view, name='abrir_mesa'),
    path('comanda/<str:punto>/<str:numero>/<str:folio>/', views.comanda_view, name='comanda'),
    
    # --- ENDPOINTS AJAX (Carga de Menú) ---
    path('api/grupos/<str:punto>/<str:clase>/', views.api_get_grupos, name='api_grupos'),
    path('api/productos/<str:punto>/<str:clase>/<str:grupo>/', views.api_get_productos, name='api_productos'),
    
    # --- ENDPOINTS AJAX (Acciones del Ticket/Comanda) ---
    path('api/ticket/agregar/', views.api_agregar_ticket, name='api_agregar_ticket'),
    path('api/ticket/borrar/', views.api_borrar_ticket, name='api_borrar_ticket'),
    path('api/ticket/comandar/', views.api_comandar_ticket, name='api_comandar_ticket'),
    path('api/ticket/anular/', views.api_anular_ticket, name='api_anular_ticket'),
    path('api/ticket/cuenta_extra/', views.api_crear_cuenta, name='api_crear_cuenta'),
    path('api/ticket/mover/', views.api_mover_producto, name='api_mover_producto'),
    path('api/variedades/<str:clase>/<str:grupo>/<str:producto>/', views.api_get_variedades, name='api_variedades'),
    path('api/menu/opciones/<str:clase>/<str:grupo>/<str:producto>/', views.api_opciones_menu, name='api_opciones_menu'),
    path('api/ticket/agregar_opciones_menu/', views.api_agregar_opciones_menu, name='api_agregar_opciones_menu'),
    path('api/productos/buscar/', views.api_buscar_productos, name='api_buscar_productos'),
    path('api/ticket/cubiertos/', views.api_actualizar_cubiertos, name='api_actualizar_cubiertos'),
    path('api/ticket/nota/', views.api_actualizar_nota, name='api_actualizar_nota'),
    
    # --- ENDPOINTS AJAX (Control de Mesas) ---
    path('api/mesa/verificar/<str:punto>/<str:numero>/', views.api_verificar_mesa_vacia, name='api_verificar_mesa_vacia'),
    path('api/mesa/retomar/', views.api_retomar_mesa, name='api_retomar_mesa'),
    path('api/mesa/heartbeat/', views.api_heartbeat_mesa, name='api_heartbeat_mesa'),
    path('api/mesa/cerrar/', views.api_cerrar_mesa, name='api_cerrar_mesa'),
    path('api/mesa/anular/', views.api_anular_mesa, name='api_anular_mesa'),
    path('api/mesas/<str:punto>/', views.api_get_mesas_punto, name='api_get_mesas_punto'),
]