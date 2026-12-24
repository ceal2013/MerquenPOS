"""Servicios de consumos, menús armables, notas, subcuentas y traspasos."""

from django.db import connection, transaction

from .auth import obtener_turno_activo
from .catalogo import obtener_precio_producto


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
