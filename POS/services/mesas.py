"""Servicios de puntos de venta, plano de mesas, cuentas y validación de folios."""

from django.conf import settings
from django.core.cache import cache
from django.db import connection, transaction

from .auth import obtener_garzon_usuario, obtener_turno_activo
from .impresion import comandar_ticket


def _get_mesa_lock_ttl():
    """Retorna el TTL en segundos para el heartbeat de bloqueos web en caché."""
    try:
        return max(1, int(getattr(settings, 'MESA_LOCK_TTL', 330)))
    except (ValueError, TypeError):
        return 330


def _mesa_lock_cache_key(punto, numero_mesa):
    """Construye la clave de caché del heartbeat para una mesa."""
    return f"mesa_lock_hb:{str(punto or '').strip()}:{str(numero_mesa or '').strip()}"


def _parse_control_status(valor):
    """Normaliza `ControlMesas.Status` (int/str/None) a 0 (libre) o 1 (en uso)."""
    if valor is None:
        return 0
    texto = str(valor).strip()
    if not texto:
        return 0
    try:
        return 1 if int(texto) != 0 else 0
    except (ValueError, TypeError):
        return 1 if texto == '1' else 0


def _es_bloqueo_retomable(pc_bd, usuario_bd, usuario_actual_id):
    """Retorna True solo si el bloqueo es web (`WEB_*`) y pertenece al usuario actual."""
    if usuario_actual_id is None:
        return False
    u_actual = str(usuario_actual_id).strip()
    if not u_actual:
        return False
    pc_limpio = str(pc_bd or '').strip()
    u_bd = str(usuario_bd if usuario_bd is not None else '').strip()
    return bool(pc_limpio.startswith('WEB_') and u_bd == u_actual)


def liberar_bloqueos_web_expirados(punto=None, numero_mesa=None):
    """Libera bloqueos `WEB_*` vencidos en caché, comandando pendientes si existen.

    Nunca modifica ni libera registros cuyo `Pc` no comience con `WEB_` (VB6).
    Nunca ejecuta `DELETE` sobre `ControlMesas`.
    """
    condiciones = ["Status = 1", "LTRIM(RTRIM(Pc)) LIKE %s"]
    params = ['WEB[_]%']
    if punto is not None:
        condiciones.append("PVenta = %s")
        params.append(str(punto).strip())
    if numero_mesa is not None:
        condiciones.append("NumMesa = %s")
        params.append(str(numero_mesa).strip())

    sql_buscar = f"""
        SELECT PVenta, NumMesa, Pc
        FROM ControlMesas
        WHERE {' AND '.join(condiciones)}
    """
    with connection.cursor() as cursor:
        cursor.execute(sql_buscar, params)
        filas = cursor.fetchall()

    expiradas = []
    for fila in filas:
        p_bd = str(fila[0] or '').strip()
        m_bd = str(fila[1] or '').strip()
        pc_bd = str(fila[2] or '').strip()
        if not p_bd or not m_bd or not pc_bd.startswith('WEB_'):
            continue
        if cache.get(_mesa_lock_cache_key(p_bd, m_bd)) != pc_bd:
            expiradas.append((p_bd, m_bd, pc_bd))

    liberadas = 0
    for p_bd, m_bd, pc_bd in expiradas:
        key = _mesa_lock_cache_key(p_bd, m_bd)
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("""
                    SELECT TOP 1 Pc
                    FROM ControlMesas WITH (UPDLOCK, HOLDLOCK)
                    WHERE PVenta = %s AND NumMesa = %s AND Pc = %s AND Status = 1
                """, [p_bd, m_bd, pc_bd])
                if not cursor.fetchone():
                    continue

                if cache.get(key) == pc_bd:
                    continue

                cursor.execute("""
                    SELECT TOP 1 Folio
                    FROM CtasMesas
                    WHERE Punto = %s
                      AND Mesa = %s
                      AND Status = '0'
                      AND (sw IS NULL OR sw = '' OR sw = '0')
                """, [p_bd, m_bd])
                fila_folio = cursor.fetchone()
                if fila_folio and fila_folio[0]:
                    folio_activo = str(fila_folio[0]).strip()
                    cursor.execute("""
                        SELECT COUNT(*)
                        FROM Consumos
                        WHERE Folio = %s
                          AND Status = '0'
                          AND (sw IS NULL OR sw = '' OR sw = '0')
                          AND (Flag = '0' OR Flag IS NULL OR Flag = '')
                    """, [folio_activo])
                    fila_cnt = cursor.fetchone()
                    if fila_cnt and fila_cnt[0] > 0:
                        comandar_ticket(folio_activo)

                cursor.execute("""
                    UPDATE ControlMesas
                    SET Status = 0
                    WHERE PVenta = %s AND NumMesa = %s AND Pc = %s AND Status = 1
                """, [p_bd, m_bd, pc_bd])
                if cache.get(key) in (None, pc_bd):
                    cache.delete(key)
                liberadas += 1

    return liberadas


@transaction.atomic
def adquirir_bloqueo_mesa(punto, numero_mesa, usuario_id, pc_id):
    """Adquiere o renueva el bloqueo exclusivo de una mesa en `ControlMesas`.

    Permite acceso si la mesa está libre (`Status = 0`/`NULL`) o si ya pertenece
    al mismo `pc_id`. Nunca sobreescribe bloqueos de VB6 ni de otra sesión web.
    """
    p_clean = str(punto or '').strip()[:5]
    m_clean = str(numero_mesa or '').strip()[:4]
    u_clean = str(usuario_id or '').strip()[:5]
    pc_clean = str(pc_id or '').strip()[:20]

    if not p_clean or not m_clean or not pc_clean:
        raise ValueError("Punto, mesa e identificador de estación son obligatorios.")

    liberar_bloqueos_web_expirados(punto=p_clean, numero_mesa=m_clean)

    key = _mesa_lock_cache_key(p_clean, m_clean)
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT TOP 1 cm.Status, cm.Pc, cm.Usuario, u.Nombre
            FROM ControlMesas cm WITH (UPDLOCK, HOLDLOCK)
            LEFT JOIN Usuarios u ON cm.Usuario = u.Id
            WHERE cm.PVenta = %s AND cm.NumMesa = %s
        """, [p_clean, m_clean])
        fila = cursor.fetchone()

        if not fila:
            cursor.execute("""
                INSERT INTO ControlMesas (PVenta, NumMesa, Pc, Usuario, Status)
                VALUES (%s, %s, %s, %s, 1)
            """, [p_clean, m_clean, pc_clean, u_clean])
            cache.set(key, pc_clean, timeout=_get_mesa_lock_ttl())
            return {'ok': True}

        status_int = _parse_control_status(fila[0])
        pc_actual = str(fila[1] or '').strip()

        if status_int == 0 or pc_actual == pc_clean:
            cursor.execute("""
                UPDATE ControlMesas
                SET Status = 1, Usuario = %s, Pc = %s
                WHERE PVenta = %s AND NumMesa = %s
            """, [u_clean, pc_clean, p_clean, m_clean])
            cache.set(key, pc_clean, timeout=_get_mesa_lock_ttl())
            return {'ok': True}

        nombre_usuario = (
            str(fila[3] or '').strip()
            or str(fila[2] or '').strip()
            or 'otro usuario'
        )
        return {
            'ok': False,
            'usuario_bloqueo': nombre_usuario,
            'es_web': pc_actual.startswith('WEB_'),
        }


@transaction.atomic
def retomar_bloqueo_mesa(punto, numero_mesa, usuario_id, nuevo_pc_id):
    """Retoma un bloqueo `WEB_*` propio o adquiere la mesa si está libre.

    Nunca permite retomar bloqueos de otro usuario ni de estaciones VB6 (`Pc`
    sin prefijo `WEB_`). Nunca ejecuta `DELETE` sobre `ControlMesas`.
    """
    p_clean = str(punto or '').strip()[:5]
    m_clean = str(numero_mesa or '').strip()[:4]
    u_clean = str(usuario_id if usuario_id is not None else '').strip()[:5]
    pc_clean = str(nuevo_pc_id or '').strip()[:20]

    if not p_clean or not m_clean or not u_clean or not pc_clean.startswith('WEB_'):
        raise ValueError("Punto, mesa, usuario e identificador WEB_ son obligatorios.")

    liberar_bloqueos_web_expirados(punto=p_clean, numero_mesa=m_clean)

    key = _mesa_lock_cache_key(p_clean, m_clean)
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT TOP 1 cm.Status, cm.Pc, cm.Usuario, u.Nombre
            FROM ControlMesas cm WITH (UPDLOCK, HOLDLOCK)
            LEFT JOIN Usuarios u ON cm.Usuario = u.Id
            WHERE cm.PVenta = %s AND cm.NumMesa = %s
        """, [p_clean, m_clean])
        fila = cursor.fetchone()

        if not fila:
            cursor.execute("""
                INSERT INTO ControlMesas (PVenta, NumMesa, Pc, Usuario, Status)
                VALUES (%s, %s, %s, %s, 1)
            """, [p_clean, m_clean, pc_clean, u_clean])
            cache.set(key, pc_clean, timeout=_get_mesa_lock_ttl())
            return {'ok': True, 'retomada': False}

        status_int = _parse_control_status(fila[0])
        pc_actual = str(fila[1] or '').strip()

        if status_int == 0:
            cursor.execute("""
                UPDATE ControlMesas
                SET Status = 1, Usuario = %s, Pc = %s
                WHERE PVenta = %s AND NumMesa = %s
            """, [u_clean, pc_clean, p_clean, m_clean])
            cache.set(key, pc_clean, timeout=_get_mesa_lock_ttl())
            return {'ok': True, 'retomada': False}

        if pc_actual == pc_clean or _es_bloqueo_retomable(pc_actual, fila[2], u_clean):
            cursor.execute("""
                UPDATE ControlMesas
                SET Status = 1, Usuario = %s, Pc = %s
                WHERE PVenta = %s AND NumMesa = %s
            """, [u_clean, pc_clean, p_clean, m_clean])
            cache.set(key, pc_clean, timeout=_get_mesa_lock_ttl())
            return {'ok': True, 'retomada': True}

        nombre_usuario = (
            str(fila[3] or '').strip()
            or str(fila[2] or '').strip()
            or 'otro usuario'
        )
        return {
            'ok': False,
            'usuario_bloqueo': nombre_usuario,
            'es_web': pc_actual.startswith('WEB_'),
        }


def renovar_bloqueo_mesa(punto, numero_mesa, pc_id):
    """Renueva el TTL del heartbeat en caché si `pc_id` mantiene el bloqueo activo."""
    p_clean = str(punto or '').strip()[:5]
    m_clean = str(numero_mesa or '').strip()[:4]
    pc_clean = str(pc_id or '').strip()[:20]
    if not p_clean or not m_clean or not pc_clean.startswith('WEB_'):
        return False

    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT TOP 1 Pc
            FROM ControlMesas
            WHERE PVenta = %s AND NumMesa = %s AND Status = 1
        """, [p_clean, m_clean])
        fila = cursor.fetchone()

    if not fila or str(fila[0] or '').strip() != pc_clean:
        return False

    cache.set(_mesa_lock_cache_key(p_clean, m_clean), pc_clean, timeout=_get_mesa_lock_ttl())
    return True


def liberar_bloqueo_mesa(punto, numero_mesa, pc_id):
    """Libera (`Status = 0`) el bloqueo de una mesa si pertenece a la sesión web indicada."""
    p_clean = str(punto or '').strip()[:5]
    m_clean = str(numero_mesa or '').strip()[:4]
    pc_clean = str(pc_id or '').strip()[:20]
    if not p_clean or not m_clean or not pc_clean.startswith('WEB_'):
        return False

    with connection.cursor() as cursor:
        cursor.execute("""
            UPDATE ControlMesas
            SET Status = 0
            WHERE PVenta = %s AND NumMesa = %s AND Pc = %s AND Status = 1
        """, [p_clean, m_clean, pc_clean])
        liberada = bool((cursor.rowcount or 0) > 0)

    key = _mesa_lock_cache_key(p_clean, m_clean)
    if cache.get(key) in (None, pc_clean):
        cache.delete(key)
    return liberada


@transaction.atomic
def liberar_bloqueos_sesion(pc_id):
    """Libera todas las mesas bloqueadas en `ControlMesas` por una sesión web (`WEB_*`)."""
    pc_clean = str(pc_id or '').strip()[:20]
    if not pc_clean.startswith('WEB_'):
        return 0

    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT PVenta, NumMesa
            FROM ControlMesas
            WHERE Status = 1 AND Pc = %s
        """, [pc_clean])
        filas = cursor.fetchall()
        if not filas:
            return 0

        cursor.execute("""
            UPDATE ControlMesas
            SET Status = 0
            WHERE Status = 1 AND Pc = %s
        """, [pc_clean])

    for fila in filas:
        p_bd = str(fila[0] or '').strip()
        m_bd = str(fila[1] or '').strip()
        if p_bd and m_bd:
            key = _mesa_lock_cache_key(p_bd, m_bd)
            if cache.get(key) in (None, pc_clean):
                cache.delete(key)

    return len(filas)


def verificar_bloqueo_activo_mesa(punto, numero_mesa, pc_id, requerir_propio=True):
    """Valida si `pc_id` conserva permiso para operar sobre una mesa.

    Con `requerir_propio=True` exige `Status = 1` y `Pc == pc_id`.
    Con `requerir_propio=False` permite operar solo si otro `Pc` no la tiene bloqueada.
    """
    p_clean = str(punto or '').strip()[:5]
    m_clean = str(numero_mesa or '').strip()[:4]
    pc_clean = str(pc_id or '').strip()[:20]
    if not p_clean or not m_clean:
        return False

    liberar_bloqueos_web_expirados(punto=p_clean, numero_mesa=m_clean)

    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT TOP 1 Status, Pc
            FROM ControlMesas
            WHERE PVenta = %s AND NumMesa = %s
        """, [p_clean, m_clean])
        fila = cursor.fetchone()

    if not fila:
        return not requerir_propio

    status_int = _parse_control_status(fila[0])
    pc_actual = str(fila[1] or '').strip()

    if requerir_propio:
        return bool(pc_clean.startswith('WEB_') and status_int == 1 and pc_actual == pc_clean)

    return not (status_int == 1 and pc_actual != pc_clean)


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


def getEstadoMesas(codigoPunto, usuario_actual_id=None):
    """Obtiene el estado consolidado de todas las mesas de un punto de venta.
    
    Refactorizado para usar múltiples consultas simples en lugar de un JOIN complejo,
    mejorando el rendimiento y evitando bloqueos en escenarios con muchas mesas libres.

    Args:
        codigoPunto (str): El código del punto de venta a consultar.
        usuario_actual_id (int | str | None): ID del usuario autenticado para calcular
                                              si puede retomar un bloqueo propio `WEB_*`.

    Returns:
        list[dict]: Una lista de diccionarios, cada uno representando el estado
                    de una mesa con detalles como 'numero', 'estado', 'total', etc.
    """
    liberar_bloqueos_web_expirados(punto=codigoPunto)

    with connection.cursor() as cursor:
        # 1. Obtener todas las mesas base para el punto de venta.
        cursor.execute("SELECT Mesa FROM Mesas WHERE Punto = %s ORDER BY LEN(Mesa), Mesa", [codigoPunto])
        # Inicializar cada mesa con su estado por defecto 'libre'.
        mesas_dict = {
            fila[0].strip(): {
                'numero': fila[0].strip(), 'estado': 'libre', 'total': 0,
                'bloqueada': False, 'usuarioBloqueo': '', 'puedeRetomar': False,
                'nombreGarzon': '', 'cubiertos': 0, 'fecha': '', 'hora': '',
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
                cm.NumMesa, u.Nombre AS UsuarioBloqueo, cm.Usuario, cm.Pc
            FROM ControlMesas cm
            LEFT JOIN Usuarios u ON cm.Usuario = u.Id
            WHERE cm.PVenta = %s AND cm.Status = 1
        """
        cursor.execute(sql_bloqueos, [codigoPunto])
        for fila in cursor.fetchall():
            mesa_num = fila[0].strip()
            if mesa_num in mesas_dict:
                nombre_bloq = fila[1].strip() if fila[1] else ''
                usuario_bloq_id = fila[2] if len(fila) > 2 else None
                pc_bloq = fila[3] if len(fila) > 3 else ''
                if not nombre_bloq and usuario_bloq_id:
                    nombre_bloq = str(usuario_bloq_id).strip()
                mesas_dict[mesa_num]['bloqueada'] = True
                mesas_dict[mesa_num]['usuarioBloqueo'] = nombre_bloq
                mesas_dict[mesa_num]['puedeRetomar'] = _es_bloqueo_retomable(
                    pc_bloq, usuario_bloq_id, usuario_actual_id
                )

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


def verificar_estado_ocupacion(punto, numero, pc_id=None, usuario_actual_id=None):
    """Verifica bloqueo activo y si una mesa activa está vacía (sin consumos).

    Primero expira bloqueos `WEB_*` vencidos. Luego comprueba si la mesa está
    bloqueada por otra estación en `ControlMesas` y si tiene un folio activo
    con productos registrados en `Consumos`.

    Args:
        punto (str): El código del punto de venta.
        numero (str): El número de la mesa.
        pc_id (str | None): Identificador `web_pc_id` de la sesión actual.
        usuario_actual_id (int | str | None): ID del usuario autenticado para evaluar
                                              si puede retomar un bloqueo propio `WEB_*`.

    Returns:
        dict | None: Diccionario con 'folio', 'vacia', 'bloqueada', 'usuario_bloqueo'
                     y 'puede_retomar', o None si la mesa no tiene cuenta ni bloqueo activo.
    """
    liberar_bloqueos_web_expirados(punto=punto, numero_mesa=numero)

    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT TOP 1 cm.Pc, u.Nombre, cm.Usuario
            FROM ControlMesas cm
            LEFT JOIN Usuarios u ON cm.Usuario = u.Id
            WHERE cm.PVenta = %s AND cm.NumMesa = %s AND cm.Status = 1
        """, [punto, numero])
        fila_bloq = cursor.fetchone()

        cursor.execute("SELECT Folio FROM CtasMesas WHERE Punto = %s AND Mesa = %s AND Status = '0'", [punto, numero])
        fila_folio = cursor.fetchone()
        folio = fila_folio[0] if fila_folio else None

        if fila_bloq:
            pc_bd = str(fila_bloq[0] or '').strip()
            pc_solicitante = str(pc_id or '').strip()
            if not pc_solicitante or pc_bd != pc_solicitante:
                nombre_bloq = (
                    str(fila_bloq[1] or '').strip()
                    or str(fila_bloq[2] or '').strip()
                    or 'otro usuario'
                )
                return {
                    'folio': folio,
                    'vacia': False,
                    'bloqueada': True,
                    'usuario_bloqueo': nombre_bloq,
                    'puede_retomar': _es_bloqueo_retomable(pc_bd, fila_bloq[2], usuario_actual_id),
                }

        if not fila_folio:
            return None

        cursor.execute("SELECT COUNT(*) FROM Consumos WHERE Folio = %s AND Status = '0' AND (sw IS NULL OR sw = '' OR sw = '0')", [folio])
        tiene_productos = cursor.fetchone()[0] > 0

        return {
            'folio': folio,
            'vacia': not tiene_productos,
            'bloqueada': False,
            'usuario_bloqueo': '',
            'puede_retomar': False,
        }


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
