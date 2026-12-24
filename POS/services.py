from django.conf import settings
from django.core.cache import cache
from django.db import connection, transaction
from collections import defaultdict


def _get_catalog_cache_ttl():
    """Retorna el TTL en segundos para el caché de catálogo (0 desactiva el caché)."""
    try:
        return max(0, int(getattr(settings, 'CATALOG_CACHE_TTL', 120)))
    except (ValueError, TypeError):
        return 0

# =====================================================================
# BLOQUE 1: CONFIGURACIÓN GLOBAL Y LOGIN
# Maneja el acceso al sistema y variables del entorno del local.
# =====================================================================

def obtener_nombre_local():
    """Obtiene el nombre del local desde la base de datos.

    Busca en la tabla `ValoresPOS` el nombre del cliente/restaurante.
    Utiliza `TOP 1` para asegurar que solo se retorne un resultado,
    evitando problemas con configuraciones antiguas o duplicadas.

    Returns:
        str: El nombre del local, o un mensaje de error/default si no se encuentra.
    """
    with connection.cursor() as cursor:
        try:
            cursor.execute("SELECT TOP 1 NCliente FROM ValoresPOS")
            fila = cursor.fetchone()
            if fila and fila[0]:
                return fila[0].strip()
            return "Nombre del Local no configurado"
        except Exception:
            # Si ocurre cualquier error, retorna un valor por defecto para no detener la app.
            return "Restaurante"

def obtener_usuarios_activos():
    """Obtiene una lista de usuarios activos.

    Consulta la tabla `Usuarios` para obtener los nombres de todos los usuarios
    cuyo estado es 'Vigente' ('S'). Los resultados se ordenan por nombre.

    Returns:
        list[dict]: Una lista de diccionarios, cada uno con la clave 'nombre'
                    y el nombre del usuario como valor.
    """
    with connection.cursor() as cursor:
        cursor.execute("SELECT Nombre FROM Usuarios WHERE Vigente = 'S' ORDER BY Nombre")
        usuarios = [{'nombre': fila[0]} for fila in cursor.fetchall()]
        return usuarios

def verificar_login(nombre_usuario, password):
    """Verifica las credenciales de un usuario y recupera sus datos.

    Comprueba si el nombre de usuario y la contraseña coinciden con un registro
    vigente en la tabla `Usuarios`. Si la validación es exitosa, retorna
    un diccionario con los datos y permisos del usuario.

    Args:
        nombre_usuario (str): El nombre del usuario a validar.
        password (str): La contraseña del usuario.

    Returns:
        dict | None: Un diccionario con los datos del usuario ('id', 'nombre',
                     'cargo', 'es_admin', 'es_supervisor') si las credenciales
                     son correctas, o None si la validación falla.
    """
    with connection.cursor() as cursor:
        # NOTA DE SEGURIDAD: Se comparan contraseñas en texto plano por requerimiento estricto de compatibilidad con el sistema POS de escritorio (Visual Basic).
        sql = """
            SELECT Id, Nombre, Cargo, Admin, Supervisor 
            FROM Usuarios 
            WHERE Nombre = %s AND Password = %s AND Vigente = 'S'
        """
        cursor.execute(sql, [nombre_usuario, password])
        fila = cursor.fetchone()
        
        if fila:
            return {
                'id': fila[0],
                'nombre': fila[1],
                'cargo': fila[2],
                'es_admin': fila[3],
                'es_supervisor': fila[4]
            }
        return None
    
def obtener_turno_activo():
    """Obtiene la fecha de proceso y el turno activo desde la base de datos.

    Consulta la tabla `Turno` para obtener el último turno registrado,
    ordenando por `FechaProceso` de forma descendente. Esto asegura que se
    utilice la fecha contable del sistema y no la del sistema operativo.

    Returns:
        dict: Un diccionario con 'fecha', 'turno_texto' y 'turno_bd'. En caso
              de error o si no hay turnos, retorna valores por defecto.
    """
    with connection.cursor() as cursor:
        try:
            cursor.execute("SELECT TOP 1 FechaProceso, Turno FROM Turno ORDER BY FechaProceso DESC")
            fila = cursor.fetchone()
            if fila:
                fecha = fila[0]
                numero_turno = str(fila[1]).strip()
                
                # Mapeo visual para la pantalla
                nombres_turnos = {'1': 'Desayuno', '2': 'Almuerzo', '3': 'Cena'}
                texto_turno = nombres_turnos.get(numero_turno, f"Turno {numero_turno}")
                turno_bd = numero_turno if numero_turno in ['1', '2', '3'] else '1'
                
                return {'fecha': fecha, 'turno_texto': texto_turno, 'turno_bd': turno_bd}
            return {'fecha': 'Sin Fecha', 'turno_texto': 'Sin Turno', 'turno_bd': '1'}
        except Exception:
            return {'fecha': 'Error BD', 'turno_texto': 'Error BD', 'turno_bd': '1'}


def verificar_conexion_db():
    """Healthcheck mínimo: ejecuta SELECT 1. Propaga la excepción si la BD no responde."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
        cursor.fetchone()

# =====================================================================
# BLOQUE 2: PLANO DE MESAS
# Dibuja la pantalla inicial y los estados de color de las mesas.
# =====================================================================

def getPuntosVenta():
    """Obtiene todos los puntos de venta configurados.

    Consulta la tabla `Puntos` para obtener una lista de todos los puntos de
    venta (sectores del local como 'Bar', 'Terraza', etc.).

    Returns:
        list[dict]: Una lista de diccionarios, donde cada uno representa un
                    punto de venta con su 'codigo' y 'nombre'.
    """
    with connection.cursor() as cursor:
        cursor.execute("SELECT Codigo, Nombre FROM Puntos ORDER BY Nombre")
        puntos = [{'codigo': fila[0], 'nombre': fila[1]} for fila in cursor.fetchall()]
        return puntos

def get_punto_nombre(codigo_punto):
    """Obtiene el nombre de un punto de venta específico.

    Args:
        codigo_punto (str): El código del punto de venta a consultar.

    Returns:
        str: El nombre del punto de venta o un texto por defecto si no se encuentra.
    """
    with connection.cursor() as cursor:
        cursor.execute("SELECT Nombre FROM Puntos WHERE Codigo = %s", [codigo_punto])
        fila = cursor.fetchone()
        return fila[0].strip() if fila else "Punto Desconocido"

def getEstadoMesas(codigoPunto):
    """Obtiene el estado consolidado de todas las mesas de un punto de venta.
    
    Refactorizado para usar múltiples consultas simples en lugar de un JOIN complejo,
    mejorando el rendimiento y evitando bloqueos en escenarios con muchas mesas libres.

    Args:
        codigoPunto (str): El código del punto de venta a consultar.

    Returns:
        list[dict]: Una lista de diccionarios, cada uno representando el estado
                    de una mesa con detalles como 'numero', 'estado', 'total', etc.
    """
    with connection.cursor() as cursor:
        # 1. Obtener todas las mesas base para el punto de venta.
        cursor.execute("SELECT Mesa FROM Mesas WHERE Punto = %s ORDER BY LEN(Mesa), Mesa", [codigoPunto])
        # Inicializar cada mesa con su estado por defecto 'libre'.
        mesas_dict = {
            fila[0].strip(): {
                'numero': fila[0].strip(), 'estado': 'libre', 'total': 0,
                'bloqueada': False, 'usuarioBloqueo': '', 'nombreGarzon': '', 'cubiertos': 0,
                'fecha': '', 'hora': '',
            } for fila in cursor.fetchall()
        }

        if not mesas_dict:
            return []

        # 2. Obtener todas las cuentas activas y sus detalles.
        # Esta consulta es más simple y solo afecta a las mesas que realmente están ocupadas.
        sql_cuentas = """
            SELECT 
                c.Mesa, c.Total, c.Cuenta, c.Fecha, c.Hora, g.Nombre AS NombreGarzon, c.Cubiertos
            FROM CtasMesas c
            LEFT JOIN Garzones g ON c.Garzon = g.Codigo
            WHERE c.Punto = %s AND c.Status = '0'
        """
        cursor.execute(sql_cuentas, [codigoPunto])
        for fila in cursor.fetchall():
            mesa_num = fila[0].strip()
            if mesa_num in mesas_dict:
                total = fila[1] if fila[1] else 0
                es_impresa = fila[2] == '1'
                cubiertos = fila[6] if fila[6] else 0
                
                estado_actual = 'impresa' if es_impresa else 'ocupada'
                mesa_obj = mesas_dict[mesa_num]

                # Acumular total si hay cuentas divididas
                mesa_obj['total'] += total
                
                # El estado 'impresa' tiene prioridad sobre 'ocupada'
                if mesa_obj['estado'] != 'impresa':
                    mesa_obj['estado'] = estado_actual
                
                # Rellenar datos solo si no estaban ya (para la primera cuenta de la mesa)
                if not mesa_obj['nombreGarzon'] and fila[5]:
                    mesa_obj['nombreGarzon'] = fila[5].strip()
                if not mesa_obj['fecha'] and fila[3]:
                    mesa_obj['fecha'] = fila[3].strftime("%d/%m")
                if not mesa_obj['hora'] and fila[4]:
                    mesa_obj['hora'] = fila[4]
                if mesa_obj['cubiertos'] == 0 and cubiertos > 0:
                    mesa_obj['cubiertos'] = cubiertos

        # 3. Obtener las mesas bloqueadas desde ControlMesas.
        sql_bloqueos = """
            SELECT 
                cm.NumMesa, u.Nombre AS UsuarioBloqueo
            FROM ControlMesas cm
            LEFT JOIN Usuarios u ON cm.Usuario = u.Id
            WHERE cm.PVenta = %s AND cm.Status = '1'
        """
        cursor.execute(sql_bloqueos, [codigoPunto])
        for fila in cursor.fetchall():
            mesa_num = fila[0].strip()
            if mesa_num in mesas_dict:
                mesas_dict[mesa_num]['bloqueada'] = True
                mesas_dict[mesa_num]['usuarioBloqueo'] = fila[1].strip() if fila[1] else ''

        return list(mesas_dict.values())

# =====================================================================
# BLOQUE 3: GESTIÓN DE CUENTAS (Apertura, Cierre y Validaciones)
# Administra la tabla CtasMesas y generación de Folios.
# =====================================================================

def obtener_cuenta_activa(punto, numero_mesa):
    """Busca el folio de una cuenta activa para una mesa específica.

    Consulta la tabla `CtasMesas` para encontrar una cuenta con `Status = '0'`
    (activa) para la combinación de punto de venta y número de mesa.

    Args:
        punto (str): El código del punto de venta.
        numero_mesa (str): El número de la mesa.

    Returns:
        str | None: El número de folio si se encuentra una cuenta activa,
                    de lo contrario, None.
    """
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT Folio FROM CtasMesas 
            WHERE Punto = %s AND Mesa = %s AND Status = '0'
        """, [punto, numero_mesa])
        fila = cursor.fetchone()
        return fila[0] if fila else None

def validar_acceso_folio(folio, usuario, punto=None, numero_mesa=None):
    """Valida que un folio exista, esté activo y pertenezca al usuario o a un supervisor.

    Args:
        folio (str): Número de folio a verificar.
        usuario (dict): Datos de sesión en `request.session['usuario_activo']`.
        punto (str | None): Si se indica, exige coincidencia con `CtasMesas.Punto`.
        numero_mesa (str | None): Si se indica, exige coincidencia con `CtasMesas.Mesa`.

    Returns:
        dict: Metadatos verificados de la cuenta (`punto`, `mesa`, `garzon`).

    Raises:
        ValueError: Si falta el folio.
        PermissionError: Si la sesión es inválida, la cuenta no está activa,
                         no coincide con punto/mesa o pertenece a otro garzón.
    """
    folio_limpio = str(folio or '').strip()
    if not folio_limpio:
        raise ValueError("El folio es obligatorio.")

    if not isinstance(usuario, dict) or usuario.get('id') is None:
        raise PermissionError("Sesión de usuario inválida.")

    with connection.cursor() as cursor:
        sql = """
            SELECT TOP 1 Punto, Mesa, Garzon
            FROM CtasMesas
            WHERE Folio = %s
              AND Status = '0'
              AND (sw IS NULL OR sw = '' OR sw = '0')
        """
        cursor.execute(sql, [folio_limpio])
        fila = cursor.fetchone()

    if not fila:
        raise PermissionError("La cuenta indicada no existe o no se encuentra activa.")

    punto_bd = str(fila[0] or '').strip()
    mesa_bd = str(fila[1] or '').strip()
    garzon_cuenta = str(fila[2] or '').strip()

    if punto is not None and str(punto).strip() != punto_bd:
        raise PermissionError("El folio no corresponde al punto de venta indicado.")

    if numero_mesa is not None and str(numero_mesa).strip() != mesa_bd:
        raise PermissionError("El folio no corresponde a la mesa indicada.")

    es_privilegiado = (
        str(usuario.get('es_admin', '')).strip().upper() == 'S'
        or str(usuario.get('es_supervisor', '')).strip().upper() == 'S'
    )
    if not es_privilegiado:
        garzon_usuario = str(obtener_garzon_usuario(usuario['id'])).strip()
        if garzon_cuenta != garzon_usuario:
            raise PermissionError("No tiene permisos para operar sobre la cuenta de otro garzón.")

    return {
        'punto': punto_bd,
        'mesa': mesa_bd,
        'garzon': garzon_cuenta,
    }

def verificar_tiene_consumos(folio):
    """Verifica si una cuenta (folio) tiene productos consumidos.

    Cuenta el número de registros en la tabla `Consumos` para un folio dado
    que no estén marcados como anulados (sw='0' o nulo). Se usa para detectar
    mesas "fantasma" (abiertas sin consumo).

    Args:
        folio (str): El folio de la cuenta a verificar.

    Returns:
        bool: True si la cuenta tiene al menos un producto, False en caso contrario.
    """
    with connection.cursor() as cursor:
        cursor.execute("SELECT COUNT(*) FROM Consumos WHERE Folio = %s AND (sw IS NULL OR sw = '' OR sw = '0')", [folio])
        return cursor.fetchone()[0] > 0

@transaction.atomic
def generar_nuevo_folio():
    """Genera y reserva un nuevo número de folio único.

    Obtiene el máximo folio de la tabla `NumTables`, le suma 1, y lo formatea
    a una cadena de 7 dígitos rellenando con ceros a la izquierda.
    Finalmente, inserta el nuevo folio en `NumTables` para reservarlo.

    Returns:
        str: El nuevo número de folio generado (ej: '0000001').
    """
    with connection.cursor() as cursor:
        cursor.execute("SELECT MAX(CAST(Folio AS INT)) FROM NumTables")
        fila = cursor.fetchone()
        ultimo_folio = fila[0] if fila[0] else 0
        
        nuevo_folio_int = ultimo_folio + 1
        nuevo_folio_str = str(nuevo_folio_int).zfill(7) 
        
        cursor.execute("INSERT INTO NumTables (Folio) VALUES (%s)", [nuevo_folio_str])
        return nuevo_folio_str

def obtener_garzon_usuario(usuario_id):
    """Obtiene el código de garzón asociado a un ID de usuario.

    Busca en la tabla `Usuarios` el código de garzón correspondiente a un
    ID de usuario. Si el usuario es supervisor y no tiene un código de garzón
    asignado, se le asigna el código '000' (venta directa).

    Args:
        usuario_id (int): El ID del usuario.

    Returns:
        str: El código de garzón asociado o '000' por defecto.
    """
    with connection.cursor() as cursor:
        cursor.execute("SELECT Garzon, Supervisor FROM Usuarios WHERE Id = %s", [usuario_id])
        fila = cursor.fetchone()
        if fila:
            garzon_cod = fila[0]
            es_supervisor = fila[1]
            if garzon_cod and garzon_cod.strip():
                return garzon_cod.strip()
            if es_supervisor == 'S': 
                return '000' 
        return '000'

def obtener_nombre_garzon(folio):
    """Obtiene el nombre del garzón asignado a una cuenta.

    A partir de un folio, consulta `CtasMesas` para obtener el código del garzón
    y luego lo cruza con la tabla `Garzones` para obtener su nombre.

    Args:
        folio (str): El folio de la cuenta.

    Returns:
        str: El nombre del garzón o 'Sin Garzón' si no se encuentra.
    """
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT g.Nombre 
            FROM CtasMesas c
            JOIN Garzones g ON c.Garzon = g.Codigo
            WHERE c.Folio = %s
        """, [folio])
        fila = cursor.fetchone()
        return fila[0].strip() if fila else 'Sin Garzón'

def obtener_cubiertos_cuenta(folio):
    """Obtiene la cantidad de cubiertos registrados para una cuenta.

    Consulta la tabla `CtasMesas` para obtener el número de cubiertos
    de una cuenta activa (`Status = '0'`) a partir de su folio.

    Args:
        folio (str): El folio de la cuenta.

    Returns:
        int: La cantidad de cubiertos, o 1 por defecto si no se encuentra.
    """
    with connection.cursor() as cursor:
        cursor.execute("SELECT Cubiertos FROM CtasMesas WHERE Folio = %s AND Status = '0'", [folio])
        fila = cursor.fetchone()
        return fila[0] if fila else 1

def obtener_detalles_cuenta(folio):
    """Obtiene detalles de una cuenta (cubiertos, garzón, sub-cuentas) en una sola consulta.

    Combina múltiples lecturas a la tabla `CtasMesas` en una sola llamada a la
    base de datos para optimizar el rendimiento en la vista de la comanda.

    Args:
        folio (str): El folio de la cuenta a consultar.

    Returns:
        dict: Un diccionario con 'cubiertos', 'nombre_garzon' y 'cuentas_activas'.
    """
    with connection.cursor() as cursor:
        sql = """
            SELECT 
                c.Cubiertos, 
                g.Nombre AS NombreGarzon,
                c.Cuentas
            FROM CtasMesas c
            LEFT JOIN Garzones g ON c.Garzon = g.Codigo
            WHERE c.Folio = %s AND c.Status = '0'
            ORDER BY CAST(c.Cuentas AS INT)
        """
        cursor.execute(sql, [folio])
        
        filas = cursor.fetchall()
        if not filas:
            return {'cubiertos': 1, 'nombre_garzon': 'Sin Garzón', 'cuentas_activas': ['1']}

        cubiertos = filas[0][0] if filas[0][0] else 1
        nombre_garzon = filas[0][1].strip() if filas[0][1] else 'Sin Garzón'
        cuentas_activas = [str(fila[2]).strip() for fila in filas]
        
        return {
            'cubiertos': cubiertos,
            'nombre_garzon': nombre_garzon,
            'cuentas_activas': cuentas_activas
        }

@transaction.atomic
def crear_nueva_cuenta(punto, numero_mesa, usuario_id, cubiertos):
    """Crea un nuevo registro de cuenta en la tabla `CtasMesas`.

    Genera un nuevo folio, obtiene los datos del turno activo y el código de
    garzón, y luego inserta una nueva fila en `CtasMesas` para abrir una
    nueva cuenta en una mesa.

    Args:
        punto (str): Código del punto de venta.
        numero_mesa (str): Número de la mesa.
        usuario_id (int): ID del usuario que abre la mesa.
        cubiertos (int): Cantidad de comensales.

    Returns:
        str: El folio de la nueva cuenta creada.
    """
    try:
        cubiertos_int = int(cubiertos)
    except (ValueError, TypeError):
        raise ValueError("La cantidad de cubiertos no es válida.")
    if cubiertos_int < 1 or cubiertos_int > 999:
        raise ValueError("La cantidad de cubiertos debe estar entre 1 y 999.")

    datos_turno = obtener_turno_activo()
    fecha_proceso = datos_turno['fecha']
    turno_bd = datos_turno['turno_bd']
    
    nuevo_folio = generar_nuevo_folio()
    garzon_id = obtener_garzon_usuario(usuario_id)
    
    with connection.cursor() as cursor:
        sql = """
            INSERT INTO CtasMesas (
                Punto, Mesa, Garzon, Cubiertos, Hora, Status, Tipo, Docto, 
                Fecha, Folio, Turno, Dscto, Cuenta, Hab, Propina, 
                sw, Cuentas, Total, Convenio, Atencion, Habitacion, FolioCnv, 
                Sucursal, Paquete, Admin, CCosto, Personal, TotalPersonal, 
                Moneda
            ) VALUES (
                %s, %s, %s, %s, CONVERT(varchar(5), GETDATE(), 108), '0', '', '', 
                %s, %s, %s, 0, '', '', 0, 
                '', 1, 0, 0, 0, 0, '', 
                '', 0, 0, 0, 0, 0, 
                'P'
            )
        """
        cursor.execute(sql, [
            punto, numero_mesa, garzon_id, cubiertos_int, 
            fecha_proceso, nuevo_folio, turno_bd
        ])
        
    return nuevo_folio

def anular_cuenta(folio, permitir_con_consumos=False):
    """Anula una cuenta específica, típicamente una que está vacía.

    Actualiza el registro en `CtasMesas` para un folio dado, estableciendo
    `sw = '1'` y `Status = '1'` para marcarla como anulada y liberada.
    Valida en el servidor que la cuenta no tenga consumos registrados a menos
    que esté explícitamente autorizado.

    Args:
        folio (str): El folio de la cuenta a anular.
        permitir_con_consumos (bool): Si es False, impide anular cuentas con productos.
    """
    if not permitir_con_consumos and verificar_tiene_consumos(folio):
        raise ValueError("No se puede anular una cuenta que tiene productos registrados.")

    with connection.cursor() as cursor:
        sql = "UPDATE CtasMesas SET sw = '1', Status = '1' WHERE Folio = %s"
        cursor.execute(sql, [folio])

def actualizar_cubiertos_cuenta(folio, cantidad):
    """Actualiza la cantidad de cubiertos para una cuenta activa.

    Modifica el campo `Cubiertos` en la tabla `CtasMesas` para un folio
    dado, siempre que la cuenta esté activa (`Status = '0'`).

    Args:
        folio (str): El folio de la cuenta a actualizar.
        cantidad (int): El nuevo número de cubiertos.
    """
    try:
        cantidad_int = int(cantidad)
    except (ValueError, TypeError):
        raise ValueError("La cantidad de cubiertos no es válida.")
    if cantidad_int < 1 or cantidad_int > 999:
        raise ValueError("La cantidad de cubiertos debe estar entre 1 y 999.")

    with connection.cursor() as cursor:
        sql = "UPDATE CtasMesas SET Cubiertos = %s WHERE Folio = %s AND Status = '0'"
        cursor.execute(sql, [cantidad_int, folio])

def obtener_cuentas_folio(folio):
    """Obtiene los números de las sub-cuentas activas para un folio.

    Consulta `CtasMesas` para un folio específico y `Status = '0'`,
    y retorna una lista con los identificadores de cada sub-cuenta ('Cuentas').

    Args:
        folio (str): El folio principal de la mesa.

    Returns:
        list[str]: Una lista de strings, donde cada string es el número
                   de una sub-cuenta activa.
    """
    with connection.cursor() as cursor:
        cursor.execute("SELECT Cuentas FROM CtasMesas WHERE Folio = %s AND Status = '0' ORDER BY CAST(Cuentas AS INT)", [folio])
        return [str(fila[0]).strip() for fila in cursor.fetchall()]

@transaction.atomic
def crear_cuenta_extra(folio):
    """Crea una sub-cuenta adicional para una mesa ya abierta.

    Clona el registro principal de `CtasMesas` para un folio dado,
    asignándole un nuevo número de sub-cuenta (`Cuentas`) que es el
    máximo actual + 1.

    Args:
        folio (str): El folio de la mesa para la cual se creará la sub-cuenta.

    Returns:
        str: El número de la nueva sub-cuenta creada.
    """
    with connection.cursor() as cursor:
        cursor.execute("SELECT ISNULL(MAX(CAST(Cuentas AS INT)), 0) + 1 FROM CtasMesas WHERE Folio = %s", [folio])
        nueva_cuenta = str(cursor.fetchone()[0])
        
        sql_clone = """
            INSERT INTO CtasMesas (
                Punto, Mesa, Garzon, Cubiertos, Hora, Status, Tipo, Docto, 
                Fecha, Folio, Turno, Dscto, Cuenta, Hab, Propina, 
                sw, Cuentas, Total, Convenio, Atencion, Habitacion, FolioCnv, 
                Sucursal, Paquete, Admin, CCosto, Personal, TotalPersonal, Moneda
            )
            SELECT TOP 1 
                Punto, Mesa, Garzon, Cubiertos, CONVERT(varchar(5), GETDATE(), 108), Status, Tipo, Docto, 
                Fecha, Folio, Turno, Dscto, Cuenta, Hab, Propina, 
                sw, %s, 0, Convenio, Atencion, Habitacion, FolioCnv, 
                Sucursal, Paquete, Admin, CCosto, Personal, TotalPersonal, Moneda
            FROM CtasMesas WHERE Folio = %s AND Status = '0'
        """
        cursor.execute(sql_clone, [nueva_cuenta, folio])
        return nueva_cuenta

def verificar_estado_ocupacion(punto, numero):
    """Verifica si una mesa activa está vacía (sin consumos).

    Primero, encuentra el folio activo de la mesa. Luego, comprueba si ese
    folio tiene algún producto registrado en la tabla `Consumos`.

    Args:
        punto (str): El código del punto de venta.
        numero (str): El número de la mesa.

    Returns:
        dict | None: Un diccionario con el 'folio' y un booleano 'vacia'
                     si la mesa está activa. Retorna None si la mesa no
                     tiene una cuenta activa.
    """
    with connection.cursor() as cursor:
        cursor.execute("SELECT Folio FROM CtasMesas WHERE Punto = %s AND Mesa = %s AND Status = '0'", [punto, numero])
        fila_folio = cursor.fetchone()
        if not fila_folio:
            return None
        
        folio = fila_folio[0]
        cursor.execute("SELECT COUNT(*) FROM Consumos WHERE Folio = %s AND Status = '0' AND (sw IS NULL OR sw = '' OR sw = '0')", [folio])
        tiene_productos = cursor.fetchone()[0] > 0
        
        return {'folio': folio, 'vacia': not tiene_productos}

def anular_mesa_completa(folio):
    """Anula todas las sub-cuentas vacías asociadas a un folio.

    Actualiza el estado a 'anulada' (`Status='1'`, `sw='1'`) en `CtasMesas`
    para todas las sub-cuentas de un folio que no tengan ningún producto
    registrado en la tabla `Consumos`.

    Args:
        folio (str): El folio de la mesa cuyas sub-cuentas vacías se anularán.
    """
    with connection.cursor() as cursor:
        sql = """
            UPDATE CtasMesas 
            SET Status = '1', sw = '1' 
            WHERE Folio = %s 
              AND LTRIM(RTRIM(Cuentas)) NOT IN (
                  SELECT DISTINCT LTRIM(RTRIM(ISNULL(Cuenta, '1'))) 
                  FROM Consumos 
                  WHERE Folio = %s
              )
        """
        # Le pasamos el folio dos veces (uno para el UPDATE y otro para el SELECT interno)
        cursor.execute(sql, [folio, folio])

# =====================================================================
# BLOQUE 4: CATÁLOGO DE MENÚ (Carga dinámica)
# Trae las familias, grupos y productos filtrados por Punto de Venta.
# =====================================================================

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


# =====================================================================
# BLOQUE 5: GESTIÓN DE LA COMANDA (Consumos)
# Maneja la lectura, escritura y envío de platos a la tabla de Consumos.
# =====================================================================

def obtener_consumos_mesa(folio):
    """Obtiene todos los productos consumidos y no pagados de una cuenta."""
    with connection.cursor() as cursor:
        # Se agrega el SubIndice, Menu, y un conteo de las categorías del menú (TotalCategorias)
        sql = """
            SELECT 
                c.Producto, p.NProducto, c.Valor, c.Cantidad, 
                c.Clase, c.Grupo, c.Nota, c.Cuenta, c.Flag, c.Indice,
                c.SubIndice, c.Menu,
                (SELECT COUNT(DISTINCT m.Menu) 
                 FROM Menus m 
                 WHERE m.Familia = c.Clase 
                   AND m.Seccion = c.Grupo 
                   AND m.Codigo = c.Producto) AS TotalCategorias
            FROM Consumos c
            JOIN Productos p ON c.Producto = p.Producto AND c.Clase = p.Clase AND c.Grupo = p.Grupo
            WHERE c.Folio = %s 
              AND c.Status = '0'
              AND (c.sw IS NULL OR c.sw = '' OR c.sw = '0') 
            ORDER BY c.SubIndice
        """
        cursor.execute(sql, [folio])
        consumos = []
        for fila in cursor.fetchall():
            consumos.append({
                'codigo': fila[0].strip(),
                'nombre': fila[1].strip(),
                'precio': float(fila[2]),
                'cantidad': float(fila[3]),
                'clase': fila[4].strip(),
                'grupo': fila[5].strip(),
                'nota': fila[6].strip() if fila[6] else '',
                'cuenta': str(fila[7]).strip() if fila[7] else '1',
                'flag': str(fila[8]).strip() if fila[8] else '0',
                'indice': fila[9],
                'subindice': fila[10],
                'menu': str(fila[11]).strip() if fila[11] else '0',
                'total_categorias': int(fila[12]) if fila[12] else 0
            })
        return consumos
    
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

@transaction.atomic
def agregar_producto_consumo(folio, punto, cuenta, usuario_id, producto_padre, opciones=None):
    """
    Inserta un producto o un paquete de menú (padre + hijos) en Consumos.
    """
    datos_turno = obtener_turno_activo()
    fecha_proceso = datos_turno['fecha']
    turno_bd = datos_turno['turno_bd']
    
    clase_padre = producto_padre['clase']
    grupo_padre = producto_padre['grupo']
    producto_padre_cod = producto_padre['producto']
    nota_padre = producto_padre.get('nota', '')

    try:
        cantidad_padre = float(producto_padre['cantidad'])
    except (ValueError, TypeError, KeyError):
        raise ValueError("La cantidad del producto no es válida.")
    if cantidad_padre <= 0:
        raise ValueError("La cantidad del producto debe ser mayor a 0.")

    # SEGURIDAD: El precio se obtiene siempre desde la BD en el servidor, ignorando el enviado por el cliente.
    precio_padre = obtener_precio_producto(punto, clase_padre, grupo_padre, producto_padre_cod)
    
    opciones = opciones or []
    for opcion in opciones:
        try:
            cant_op = float(opcion.get('cantidad', 0))
        except (ValueError, TypeError):
            raise ValueError("La cantidad de una opción del menú no es válida.")
        if cant_op <= 0:
            raise ValueError("La cantidad de las opciones del menú debe ser mayor a 0.")

    with connection.cursor() as cursor:
        # CASO 1: Es un producto simple (sin opciones) y se puede agrupar.
        if not opciones:
            cursor.execute("""
                SELECT SubIndice FROM Consumos 
                WHERE Folio = %s AND Producto = %s AND Clase = %s AND Grupo = %s 
                  AND Cuenta = %s AND Nota = %s AND Valor = %s
                  AND (Flag = '0' OR Flag IS NULL OR Flag = '') 
                  AND (sw IS NULL OR sw = '' OR sw = '0')
            """, [folio, producto_padre_cod, clase_padre, grupo_padre, cuenta, nota_padre, precio_padre])
            fila = cursor.fetchone()

            if fila:
                subindice = fila[0]
                cursor.execute("UPDATE Consumos SET Cantidad = Cantidad + %s WHERE SubIndice = %s", [cantidad_padre, subindice])
                return {'indice': subindice, 'subindice': subindice, 'agrupado': True, 'opciones': []}

        # CASO 2: Es un producto nuevo (simple o padre de menú). Se inserta.
        # CORRECCIÓN BUG MESA: Usamos fetchone() de manera directa sin depender de rowcount
        cursor.execute("SELECT TOP 1 Mesa FROM CtasMesas WHERE Folio = %s", [folio])
        fila_mesa = cursor.fetchone()
        mesa = fila_mesa[0].strip() if fila_mesa and fila_mesa[0] else ''

        sql_insert_padre = """
            INSERT INTO Consumos (
                Punto, Mesa, Grupo, Producto, Cantidad, Valor, sw, Tipo, Docto,
                Status, Folio, Fecha, Turno, Clase, Comanda, Flag,
                Cuenta, Id, mClase, mGrupo, mCodigo, Indice, Valorreal,
                Menu, Hora, Nota, Pc, ValorUsd, ValorUsdReal
            ) 
            OUTPUT INSERTED.SubIndice
            VALUES (
                %s, %s, %s, %s, %s, %s, '', '', '',
                '0', %s, %s, %s, %s, '', '0',
                %s, %s, %s, %s, %s, 0, %s,
                %s, CONVERT(varchar(5), GETDATE(), 108), %s, 'WEB_POS', 0, 0
            )
        """
        es_menu = '1' if opciones else '0'
        
        cursor.execute(sql_insert_padre, [
            punto, mesa, grupo_padre, producto_padre_cod, cantidad_padre, precio_padre,
            folio, fecha_proceso, turno_bd, clase_padre,
            cuenta, usuario_id, clase_padre, grupo_padre, producto_padre_cod, precio_padre,
            es_menu, nota_padre
        ])
        subindice_padre = cursor.fetchone()[0]

        # Actualizar el Indice del padre para que sea igual a su SubIndice.
        cursor.execute("UPDATE Consumos SET Indice = %s WHERE SubIndice = %s", [subindice_padre, subindice_padre])

        # CASO 3: Si hay opciones (hijos), se insertan.
        opciones_insertadas = []
        if opciones:
            sql_insert_hijo = """
                INSERT INTO Consumos (
                    Punto, Mesa, Grupo, Producto, Cantidad, Valor, sw, Tipo, Docto,
                    Status, Folio, Fecha, Turno, Clase, Comanda, Flag,
                    Cuenta, Id, mClase, mGrupo, mCodigo, Indice, Valorreal,
                    Menu, Hora, Nota, Pc, ValorUsd, ValorUsdReal
                )
                OUTPUT INSERTED.SubIndice
                VALUES ( 
                    %s, %s, %s, %s, %s, %s, '', '', '',
                    '0', %s, %s, %s, %s, '', '0',
                    %s, %s, %s, %s, %s, %s, %s,
                    '1', CONVERT(varchar(5), GETDATE(), 108), %s, 'WEB_POS', 0, 0
                ) 
            """
            for opcion in opciones:
                cant_op = float(opcion['cantidad'])
                # SEGURIDAD: Las opciones de menú tienen valor 0 (el precio está en el padre).
                cursor.execute(sql_insert_hijo, [
                    punto, mesa, opcion['grupo'], opcion['producto'], cant_op, 0,
                    folio, fecha_proceso, turno_bd, opcion['clase'],
                    cuenta, usuario_id,
                    clase_padre, grupo_padre, producto_padre_cod, 
                    subindice_padre, 
                    0,
                    opcion.get('nota', '')
                ])
                sub_hijo = cursor.fetchone()[0]
                opciones_insertadas.append({'indice': subindice_padre, 'subindice': sub_hijo})

        return {
            'indice': subindice_padre,
            'subindice': subindice_padre,
            'agrupado': False,
            'opciones': opciones_insertadas,
        }


@transaction.atomic
def agregar_opciones_a_menu_existente(folio, punto, cuenta, usuario_id, indice_padre, opciones):
    """
    Agrega productos de opción (hijos) a un menú ya existente en la comanda.
    """
    for opcion in opciones:
        try:
            cant_op = float(opcion.get('cantidad', 0))
        except (ValueError, TypeError):
            raise ValueError("La cantidad de una opción del menú no es válida.")
        if cant_op <= 0:
            raise ValueError("La cantidad de las opciones del menú debe ser mayor a 0.")

    datos_turno = obtener_turno_activo()
    fecha_proceso = datos_turno['fecha']
    turno_bd = datos_turno['turno_bd']
    
    with connection.cursor() as cursor:
        # 1. Obtener datos del padre (Mesa y claves del menú original) para los hijos.
        cursor.execute("""
            SELECT Mesa, mClase, mGrupo, mCodigo 
            FROM Consumos 
            WHERE SubIndice = %s AND Folio = %s
        """, [indice_padre, folio])
        
        fila_padre = cursor.fetchone()
        if not fila_padre:
            raise ValueError(f"No se encontró el producto menú padre con Indice {indice_padre} para el folio {folio}.")

        # Heredar la mesa exacta en la que se guardó el padre
        mesa = fila_padre[0].strip() if fila_padre[0] else ''
        clase_padre = fila_padre[1]
        grupo_padre = fila_padre[2]
        producto_padre_cod = fila_padre[3]

        # 2. Preparar la consulta para insertar los hijos.
        sql_insert_hijo = """
            INSERT INTO Consumos (
                Punto, Mesa, Grupo, Producto, Cantidad, Valor, sw, Tipo, Docto,
                Status, Folio, Fecha, Turno, Clase, Comanda, Flag,
                Cuenta, Id, mClase, mGrupo, mCodigo, Indice, Valorreal,
                Menu, Hora, Nota, Pc, ValorUsd, ValorUsdReal
            )
            OUTPUT INSERTED.SubIndice
            VALUES (
                %s, %s, %s, %s, %s, %s, '', '', '',
                '0', %s, %s, %s, %s, '', '0',
                %s, %s, %s, %s, %s, %s, %s,
                '1', CONVERT(varchar(5), GETDATE(), 108), %s, 'WEB_POS', 0, 0
            )
        """
        
        # 3. Iterar e insertar cada opción.
        opciones_insertadas = []
        for opcion in opciones:
            cant_op = float(opcion['cantidad'])
            cursor.execute(sql_insert_hijo, [
                punto, mesa, opcion['grupo'], opcion['producto'], cant_op, 0,
                folio, fecha_proceso, turno_bd, opcion['clase'],
                cuenta, usuario_id,
                clase_padre, grupo_padre, producto_padre_cod, 
                indice_padre, 
                0,
                opcion.get('nota', '')
            ])
            sub_hijo = cursor.fetchone()[0]
            opciones_insertadas.append({'indice': indice_padre, 'subindice': sub_hijo})

        return {'indice_padre': indice_padre, 'opciones': opciones_insertadas}

@transaction.atomic
def borrar_producto_consumo(folio, producto=None, clase=None, grupo=None, cuenta='1', nota='', subindice=None, indice_menu=None):
    """Elimina un producto o menú completo de la comanda si aún no ha sido comandado.

    Prioriza identificadores reales (`indice_menu` para borrar padre e hijos en
    bloque, o `subindice` para un ítem puntual) y mantiene compatibilidad con
    la búsqueda por clave compuesta cuando no se informan identificadores.
    Solo elimina registros cuyo `Flag` es '0', vacío o NULL.
    """
    with connection.cursor() as cursor:
        if indice_menu is not None:
            try:
                indice_int = int(indice_menu)
            except (ValueError, TypeError):
                raise ValueError("El identificador del menú no es válido.")
            sql = """
                DELETE FROM Consumos
                WHERE Folio = %s
                  AND Indice = %s
                  AND (Flag = '0' OR Flag IS NULL OR Flag = '')
            """
            cursor.execute(sql, [folio, indice_int])
            return

        if subindice is not None:
            try:
                subindice_int = int(subindice)
            except (ValueError, TypeError):
                raise ValueError("El identificador del producto no es válido.")
            sql = """
                DELETE FROM Consumos
                WHERE Folio = %s
                  AND SubIndice = %s
                  AND (Flag = '0' OR Flag IS NULL OR Flag = '')
            """
            cursor.execute(sql, [folio, subindice_int])
            return

        sql = """
            DELETE FROM Consumos 
            WHERE Folio = %s 
              AND Producto = %s 
              AND Clase = %s 
              AND Grupo = %s 
              AND Cuenta = %s
              AND Nota = %s
              AND (Flag = '0' OR Flag IS NULL OR Flag = '')
        """
        cursor.execute(sql, [folio, producto, clase, grupo, cuenta, nota])

def actualizar_nota_consumo(folio, producto=None, clase=None, grupo=None, cuenta='1', nota_antigua='', nota_nueva='', subindice=None):
    """Actualiza la nota de un producto no comandado."""
    with connection.cursor() as cursor:
        if subindice is not None:
            try:
                subindice_int = int(subindice)
            except (ValueError, TypeError):
                raise ValueError("El identificador del producto no es válido.")
            sql = """
                UPDATE Consumos
                SET Nota = %s
                WHERE Folio = %s
                  AND SubIndice = %s
                  AND (Flag = '0' OR Flag IS NULL OR Flag = '')
            """
            cursor.execute(sql, [nota_nueva, folio, subindice_int])
            return

        sql = """
            UPDATE Consumos 
            SET Nota = %s 
            WHERE Folio = %s AND Producto = %s AND Clase = %s AND Grupo = %s AND Cuenta = %s AND Nota = %s 
              AND (Flag = '0' OR Flag IS NULL OR Flag = '')
        """
        cursor.execute(sql, [nota_nueva, folio, producto, clase, grupo, cuenta, nota_antigua])

@transaction.atomic
def comandar_ticket(folio):
    """Procesa el envío de productos a las áreas de preparación (cocina, bar, etc.).
    Rescata menús padres rezagados si se están agregando opciones nuevas a ellos.
    """
    destinos_impresion = {
        1: 'PCocina', 2: 'PBar', 3: 'PParrilla', 4: 'PReposteria', 5: 'PFrio'
    }

    def parse_despacho(valor):
        try:
            return int(valor)
        except (ValueError, TypeError):
            return 0

    with connection.cursor() as cursor:
        
        # PASO 1: Obtener productos no comandados (Nuevos) con bloqueo de fila/actualización
        sql_nuevos = """
            SELECT 
                c.Indice, c.SubIndice, c.Cantidad, c.Folio, c.Nota,
                p.NProducto, p.Despacho, p.Despacho2, c.Menu
            FROM Consumos c WITH (UPDLOCK, ROWLOCK)
            JOIN Productos p ON c.Producto = p.Producto AND c.Clase = p.Clase AND c.Grupo = p.Grupo
            WHERE c.Folio = %s
              AND c.Status = '0'
              AND (c.sw IS NULL OR c.sw = '' OR c.sw = '0')
              AND (c.Flag = '0' OR c.Flag IS NULL OR c.Flag = '')
        """
        cursor.execute(sql_nuevos, [folio])
        nuevos = cursor.fetchall()

        if not nuevos:
            return

        # PASO 2: Rescatar "Padres Rezagados" que ya estaban comandados (Flag = '1')
        # Buscamos si algún hijo nuevo pertenece a un padre antiguo
        indices_nuevos = list(set([row[0] for row in nuevos if row[0] != row[1]])) 
        
        padres_rescatados = []
        if indices_nuevos:
            format_strings = ','.join(['%s'] * len(indices_nuevos))
            sql_padres = f"""
                SELECT 
                    c.Indice, c.SubIndice, c.Cantidad, c.Folio, c.Nota,
                    p.NProducto, p.Despacho, p.Despacho2, c.Menu
                FROM Consumos c
                JOIN Productos p ON c.Producto = p.Producto AND c.Clase = p.Clase AND c.Grupo = p.Grupo
                WHERE c.Folio = %s AND c.Flag = '1' AND c.SubIndice IN ({format_strings})
            """
            cursor.execute(sql_padres, [folio] + indices_nuevos)
            padres_rescatados = cursor.fetchall()

        todos_los_productos = nuevos + padres_rescatados

        # PASO 3: Agrupar e Insertar
        productos_por_indice = defaultdict(list)
        for row in todos_los_productos:
            indice = row[0]
            productos_por_indice[indice].append({
                'indice': row[0], 'subindice': row[1], 'cantidad': row[2],
                'folio': row[3], 'nota': row[4] if row[4] else '', 'nombre': row[5],
                'despacho1_raw': row[6], 'despacho2_raw': row[7],
                'menu': str(row[8]).strip() if row[8] else '0'
            })

        datos_para_impresion = {tabla: [] for tabla in destinos_impresion.values()}

        for indice, grupo_productos in productos_por_indice.items():
            es_grupo_menu = any(p['menu'] == '1' or p['indice'] != p['subindice'] for p in grupo_productos)

            if not es_grupo_menu:
                # Producto Simple Normal
                producto = grupo_productos[0]
                desp1 = parse_despacho(producto['despacho1_raw'])
                desp2 = parse_despacho(producto['despacho2_raw'])
                
                tablas_a_insertar = set()
                if desp1 in destinos_impresion: tablas_a_insertar.add(destinos_impresion[desp1])
                if desp2 in destinos_impresion: tablas_a_insertar.add(destinos_impresion[desp2])
                
                datos_fila = (producto['indice'], producto['subindice'], producto['nombre'], producto['cantidad'], producto['folio'], '0', producto['nota'])
                for tabla in tablas_a_insertar:
                    datos_para_impresion[tabla].append(datos_fila)
            
            else:
                # Menú Armable (Padre e Hijos)
                padre = None
                destinos_del_grupo = set()

                for producto in grupo_productos:
                    if producto['indice'] == producto['subindice']:
                        padre = producto
                    
                    # Extraer destinos desde los HIJOS NUEVOS
                    if producto['indice'] != producto['subindice']:
                        desp1 = parse_despacho(producto['despacho1_raw'])
                        desp2 = parse_despacho(producto['despacho2_raw'])
                        if desp1 in destinos_impresion: destinos_del_grupo.add(destinos_impresion[desp1])
                        if desp2 in destinos_impresion: destinos_del_grupo.add(destinos_impresion[desp2])

                # Despachar al Padre (enlazado a todos los destinos de los hijos)
                if padre:
                    es_padre_rescatado = any(padre['subindice'] == p[1] for p in padres_rescatados)
                    nota_padre = padre['nota']
                    
                    # Marca visual para la cocina si el padre ya había salido antes
                    if es_padre_rescatado:
                        nota_padre = f"(AGREGADO) {nota_padre}".strip()

                    datos_fila_padre = (padre['indice'], padre['subindice'], padre['nombre'], padre['cantidad'], padre['folio'], '1', nota_padre)
                    for tabla in destinos_del_grupo:
                        datos_para_impresion[tabla].append(datos_fila_padre)

                # Despachar a los Hijos (cada uno a sus destinos)
                for producto in grupo_productos:
                    if producto['indice'] != producto['subindice']:
                        desp1 = parse_despacho(producto['despacho1_raw'])
                        desp2 = parse_despacho(producto['despacho2_raw'])
                        
                        tablas_hijo = set()
                        if desp1 in destinos_impresion: tablas_hijo.add(destinos_impresion[desp1])
                        if desp2 in destinos_impresion: tablas_hijo.add(destinos_impresion[desp2])
                        
                        datos_fila_hijo = (producto['indice'], producto['subindice'], producto['nombre'], producto['cantidad'], producto['folio'], '1', producto['nota'])
                        for tabla in tablas_hijo:
                            datos_para_impresion[tabla].append(datos_fila_hijo)

        # PASO 4: Inserciones
        for nombre_tabla, datos in datos_para_impresion.items():
            if datos:
                sql_insert_despacho = f"""
                    INSERT INTO {nombre_tabla} 
                    (Indice, SubIndice, Nproducto, Cantidad, folio, menu, nota)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                """
                cursor.executemany(sql_insert_despacho, datos)

        # PASO 5: Marcar comandados únicamente los SubIndice bloqueados en esta transacción
        subindices_nuevos = [row[1] for row in nuevos]
        placeholders_sub = ','.join(['%s'] * len(subindices_nuevos))
        sql_update_flag = f"""
            UPDATE Consumos 
            SET Flag = '1' 
            WHERE Folio = %s
              AND SubIndice IN ({placeholders_sub})
              AND (Flag = '0' OR Flag IS NULL OR Flag = '')
        """
        cursor.execute(sql_update_flag, [folio] + subindices_nuevos)

def mover_producto_cuenta(folio, indice, cuenta_destino):
    """
    Mueve un producto padre y todos sus hijos (agrupados por Indice)
    de una sub-cuenta a otra.

    Args:
        folio (str): El folio de la mesa.
        indice (int): El Indice del grupo de productos a mover.
        cuenta_destino (str): La sub-cuenta de destino del producto.
    """
    try:
        indice_int = int(indice)
    except (ValueError, TypeError):
        raise ValueError("El índice del producto no es válido.")
    if indice_int <= 0:
        raise ValueError("El índice del producto debe ser mayor a 0.")

    destino_str = str(cuenta_destino or '').strip()
    if not destino_str:
        raise ValueError("La cuenta de destino es obligatoria.")

    with connection.cursor() as cursor:
        # Se mueve el bloque completo (padre e hijos) por 'Indice', sin filtrar por cuenta de origen.
        sql = """
            UPDATE Consumos 
            SET Cuenta = %s 
            WHERE Folio = %s AND Indice = %s AND (sw IS NULL OR sw = '' OR sw = '0')
        """
        cursor.execute(sql, [destino_str, folio, indice_int])