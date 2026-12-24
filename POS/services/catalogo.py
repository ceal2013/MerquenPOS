"""Servicios de catálogo de menú, tarifas, variedades y caché en memoria."""

from django.conf import settings
from django.core.cache import cache
from django.db import connection


def _get_catalog_cache_ttl():
    """Retorna el TTL en segundos para el caché de catálogo (0 desactiva el caché)."""
    try:
        return max(0, int(getattr(settings, 'CATALOG_CACHE_TTL', 120)))
    except (ValueError, TypeError):
        return 0


def get_familias_punto(punto):
    """Obtiene las familias de productos disponibles para un punto de venta.

    Consulta las tablas `Familias` y `GrupoPuntos` para retornar solo
    aquellas familias de productos que están explícitamente habilitadas
    para el punto de venta especificado.

    Args:
        punto (str): El código del punto de venta.

    Returns:
        list[dict]: Una lista de diccionarios, cada uno representando una
                    familia con su 'clase' (código) y 'nombre'.
    """
    ttl = _get_catalog_cache_ttl()
    cache_key = f"pos:catalog:familias:{str(punto).strip()}"
    if ttl > 0:
        cached = cache.get(cache_key)
        if cached is not None:
            return cached

    with connection.cursor() as cursor:
        sql = """
            SELECT DISTINCT f.Clase, f.NClase
            FROM Familias f
            JOIN GrupoPuntos gp ON f.Clase = gp.Clase
            WHERE gp.Punto = %s
            ORDER BY f.NClase
        """
        cursor.execute(sql, [punto])
        resultado = [{'clase': f[0], 'nombre': f[1].strip()} for f in cursor.fetchall()]

    if ttl > 0:
        cache.set(cache_key, resultado, ttl)
    return resultado


def get_grupos_punto(punto, clase):
    """Obtiene los grupos de productos vigentes para una familia y punto de venta.

    Consulta las tablas `Grupos` y `GrupoPuntos` para retornar los grupos
    que pertenecen a una familia, están habilitados para un punto de venta
    y se encuentran vigentes (`Vigente = 'S'`).

    Args:
        punto (str): El código del punto de venta.
        clase (str): El código de la familia de productos.

    Returns:
        list[dict]: Una lista de diccionarios, cada uno representando un
                    grupo con su 'grupo' (código) y 'nombre'.
    """
    ttl = _get_catalog_cache_ttl()
    cache_key = f"pos:catalog:grupos:{str(punto).strip()}:{str(clase).strip()}"
    if ttl > 0:
        cached = cache.get(cache_key)
        if cached is not None:
            return cached

    with connection.cursor() as cursor:
        sql = """
            SELECT g.Grupo, g.NGrupo
            FROM Grupos g
            JOIN GrupoPuntos gp ON g.Grupo = gp.Grupo AND g.Clase = gp.Clase
            WHERE gp.Punto = %s AND g.Clase = %s AND g.Vigente = 'S'
            ORDER BY g.NGrupo
        """
        cursor.execute(sql, [punto, clase])
        resultado = [{'grupo': f[0], 'nombre': f[1].strip()} for f in cursor.fetchall()]

    if ttl > 0:
        cache.set(cache_key, resultado, ttl)
    return resultado


def get_productos_grupo(punto, clase, grupo):
    """Obtiene los productos de un grupo con precios específicos del punto de venta.

    Consulta la tabla `Productos` y la une con `Tarifas` para obtener el
    precio correcto. Si existe una tarifa específica para el punto de venta,
    se usa ese precio; de lo contrario, se usa el precio base del producto.

    Args:
        punto (str): El código del punto de venta para buscar tarifas.
        clase (str): El código de la familia del producto.
        grupo (str): El código del grupo del producto.

    Returns:
        list[dict]: Una lista de diccionarios, cada uno representando un
                    producto con 'codigo', 'nombre', 'precio' y 'es_menu'.
    """
    ttl = _get_catalog_cache_ttl()
    cache_key = f"pos:catalog:productos:{str(punto).strip()}:{str(clase).strip()}:{str(grupo).strip()}"
    if ttl > 0:
        cached = cache.get(cache_key)
        if cached is not None:
            return cached

    with connection.cursor() as cursor:
        sql = """
            SELECT 
                p.Producto, 
                p.NProducto, 
                ISNULL(t.Valor, p.Valor) AS PrecioUnitario, 
                p.Menu
            FROM Productos p
            LEFT JOIN Tarifas t 
                ON p.Producto = t.Codigo 
                AND p.Clase = t.Clase 
                AND p.Grupo = t.Grupo 
                AND t.Punto = %s
            WHERE p.Clase = %s 
              AND p.Grupo = %s 
              AND p.Baja <> 'S'
            ORDER BY p.NProducto
        """
        cursor.execute(sql, [punto, clase, grupo])
        # Se usa str().strip() en el campo 'Menu' (f[3]) para asegurar la correcta
        # detección del flag 'es_menu' ante espacios de columnas CHAR legacy.
        resultado = [{'codigo': f[0], 'nombre': f[1].strip(), 'precio': float(f[2]), 'es_menu': str(f[3]).strip() == '1'} for f in cursor.fetchall()]

    if ttl > 0:
        cache.set(cache_key, resultado, ttl)
    return resultado


def obtener_variedades_producto(clase, grupo, producto):
    """Obtiene la lista de variedades predefinidas para un producto específico."""
    ttl = _get_catalog_cache_ttl()
    cache_key = f"pos:catalog:variedades:{str(clase).strip()}:{str(grupo).strip()}:{str(producto).strip()}"
    if ttl > 0:
        cached = cache.get(cache_key)
        if cached is not None:
            return cached

    with connection.cursor() as cursor:
        sql = """
            SELECT Variedad 
            FROM Variedades 
            WHERE VClase = %s AND VGrupo = %s AND VProducto = %s
        """
        cursor.execute(sql, [clase, grupo, producto])
        # Limpiamos espacios en blanco extra que deja Visual Basic en los CHAR
        resultado = [fila[0].strip() for fila in cursor.fetchall()]

    if ttl > 0:
        cache.set(cache_key, resultado, ttl)
    return resultado


def obtener_opciones_menu(clase, grupo, producto):
    """
    Obtiene las opciones configuradas para un producto de tipo 'Menú'.

    Consulta la tabla `Menus` filtrando por los identificadores del producto padre
    (clase->familia, grupo->seccion, producto->codigo) y agrupa las opciones
    por su categoría (campo 'menu').

    Args:
        clase (str): La clase del producto menú (corresponde a 'Familia' en Menus).
        grupo (str): El grupo del producto menú (corresponde a 'Seccion' en Menus).
        producto (str): El código del producto menú (corresponde a 'Codigo' en Menus).

    Returns:
        dict: Un diccionario donde las claves son las categorías del menú
              (ej. 'Fondos') y los valores son listas de diccionarios,
              cada uno representando un producto de opción. Retorna un
              diccionario vacío si no se encuentran opciones.
    """
    ttl = _get_catalog_cache_ttl()
    cache_key = f"pos:catalog:menu_opciones:{str(clase).strip()}:{str(grupo).strip()}:{str(producto).strip()}"
    if ttl > 0:
        cached = cache.get(cache_key)
        if cached is not None:
            return cached

    categorias_menu = {
        '0': 'Aperitivos',
        '1': 'Entradas',
        '2': 'Fondos',
        '3': 'Bebidas',
        '4': 'Postres',
        '5': 'Bajativos'
    }
    
    opciones_agrupadas = {}

    with connection.cursor() as cursor:
        # Se une con Productos para obtener el precio de la opción (Valor),
        # que puede ser un costo adicional sobre el precio del menú.
        sql = """
            SELECT 
                m.Menu, p.NProducto, m.Clase, m.Grupo, m.Producto, ISNULL(p.Valor, 0)
            FROM Menus m
            LEFT JOIN Productos p ON m.Clase = p.Clase AND m.Grupo = p.Grupo AND m.Producto = p.Producto
            WHERE m.Familia = %s AND m.Seccion = %s AND m.Codigo = %s
            ORDER BY m.Menu, p.NProducto
        """
        cursor.execute(sql, [clase, grupo, producto])
        
        for fila in cursor.fetchall():
            categoria_id = str(fila[0]).strip()
            categoria_nombre = categorias_menu.get(categoria_id, f'Categoría {categoria_id}')
            
            if categoria_nombre not in opciones_agrupadas:
                opciones_agrupadas[categoria_nombre] = []
            
            opciones_agrupadas[categoria_nombre].append({
                'nproducto': fila[1].strip(),
                'clase': fila[2].strip(),
                'grupo': fila[3].strip(),
                'producto': fila[4].strip(),
                'valor': float(fila[5])
            })

    if ttl > 0:
        cache.set(cache_key, opciones_agrupadas, ttl)
    return opciones_agrupadas


def buscar_productos_por_nombre(punto, termino):
    """
    Busca productos por nombre en todo el catálogo disponible para un punto de venta.

    Consulta la tabla `Productos` y la une con `Tarifas` para obtener el
    precio correcto. La búsqueda es case-insensitive y se limita a 20 resultados
    para un rendimiento óptimo en la interfaz.

    Args:
        punto (str): El código del punto de venta para buscar tarifas.
        termino (str): El texto a buscar dentro del nombre del producto.

    Returns:
        list[dict]: Una lista de diccionarios, cada uno representando un
                    producto con 'codigo', 'nombre', 'precio', 'es_menu', 'clase', 'grupo'.
    """
    with connection.cursor() as cursor:
        # Usamos TOP 20 para limitar los resultados y mantener la respuesta rápida.
        # El JOIN con GrupoPuntos asegura que solo se muestren productos habilitados
        # para el punto de venta actual.
        sql = """
            SELECT TOP 20
                p.Producto, p.NProducto, ISNULL(t.Valor, p.Valor) AS PrecioUnitario, 
                p.Menu, p.Clase, p.Grupo
            FROM Productos p
            JOIN GrupoPuntos gp ON p.Clase = gp.Clase AND p.Grupo = gp.Grupo
            LEFT JOIN Tarifas t 
                ON p.Producto = t.Codigo AND p.Clase = t.Clase AND p.Grupo = t.Grupo AND t.Punto = %s
            WHERE gp.Punto = %s
              AND p.NProducto LIKE %s
              AND p.Baja <> 'S'
            ORDER BY p.NProducto
        """
        termino_busqueda = f"%{termino}%"
        cursor.execute(sql, [punto, punto, termino_busqueda])
        
        return [{
            'codigo': f[0], 'nombre': f[1].strip(), 'precio': float(f[2]), 
            'es_menu': str(f[3]).strip() == '1', 'clase': f[4].strip(), 'grupo': f[5].strip()
        } for f in cursor.fetchall()]


def obtener_precio_producto(punto, clase, grupo, producto):
    """Obtiene desde la base de datos el precio oficial de un producto para un punto de venta."""
    with connection.cursor() as cursor:
        sql = """
            SELECT ISNULL(t.Valor, p.Valor) AS PrecioUnitario
            FROM Productos p
            LEFT JOIN Tarifas t 
                ON p.Producto = t.Codigo 
                AND p.Clase = t.Clase 
                AND p.Grupo = t.Grupo 
                AND t.Punto = %s
            WHERE p.Clase = %s 
              AND p.Grupo = %s 
              AND p.Producto = %s 
              AND p.Baja <> 'S'
        """
        cursor.execute(sql, [punto, clase, grupo, producto])
        fila = cursor.fetchone()
        if not fila or fila[0] is None:
            raise ValueError("El producto seleccionado no existe o no está disponible.")
        return float(fila[0])
