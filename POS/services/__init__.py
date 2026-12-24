"""Paquete de servicios SQL Server de MerquenPOS dividido por dominio.

Re-exporta todas las funciones públicas para mantener compatibilidad 100%
con `from POS import services` y `from . import services`.
"""

from .auth import (
    obtener_garzon_usuario,
    obtener_nombre_local,
    obtener_turno_activo,
    obtener_usuarios_activos,
    verificar_conexion_db,
    verificar_login,
)
from .catalogo import (
    _get_catalog_cache_ttl,
    buscar_productos_por_nombre,
    get_familias_punto,
    get_grupos_punto,
    get_productos_grupo,
    obtener_opciones_menu,
    obtener_precio_producto,
    obtener_variedades_producto,
)
from .comandas import (
    actualizar_nota_consumo,
    agregar_opciones_a_menu_existente,
    agregar_producto_consumo,
    borrar_producto_consumo,
    crear_cuenta_extra,
    mover_producto_cuenta,
    obtener_consumos_mesa,
    obtener_cuentas_folio,
)
from .impresion import (
    comandar_ticket,
)
from .mesas import (
    actualizar_cubiertos_cuenta,
    anular_cuenta,
    anular_mesa_completa,
    crear_nueva_cuenta,
    generar_nuevo_folio,
    getEstadoMesas,
    getPuntosVenta,
    get_punto_nombre,
    obtener_cubiertos_cuenta,
    obtener_cuenta_activa,
    obtener_detalles_cuenta,
    obtener_nombre_garzon,
    validar_acceso_folio,
    verificar_estado_ocupacion,
    verificar_tiene_consumos,
)

__all__ = [
    'actualizar_cubiertos_cuenta',
    'actualizar_nota_consumo',
    'agregar_opciones_a_menu_existente',
    'agregar_producto_consumo',
    'anular_cuenta',
    'anular_mesa_completa',
    'borrar_producto_consumo',
    'buscar_productos_por_nombre',
    'comandar_ticket',
    'crear_cuenta_extra',
    'crear_nueva_cuenta',
    'generar_nuevo_folio',
    'getEstadoMesas',
    'getPuntosVenta',
    'get_familias_punto',
    'get_grupos_punto',
    'get_productos_grupo',
    'get_punto_nombre',
    'mover_producto_cuenta',
    'obtener_consumos_mesa',
    'obtener_cubiertos_cuenta',
    'obtener_cuenta_activa',
    'obtener_cuentas_folio',
    'obtener_detalles_cuenta',
    'obtener_garzon_usuario',
    'obtener_nombre_garzon',
    'obtener_nombre_local',
    'obtener_opciones_menu',
    'obtener_precio_producto',
    'obtener_turno_activo',
    'obtener_usuarios_activos',
    'obtener_variedades_producto',
    'validar_acceso_folio',
    'verificar_conexion_db',
    'verificar_estado_ocupacion',
    'verificar_login',
    'verificar_tiene_consumos',
]
