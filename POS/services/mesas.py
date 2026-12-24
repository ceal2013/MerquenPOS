"""Servicios de puntos de venta, plano de mesas, cuentas y validación de folios."""

from django.db import connection, transaction

from .auth import obtener_garzon_usuario, obtener_turno_activo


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
