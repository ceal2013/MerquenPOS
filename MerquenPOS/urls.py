from django.templatetags.static import static
from django.urls import path, include
from django.views.generic.base import RedirectView
from MerquenPOS import views as global_views

urlpatterns = [
    # Panel de administración de Django deshabilitado por seguridad (no se utilizan modelos ORM)
    # path('admin/', admin.site.urls),
    
    # Ruta principal para la pantalla de inicio de sesión
    path('', global_views.login_global_view, name='login'),
    
    # Ruta para ejecutar la función de cierre de sesión
    path('logout/', global_views.logout_global, name='logout'),
    
    # Diagnóstico liviano para monitoreo (sin login)
    path('health/', global_views.health_view, name='health'),

    # Redirección de favicon raíz al ícono estático local
    path('favicon.ico', RedirectView.as_view(url=static('merquenpos.ico'), permanent=True), name='favicon'),
    
    # Inclusión de las rutas específicas del módulo de mesas y pedidos
    path('pos/', include('POS.urls')),
]