"""Servicios de autenticación, usuarios, turno activo y diagnóstico de BD."""

from django.db import connection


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


def verificar_conexion_db():
    """Healthcheck mínimo: ejecuta SELECT 1. Propaga la excepción si la BD no responde."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
        cursor.fetchone()
