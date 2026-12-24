"""Servicios de despacho y envío de comandas a áreas de preparación."""

from collections import defaultdict

from django.db import connection, transaction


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
