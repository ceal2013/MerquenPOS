from django.shortcuts import render, redirect
from django.contrib import messages
from django.views.decorators.cache import never_cache
from django.http import JsonResponse
from django.urls import reverse
import json
import logging

from . import services
from MerquenPOS.decorators import custom_login_required, obtener_web_pc_id

logger = logging.getLogger(__name__)


def _extraer_punto_mesa(meta, data=None, fallback_punto='', fallback_mesa=''):
    """Obtiene `(punto, mesa)` priorizando los metadatos validados de `CtasMesas`."""
    punto = ''
    mesa = ''
    if isinstance(meta, dict):
        punto = str(meta.get('punto') or '').strip()
        mesa = str(meta.get('mesa') or '').strip()
    if not punto and isinstance(data, dict):
        punto = str(data.get('punto') or '').strip()
    if not mesa and isinstance(data, dict):
        mesa = str(data.get('mesa') or '').strip()
    if not punto:
        punto = str(fallback_punto or '').strip()
    if not mesa:
        mesa = str(fallback_mesa or '').strip()
    return punto, mesa


def _lock_lost_response(mensaje='Se perdió el bloqueo exclusivo de la mesa.'):
    """Retorna HTTP 409 estandarizado cuando la sesión ya no posee la mesa."""
    return JsonResponse(
        {'status': 'lock_lost', 'error': mensaje, 'message': mensaje},
        status=409,
    )


def _method_not_allowed(allowed='POST'):
    """Retorna respuesta HTTP 405 estandarizada indicando el método permitido."""
    response = JsonResponse(
        {'status': 'error', 'message': 'Método HTTP no permitido.'},
        status=405,
    )
    response['Allow'] = allowed
    return response


def _parse_json_post(request):
    """Valida método POST y deserializa un cuerpo JSON en diccionario."""
    if request.method != 'POST':
        return None, _method_not_allowed('POST')
    if not request.body:
        return None, JsonResponse({'status': 'error', 'message': 'Payload JSON vacío o faltante.'}, status=400)
    try:
        data = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None, JsonResponse({'status': 'error', 'message': 'Payload JSON inválido.'}, status=400)
    if not isinstance(data, dict):
        return None, JsonResponse({'status': 'error', 'message': 'El cuerpo JSON debe ser un objeto.'}, status=400)
    return data, None

# =====================================================================
# 1. VISTAS PRINCIPALES (PANTALLAS)
# =====================================================================

@custom_login_required
@never_cache
def seleccion_mesas_view(request):
    """
    ========================================================
    PANTALLA: PLANO DE MESAS
    Muestra los Puntos de Venta y sus respectivas mesas.
    ========================================================
    """
    usuario = request.session['usuario_activo']
    web_pc_id = obtener_web_pc_id(request)
    services.liberar_bloqueos_sesion(web_pc_id)
    puntos_bd = services.getPuntosVenta()
    
    if not puntos_bd:
        return render(request, 'POS/mesas.html', {'error': 'No hay puntos de venta configurados.'})

    # Mejora de rendimiento: Cargamos inicialmente solo las mesas del primer punto de venta.
    # Las mesas de los otros puntos se cargarán dinámicamente con AJAX al hacer clic en su pestaña.
    puntos_con_mesas = []
    if puntos_bd:
        # Cargamos el primero
        primer_punto = puntos_bd[0]
        mesas_primer_punto = services.getEstadoMesas(
            primer_punto['codigo'], usuario_actual_id=usuario['id']
        )
        puntos_con_mesas.append({
            'codigo': primer_punto['codigo'],
            'nombre': primer_punto['nombre'],
            'mesas': mesas_primer_punto
        })
        # Los demás se agregan vacíos, para ser llenados por JS
        for punto in puntos_bd[1:]:
            puntos_con_mesas.append({
                'codigo': punto['codigo'],
                'nombre': punto['nombre'],
                'mesas': [] # Se cargará con AJAX
        })

    datos_turno = services.obtener_turno_activo()

    return render(request, 'POS/mesas.html', {
        'usuario': usuario,
        'puntos_con_mesas': puntos_con_mesas,
        'nombre_local': request.session.get('nombre_local', 'Restaurante'),
        'fecha_proceso': datos_turno['fecha'],
        'turno_activo': datos_turno['turno_texto']
    })


@never_cache
@custom_login_required
def abrir_mesa_view(request, punto, numero):
    """
    ========================================================
    LÓGICA: LA PUERTA DE ENTRADA A LA MESA (Doble Clic)
    Decide a dónde enviar al usuario dependiendo del Status.
    ========================================================
    """
    usuario = request.session['usuario_activo']
    web_pc_id = obtener_web_pc_id(request)
    
    # 1. Verificamos si la mesa YA tiene una cuenta abierta (Status = '0')
    folio_activo = services.obtener_cuenta_activa(punto, numero)
    
    if folio_activo:
        try:
            services.validar_acceso_folio(folio_activo, usuario, punto=punto, numero_mesa=numero)
        except (PermissionError, ValueError) as err:
            messages.error(request, str(err))
            return redirect('seleccion_mesas')

        # LÓGICA DE NEGOCIO: "Mesas Fantasmas"
        tiene_consumos = services.verificar_tiene_consumos(folio_activo)
        
        if not tiene_consumos:
            if request.method == 'POST':
                if request.POST.get('accion') == 'anular':
                    if not services.verificar_bloqueo_activo_mesa(punto, numero, web_pc_id, requerir_propio=False):
                        messages.warning(request, f"La Mesa {numero} está siendo utilizada en otro dispositivo.")
                        return redirect('seleccion_mesas')
                    try:
                        services.anular_cuenta(folio_activo, permitir_con_consumos=False)
                        services.liberar_bloqueo_mesa(punto, numero, web_pc_id)
                    except ValueError as ve:
                        messages.error(request, str(ve))
                    return redirect('seleccion_mesas')
                return redirect('comanda', punto=punto, numero=numero, folio=folio_activo)
            
            # La confirmación de anulación se gestiona vía modal en mesas.html.
            return redirect('seleccion_mesas')
            
        # Si la mesa está abierta Y TIENE PRODUCTOS, entra directo a la comanda
        return redirect('comanda', punto=punto, numero=numero, folio=folio_activo)

    # 2. LÓGICA DE MESA LIBRE: Si envían los cubiertos (POST), adquirimos bloqueo y creamos la cuenta
    if request.method == 'POST':
        cubiertos = request.POST.get('cubiertos', 1)
        id_usuario = usuario['id']
        bloqueo = services.adquirir_bloqueo_mesa(punto, numero, id_usuario, web_pc_id)
        if not bloqueo.get('ok'):
            usuario_bloq = bloqueo.get('usuario_bloqueo') or 'otro usuario'
            messages.warning(request, f"MESA OCUPADA: siendo utilizada por {usuario_bloq}.")
            return redirect('seleccion_mesas')
        try:
            nuevo_folio = services.crear_nueva_cuenta(punto, numero, id_usuario, cubiertos)
        except ValueError as ve:
            services.liberar_bloqueo_mesa(punto, numero, web_pc_id)
            messages.error(request, str(ve))
            return redirect('seleccion_mesas')
        except Exception:
            services.liberar_bloqueo_mesa(punto, numero, web_pc_id)
            raise
        return redirect('comanda', punto=punto, numero=numero, folio=nuevo_folio)

    # 3. El ingreso de cubiertos se gestiona vía modal táctil en mesas.html.
    return redirect('seleccion_mesas')


@never_cache
@custom_login_required
def comanda_view(request, punto, numero, folio):
    """
    ========================================================
    PANTALLA: TOMA DE PEDIDOS (COMANDA)
    Carga todos los datos necesarios para operar el lado cliente.
    ========================================================
    """
    usuario = request.session['usuario_activo']
    try:
        services.validar_acceso_folio(folio, usuario, punto=punto, numero_mesa=numero)
    except (PermissionError, ValueError) as err:
        messages.error(request, str(err))
        return redirect('seleccion_mesas')

    web_pc_id = obtener_web_pc_id(request)
    bloqueo = services.adquirir_bloqueo_mesa(punto, numero, usuario['id'], web_pc_id)
    if not bloqueo.get('ok'):
        usuario_bloq = bloqueo.get('usuario_bloqueo') or 'otro usuario'
        messages.warning(
            request,
            f"La Mesa {numero} está siendo utilizada por {usuario_bloq} en otro dispositivo.",
        )
        return redirect('seleccion_mesas')

    datos_turno = services.obtener_turno_activo()
    
    familias = services.get_familias_punto(punto)

    # Mejora de rendimiento y simplificación:
    # 1. Se obtiene el nombre del punto con una consulta específica en lugar de traerlos todos.
    # 2. Se agrupan 3 consultas (cubiertos, garzón, cuentas) en una sola llamada.
    nombre_punto = services.get_punto_nombre(punto)
    detalles_cuenta = services.obtener_detalles_cuenta(folio)
    consumos_previos = services.obtener_consumos_mesa(folio)

    return render(request, 'POS/comanda.html', {
        'punto': punto,
        'numero': numero,
        'folio': folio,
        'cubiertos': detalles_cuenta['cubiertos'],
        'familias': familias,
        'consumos_previos': consumos_previos,
        'cuentas_activas': detalles_cuenta['cuentas_activas'],
        'usuario': usuario,
        'nombre_garzon': detalles_cuenta['nombre_garzon'],
        'fecha_proceso': datos_turno['fecha'],
        'turno_activo': datos_turno['turno_texto'],
        'nombre_local': request.session.get('nombre_local', 'Restaurante'),
        'nombre_punto': nombre_punto
    })


# =====================================================================
# 2. ENDPOINTS AJAX - CARGA DINÁMICA DEL MENÚ (GET)
# =====================================================================

@custom_login_required
def api_get_mesas_punto(request, punto):
    """Devuelve el estado de las mesas para un punto de venta específico en formato JSON."""
    if request.method != 'GET':
        return _method_not_allowed('GET')
    usuario = request.session['usuario_activo']
    mesas = services.getEstadoMesas(punto, usuario_actual_id=usuario['id'])
    return JsonResponse({'mesas': mesas})


@custom_login_required
def api_get_grupos(request, punto, clase):
    """Devuelve los Grupos de una Familia en formato JSON para no recargar la página"""
    if request.method != 'GET':
        return _method_not_allowed('GET')
    grupos = services.get_grupos_punto(punto, clase)
    return JsonResponse({'grupos': grupos})

@custom_login_required
def api_get_productos(request, punto, clase, grupo):
    """Devuelve los Platos de un Grupo consultando precios según el Punto de Venta"""
    if request.method != 'GET':
        return _method_not_allowed('GET')
    productos = services.get_productos_grupo(punto, clase, grupo)
    return JsonResponse({'productos': productos})

@custom_login_required
def api_opciones_menu(request, clase, grupo, producto):
    """Devuelve las opciones configuradas para un producto de tipo Menú."""
    if request.method != 'GET':
        return _method_not_allowed('GET')
    opciones = services.obtener_opciones_menu(clase, grupo, producto)
    
    if not opciones:
        # Si no hay opciones, se devuelve un indicador para que el frontend lo sepa.
        return JsonResponse({'sin_opciones': True, 'opciones': {}})
        
    return JsonResponse({'sin_opciones': False, 'opciones': opciones})

@custom_login_required
def api_buscar_productos(request):
    """
    Busca productos por nombre y devuelve una lista en formato JSON.
    Recibe los parámetros 'q' (término de búsqueda) y 'punto' (punto de venta).
    """
    if request.method != 'GET':
        return _method_not_allowed('GET')
    termino = request.GET.get('q', '')
    punto = request.GET.get('punto', '')

    if not termino or not punto:
        return JsonResponse({'productos': []})

    productos = services.buscar_productos_por_nombre(punto, termino)
    return JsonResponse({'productos': productos})

# =====================================================================
# 3. ENDPOINTS AJAX - ACCIONES DEL TICKET Y LA BD (POST)
# =====================================================================

@custom_login_required
def api_agregar_ticket(request):
    """Agrega un producto o un paquete de menú a la comanda."""
    data, error_resp = _parse_json_post(request)
    if error_resp:
        return error_resp

    try:
        folio = data.get('folio')
        punto = data.get('punto')
        cuenta = str(data.get('cuenta', '1')).strip() or '1'
        usuario = request.session['usuario_activo']
        usuario_id = usuario['id']

        if not folio or not punto:
            return JsonResponse({'status': 'error', 'message': 'Faltan datos requeridos (folio, punto).'}, status=400)

        producto_padre = data.get('producto_padre')
        opciones = data.get('opciones', [])

        if not producto_padre:
            if 'producto' in data and 'clase' in data and 'grupo' in data:
                producto_padre = {
                    'producto': data.get('producto'),
                    'clase': data.get('clase'),
                    'grupo': data.get('grupo'),
                    'precio': data.get('precio'),
                    'cantidad': data.get('cantidad'),
                    'nota': data.get('nota', '')
                }
            else:
                return JsonResponse({'status': 'error', 'message': 'El formato de datos del producto es incorrecto.'}, status=400)

        if not isinstance(producto_padre, dict) or not all(
            producto_padre.get(k) not in (None, '') for k in ('producto', 'clase', 'grupo', 'cantidad')
        ):
            return JsonResponse({'status': 'error', 'message': 'Datos del producto incompletos.'}, status=400)

        if not isinstance(opciones, list):
            return JsonResponse({'status': 'error', 'message': 'El campo opciones debe ser una lista.'}, status=400)
        for op in opciones:
            if not isinstance(op, dict) or not all(
                op.get(k) not in (None, '') for k in ('producto', 'clase', 'grupo', 'cantidad')
            ):
                return JsonResponse({'status': 'error', 'message': 'Formato inválido en las opciones del menú.'}, status=400)

        meta = services.validar_acceso_folio(folio, usuario, punto=punto)
        punto_bd, mesa_bd = _extraer_punto_mesa(meta, data, fallback_punto=punto)
        web_pc_id = obtener_web_pc_id(request)
        if not services.verificar_bloqueo_activo_mesa(punto_bd, mesa_bd, web_pc_id):
            return _lock_lost_response()

        resultado = services.agregar_producto_consumo(
            folio=folio, punto=punto, cuenta=cuenta, usuario_id=usuario_id,
            producto_padre=producto_padre, opciones=opciones
        )
        services.renovar_bloqueo_mesa(punto_bd, mesa_bd, web_pc_id)
        respuesta = {'status': 'ok'}
        if isinstance(resultado, dict):
            respuesta.update(resultado)
        return JsonResponse(respuesta)
    except PermissionError as pe:
        return JsonResponse({'status': 'error', 'message': str(pe)}, status=403)
    except (ValueError, TypeError) as ve:
        return JsonResponse({'status': 'error', 'message': str(ve)}, status=400)
    except Exception:
        logger.exception("Error inesperado en api_agregar_ticket")
        return JsonResponse({'status': 'error', 'message': 'Ocurrió un error interno al agregar el producto.'}, status=500)

@custom_login_required
def api_agregar_opciones_menu(request):
    """Agrega opciones de menú a un producto 'padre' ya existente en la comanda."""
    data, error_resp = _parse_json_post(request)
    if error_resp:
        return error_resp

    try:
        folio = data.get('folio')
        punto = data.get('punto')
        cuenta = str(data.get('cuenta', '1')).strip() or '1'
        indice_padre = data.get('indice_padre')
        opciones = data.get('opciones', [])
        usuario = request.session['usuario_activo']
        usuario_id = usuario['id']

        if not all([folio, punto, indice_padre, opciones]):
            return JsonResponse({'status': 'error', 'message': 'Faltan datos requeridos (folio, punto, indice_padre, opciones).'}, status=400)

        if not isinstance(opciones, list) or len(opciones) == 0:
            return JsonResponse({'status': 'error', 'message': 'Debe indicar al menos una opción de menú.'}, status=400)
        for op in opciones:
            if not isinstance(op, dict) or not all(
                op.get(k) not in (None, '') for k in ('producto', 'clase', 'grupo', 'cantidad')
            ):
                return JsonResponse({'status': 'error', 'message': 'Formato inválido en las opciones del menú.'}, status=400)

        meta = services.validar_acceso_folio(folio, usuario, punto=punto)
        punto_bd, mesa_bd = _extraer_punto_mesa(meta, data, fallback_punto=punto)
        web_pc_id = obtener_web_pc_id(request)
        if not services.verificar_bloqueo_activo_mesa(punto_bd, mesa_bd, web_pc_id):
            return _lock_lost_response()

        resultado = services.agregar_opciones_a_menu_existente(
            folio=folio,
            punto=punto,
            cuenta=cuenta,
            usuario_id=usuario_id,
            indice_padre=indice_padre,
            opciones=opciones
        )
        services.renovar_bloqueo_mesa(punto_bd, mesa_bd, web_pc_id)
        respuesta = {'status': 'ok'}
        if isinstance(resultado, dict):
            respuesta.update(resultado)
        return JsonResponse(respuesta)
    except PermissionError as pe:
        return JsonResponse({'status': 'error', 'message': str(pe)}, status=403)
    except (ValueError, TypeError) as ve:
        return JsonResponse({'status': 'error', 'message': str(ve)}, status=400)
    except Exception:
        logger.exception("Error inesperado en api_agregar_opciones_menu")
        return JsonResponse({'status': 'error', 'message': 'Ocurrió un error interno al agregar las opciones del menú.'}, status=500)

@custom_login_required
def api_crear_cuenta(request):
    """Llama al servicio para clonar la CtasMesas y retorna el nuevo número."""
    data, error_resp = _parse_json_post(request)
    if error_resp:
        return error_resp

    try:
        folio = data.get('folio')
        if not folio:
            return JsonResponse({'status': 'error', 'message': 'Falta el folio.'}, status=400)
        meta = services.validar_acceso_folio(folio, request.session['usuario_activo'])
        punto_bd, mesa_bd = _extraer_punto_mesa(meta, data)
        web_pc_id = obtener_web_pc_id(request)
        if not services.verificar_bloqueo_activo_mesa(punto_bd, mesa_bd, web_pc_id):
            return _lock_lost_response()
        nueva_cuenta = services.crear_cuenta_extra(folio)
        services.renovar_bloqueo_mesa(punto_bd, mesa_bd, web_pc_id)
        return JsonResponse({'status': 'ok', 'nueva_cuenta': nueva_cuenta})
    except PermissionError as pe:
        return JsonResponse({'status': 'error', 'message': str(pe)}, status=403)
    except (ValueError, TypeError) as ve:
        return JsonResponse({'status': 'error', 'message': str(ve)}, status=400)
    except Exception:
        logger.exception("Error en api_crear_cuenta")
        return JsonResponse({'status': 'error', 'message': 'No se pudo crear la sub-cuenta.'}, status=500)

@custom_login_required
def api_mover_producto(request):
    """Llama al servicio para actualizar el campo Cuenta en Consumos usando el Indice."""
    data, error_resp = _parse_json_post(request)
    if error_resp:
        return error_resp

    try:
        folio = data.get('folio')
        indice = data.get('indice')
        destino = data.get('cuenta_destino')

        if not folio or indice in (None, '') or not str(destino or '').strip():
            return JsonResponse({'status': 'error', 'message': 'Faltan datos requeridos (folio, indice, cuenta_destino).'}, status=400)

        meta = services.validar_acceso_folio(folio, request.session['usuario_activo'])
        punto_bd, mesa_bd = _extraer_punto_mesa(meta, data)
        web_pc_id = obtener_web_pc_id(request)
        if not services.verificar_bloqueo_activo_mesa(punto_bd, mesa_bd, web_pc_id):
            return _lock_lost_response()
        services.mover_producto_cuenta(folio, indice, destino)
        services.renovar_bloqueo_mesa(punto_bd, mesa_bd, web_pc_id)
        return JsonResponse({'status': 'ok'})
    except PermissionError as pe:
        return JsonResponse({'status': 'error', 'message': str(pe)}, status=403)
    except (ValueError, TypeError) as ve:
        return JsonResponse({'status': 'error', 'message': str(ve)}, status=400)
    except Exception:
        logger.exception("Error en api_mover_producto")
        return JsonResponse({'status': 'error', 'message': 'No se pudo mover el producto.'}, status=500)


@custom_login_required
def api_borrar_ticket(request):
    """
    Borra el producto o menú no comandado usando identificadores reales
    (`indice_menu` o `subindice`) o la clave compuesta por compatibilidad.
    """
    data, error_resp = _parse_json_post(request)
    if error_resp:
        return error_resp

    try:
        folio = data.get('folio')
        producto = data.get('producto')
        clase = data.get('clase')
        grupo = data.get('grupo')
        cuenta = str(data.get('cuenta', '1')).strip() or '1'
        nota = data.get('nota', '')
        subindice = data.get('subindice')
        indice_menu = data.get('indice_menu')

        tiene_clave_compuesta = all(v not in (None, '') for v in (producto, clase, grupo))
        if not folio or (indice_menu in (None, '') and subindice in (None, '') and not tiene_clave_compuesta):
            return JsonResponse({'status': 'error', 'message': 'Faltan datos requeridos para eliminar el producto.'}, status=400)

        meta = services.validar_acceso_folio(folio, request.session['usuario_activo'])
        punto_bd, mesa_bd = _extraer_punto_mesa(meta, data)
        web_pc_id = obtener_web_pc_id(request)
        if not services.verificar_bloqueo_activo_mesa(punto_bd, mesa_bd, web_pc_id):
            return _lock_lost_response()
        services.borrar_producto_consumo(
            folio=folio,
            producto=producto,
            clase=clase,
            grupo=grupo,
            cuenta=cuenta,
            nota=nota,
            subindice=None if subindice in (None, '') else subindice,
            indice_menu=None if indice_menu in (None, '') else indice_menu,
        )
        services.renovar_bloqueo_mesa(punto_bd, mesa_bd, web_pc_id)
        return JsonResponse({'status': 'ok'})
    except PermissionError as pe:
        return JsonResponse({'status': 'error', 'message': str(pe)}, status=403)
    except (ValueError, TypeError) as ve:
        return JsonResponse({'status': 'error', 'message': str(ve)}, status=400)
    except Exception:
        logger.exception("Error en api_borrar_ticket")
        return JsonResponse({'status': 'error', 'message': 'No se pudo eliminar el producto.'}, status=500)


@custom_login_required
def api_comandar_ticket(request):
    """
    Al dar clic en "Confirmar", despacha los productos pendientes y marca Flag = '1'.
    """
    data, error_resp = _parse_json_post(request)
    if error_resp:
        return error_resp

    try:
        folio = data.get('folio')
        if not folio:
            return JsonResponse({'status': 'error', 'message': 'Falta el folio.'}, status=400)

        meta = services.validar_acceso_folio(folio, request.session['usuario_activo'])
        punto_bd, mesa_bd = _extraer_punto_mesa(meta, data)
        web_pc_id = obtener_web_pc_id(request)
        if not services.verificar_bloqueo_activo_mesa(punto_bd, mesa_bd, web_pc_id):
            return _lock_lost_response()
        services.comandar_ticket(folio)
        services.liberar_bloqueo_mesa(punto_bd, mesa_bd, web_pc_id)
        return JsonResponse({'status': 'ok'})
    except PermissionError as pe:
        return JsonResponse({'status': 'error', 'message': str(pe)}, status=403)
    except (ValueError, TypeError) as ve:
        return JsonResponse({'status': 'error', 'message': str(ve)}, status=400)
    except Exception:
        logger.exception("Error en api_comandar_ticket")
        return JsonResponse({'status': 'error', 'message': 'No se pudo comandar el pedido.'}, status=500)


@custom_login_required
def api_anular_ticket(request):
    """
    Anula una cuenta. Si existen consumos, exige privilegios de Admin o Supervisor.
    """
    data, error_resp = _parse_json_post(request)
    if error_resp:
        return error_resp

    try:
        folio = data.get('folio')
        if not folio:
            return JsonResponse({'status': 'error', 'message': 'Falta el folio.'}, status=400)

        usuario = request.session.get('usuario_activo', {})
        meta = services.validar_acceso_folio(folio, usuario)
        punto_bd, mesa_bd = _extraer_punto_mesa(meta, data)
        web_pc_id = obtener_web_pc_id(request)
        if not services.verificar_bloqueo_activo_mesa(punto_bd, mesa_bd, web_pc_id):
            return _lock_lost_response()
        es_autorizado = str(usuario.get('es_admin', '')).strip().upper() == 'S' or str(usuario.get('es_supervisor', '')).strip().upper() == 'S'
        
        services.anular_cuenta(folio, permitir_con_consumos=es_autorizado)
        services.liberar_bloqueo_mesa(punto_bd, mesa_bd, web_pc_id)
        return JsonResponse({'status': 'ok'})
    except PermissionError as pe:
        return JsonResponse({'status': 'error', 'message': str(pe)}, status=403)
    except ValueError as ve:
        return JsonResponse({'status': 'error', 'message': str(ve)}, status=403)
    except Exception:
        logger.exception("Error en api_anular_ticket")
        return JsonResponse({'status': 'error', 'message': 'No se pudo anular la cuenta.'}, status=500)

@custom_login_required
def api_actualizar_cubiertos(request):
    """
    Recibe la orden desde el Modal de la comanda para actualizar 
    la cantidad de cubiertos en tiempo real.
    """
    data, error_resp = _parse_json_post(request)
    if error_resp:
        return error_resp

    try:
        folio = data.get('folio')
        cubiertos = data.get('cubiertos')
        if not folio or cubiertos is None:
            return JsonResponse({'status': 'error', 'message': 'Faltan datos requeridos (folio, cubiertos).'}, status=400)
        
        meta = services.validar_acceso_folio(folio, request.session['usuario_activo'])
        punto_bd, mesa_bd = _extraer_punto_mesa(meta, data)
        web_pc_id = obtener_web_pc_id(request)
        if not services.verificar_bloqueo_activo_mesa(punto_bd, mesa_bd, web_pc_id):
            return _lock_lost_response()
        services.actualizar_cubiertos_cuenta(folio, cubiertos)
        services.renovar_bloqueo_mesa(punto_bd, mesa_bd, web_pc_id)
        return JsonResponse({'status': 'ok'})
    except PermissionError as pe:
        return JsonResponse({'status': 'error', 'message': str(pe)}, status=403)
    except (ValueError, TypeError) as ve:
        return JsonResponse({'status': 'error', 'message': str(ve)}, status=400)
    except Exception:
        logger.exception("Error en api_actualizar_cubiertos")
        return JsonResponse({'status': 'error', 'message': 'No se pudieron actualizar los cubiertos.'}, status=500)

@custom_login_required
def api_verificar_mesa_vacia(request, punto, numero):
    """Devuelve JSON indicando si la mesa está vacía, para decidir si mostrar Modal de Anulación."""
    if request.method != 'GET':
        return _method_not_allowed('GET')

    usuario = request.session['usuario_activo']
    web_pc_id = obtener_web_pc_id(request)
    estado = services.verificar_estado_ocupacion(
        punto, numero, pc_id=web_pc_id, usuario_actual_id=usuario['id']
    )
    if not estado:
        return JsonResponse({'error': 'Mesa no activa'}, status=404)

    if estado.get('bloqueada'):
        return JsonResponse({
            'bloqueada': True,
            'usuario_bloqueo': estado.get('usuario_bloqueo') or 'otro usuario',
            'puede_retomar': bool(estado.get('puede_retomar', False)),
        })

    try:
        services.validar_acceso_folio(estado['folio'], usuario, punto=punto, numero_mesa=numero)
    except PermissionError as pe:
        return JsonResponse({'status': 'error', 'message': str(pe)}, status=403)
    
    # Generamos la URL de la comanda para que JS sepa a dónde redirigir
    url_comanda = reverse('comanda', args=[punto, numero, estado['folio']])
    
    return JsonResponse({
        'bloqueada': False,
        'vacia': estado['vacia'],
        'url_comanda': url_comanda,
        'folio': estado['folio']
    })

@custom_login_required
def api_anular_mesa(request):
    """Recibe la orden del Modal para anular el folio completo (solo mesas sin consumo)."""
    data, error_resp = _parse_json_post(request)
    if error_resp:
        return error_resp

    try:
        folio = data.get('folio')
        if not folio:
            return JsonResponse({'status': 'error', 'message': 'Falta el folio.'}, status=400)

        meta = services.validar_acceso_folio(folio, request.session['usuario_activo'])
        punto_bd, mesa_bd = _extraer_punto_mesa(meta, data)
        web_pc_id = obtener_web_pc_id(request)
        if not services.verificar_bloqueo_activo_mesa(punto_bd, mesa_bd, web_pc_id, requerir_propio=False):
            return _lock_lost_response('La mesa está siendo utilizada en otro dispositivo.')
        services.anular_cuenta(folio, permitir_con_consumos=False)
        services.liberar_bloqueo_mesa(punto_bd, mesa_bd, web_pc_id)
        return JsonResponse({'status': 'ok'})
    except PermissionError as pe:
        return JsonResponse({'status': 'error', 'message': str(pe)}, status=403)
    except ValueError as ve:
        return JsonResponse({'status': 'error', 'message': str(ve)}, status=403)
    except Exception:
        logger.exception("Error en api_anular_mesa")
        return JsonResponse({'status': 'error', 'message': 'No se pudo anular la mesa.'}, status=500)


@custom_login_required
def api_retomar_mesa(request):
    """Retoma un bloqueo propio `WEB_*` y devuelve el siguiente paso para abrir la mesa."""
    data, error_resp = _parse_json_post(request)
    if error_resp:
        return error_resp

    punto = str(data.get('punto') or '').strip()
    mesa = str(data.get('mesa') or '').strip()
    if not punto or not mesa:
        return JsonResponse({'status': 'error', 'message': 'Faltan datos requeridos (punto, mesa).'}, status=400)

    usuario = request.session['usuario_activo']
    web_pc_id = obtener_web_pc_id(request)
    try:
        resultado = services.retomar_bloqueo_mesa(punto, mesa, usuario['id'], web_pc_id)
        if not resultado.get('ok'):
            usuario_bloq = resultado.get('usuario_bloqueo') or 'otro usuario'
            msg = f"MESA OCUPADA: siendo utilizada por {usuario_bloq}."
            return JsonResponse({'status': 'locked', 'error': msg, 'message': msg}, status=409)

        estado = services.verificar_estado_ocupacion(
            punto, mesa, pc_id=web_pc_id, usuario_actual_id=usuario['id']
        )
        if not estado or not estado.get('folio'):
            return JsonResponse({
                'status': 'ok',
                'libre': True,
                'vacia': True,
                'folio': None,
                'url_comanda': None,
            })

        folio = estado['folio']
        try:
            services.validar_acceso_folio(folio, usuario, punto=punto, numero_mesa=mesa)
        except PermissionError as pe:
            services.liberar_bloqueo_mesa(punto, mesa, web_pc_id)
            return JsonResponse({'status': 'error', 'message': str(pe)}, status=403)

        url_comanda = reverse('comanda', args=[punto, mesa, folio])
        return JsonResponse({
            'status': 'ok',
            'libre': False,
            'vacia': bool(estado.get('vacia')),
            'folio': folio,
            'url_comanda': url_comanda,
        })
    except (ValueError, TypeError) as ve:
        return JsonResponse({'status': 'error', 'message': str(ve)}, status=400)
    except Exception:
        logger.exception("Error en api_retomar_mesa")
        return JsonResponse({'status': 'error', 'message': 'No se pudo retomar la mesa.'}, status=500)


@custom_login_required
def api_heartbeat_mesa(request):
    """Renueva el heartbeat en caché del bloqueo `WEB_*` de una mesa."""
    data, error_resp = _parse_json_post(request)
    if error_resp:
        return error_resp

    punto = str(data.get('punto') or '').strip()
    mesa = str(data.get('mesa') or '').strip()
    if not punto or not mesa:
        return JsonResponse({'status': 'error', 'message': 'Faltan datos requeridos (punto, mesa).'}, status=400)

    try:
        web_pc_id = obtener_web_pc_id(request)
        if not services.renovar_bloqueo_mesa(punto, mesa, web_pc_id):
            return _lock_lost_response()
        return JsonResponse({'status': 'ok'})
    except Exception:
        logger.exception("Error en api_heartbeat_mesa")
        return JsonResponse({'status': 'error', 'message': 'No se pudo renovar el bloqueo de la mesa.'}, status=500)


@custom_login_required
def api_cerrar_mesa(request):
    """Comanda consumos pendientes (si existen) y libera el bloqueo en `ControlMesas`."""
    data, error_resp = _parse_json_post(request)
    if error_resp:
        return error_resp

    try:
        folio = data.get('folio')
        if not folio:
            return JsonResponse({'status': 'error', 'message': 'Falta el folio.'}, status=400)

        usuario = request.session['usuario_activo']
        meta = services.validar_acceso_folio(folio, usuario)
        punto_bd, mesa_bd = _extraer_punto_mesa(meta, data)
        web_pc_id = obtener_web_pc_id(request)
        if not services.verificar_bloqueo_activo_mesa(punto_bd, mesa_bd, web_pc_id):
            return _lock_lost_response()

        if data.get('comandar', True):
            services.comandar_ticket(folio)

        services.liberar_bloqueo_mesa(punto_bd, mesa_bd, web_pc_id)
        return JsonResponse({'status': 'ok'})
    except PermissionError as pe:
        return JsonResponse({'status': 'error', 'message': str(pe)}, status=403)
    except (ValueError, TypeError) as ve:
        return JsonResponse({'status': 'error', 'message': str(ve)}, status=400)
    except Exception:
        logger.exception("Error en api_cerrar_mesa")
        return JsonResponse({'status': 'error', 'message': 'No se pudo cerrar la mesa.'}, status=500)

@custom_login_required
def api_get_variedades(request, clase, grupo, producto):
    """Devuelve las variedades disponibles para un producto específico."""
    if request.method != 'GET':
        return _method_not_allowed('GET')
    variedades = services.obtener_variedades_producto(clase, grupo, producto)
    return JsonResponse({'variedades': variedades})

@custom_login_required
def api_actualizar_nota(request):
    """Recibe la orden de actualizar la nota de un producto desde el icono del lápiz."""
    data, error_resp = _parse_json_post(request)
    if error_resp:
        return error_resp

    try:
        folio = data.get('folio')
        producto = data.get('producto')
        clase = data.get('clase')
        grupo = data.get('grupo')
        cuenta = str(data.get('cuenta', '1')).strip() or '1'
        nota_antigua = data.get('nota_antigua', '')
        nota_nueva = data.get('nota_nueva', '')
        subindice = data.get('subindice')

        if not isinstance(nota_nueva, str):
            return JsonResponse({'status': 'error', 'message': 'La nota debe ser texto.'}, status=400)

        tiene_clave_compuesta = all(v not in (None, '') for v in (producto, clase, grupo))
        if not folio or (subindice in (None, '') and not tiene_clave_compuesta):
            return JsonResponse({'status': 'error', 'message': 'Faltan datos requeridos para actualizar la nota.'}, status=400)
        
        meta = services.validar_acceso_folio(folio, request.session['usuario_activo'])
        punto_bd, mesa_bd = _extraer_punto_mesa(meta, data)
        web_pc_id = obtener_web_pc_id(request)
        if not services.verificar_bloqueo_activo_mesa(punto_bd, mesa_bd, web_pc_id):
            return _lock_lost_response()
        services.actualizar_nota_consumo(
            folio=folio,
            producto=producto,
            clase=clase,
            grupo=grupo,
            cuenta=cuenta,
            nota_antigua=nota_antigua,
            nota_nueva=nota_nueva,
            subindice=None if subindice in (None, '') else subindice,
        )
        services.renovar_bloqueo_mesa(punto_bd, mesa_bd, web_pc_id)
        return JsonResponse({'status': 'ok'})
    except PermissionError as pe:
        return JsonResponse({'status': 'error', 'message': str(pe)}, status=403)
    except (ValueError, TypeError) as ve:
        return JsonResponse({'status': 'error', 'message': str(ve)}, status=400)
    except Exception:
        logger.exception("Error en api_actualizar_nota")
        return JsonResponse({'status': 'error', 'message': 'No se pudo actualizar la nota.'}, status=500)