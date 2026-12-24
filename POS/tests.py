import json
from pathlib import Path
from unittest.mock import MagicMock, patch
from django.conf import settings
from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from POS import services


@override_settings(SESSION_ENGINE='django.contrib.sessions.backends.cache')
class SecurityViewsTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def tearDown(self):
        cache.clear()

    def _login_session(self, es_admin='N', es_supervisor='N'):
        session = self.client.session
        session['usuario_activo'] = {
            'id': 10,
            'nombre': 'GARZON PRUEBA',
            'es_admin': es_admin,
            'es_supervisor': es_supervisor,
        }
        session['nombre_local'] = 'Merquen Test'
        session.save()

    @patch('MerquenPOS.views.services.obtener_nombre_local', return_value='Merquen Test')
    @patch('MerquenPOS.views.services.obtener_usuarios_activos', return_value=[{'nombre': 'ADMIN'}])
    @patch('MerquenPOS.views.services.verificar_login', return_value=None)
    def test_login_rate_limiting_blocks_after_max_attempts(self, mock_verificar, mock_usuarios, mock_local):
        url = reverse('login')
        for _ in range(5):
            response = self.client.post(url, {'usuario': 'ADMIN', 'password': 'bad'})
            self.assertEqual(response.status_code, 200)

        self.assertEqual(mock_verificar.call_count, 5)

        # El sexto intento debe bloquearse sin consultar verificar_login nuevamente
        response = self.client.post(url, {'usuario': 'ADMIN', 'password': 'bad'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Demasiados intentos fallidos')
        self.assertEqual(mock_verificar.call_count, 5)

    def test_admin_route_is_disabled(self):
        response = self.client.get('/admin/')
        self.assertEqual(response.status_code, 404)

    @patch('POS.views.services.validar_acceso_folio')
    @patch('POS.views.services.anular_cuenta')
    def test_api_anular_ticket_denies_non_privileged_user_with_consumos(self, mock_anular, mock_acceso):
        self._login_session(es_admin='N', es_supervisor='N')
        mock_anular.side_effect = ValueError("No se puede anular una cuenta que tiene productos registrados.")

        response = self.client.post(
            reverse('api_anular_ticket'),
            data=json.dumps({'folio': '1001'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 403)
        mock_acceso.assert_called_once()
        mock_anular.assert_called_once_with('1001', permitir_con_consumos=False)

    @patch('POS.views.services.validar_acceso_folio')
    @patch('POS.views.services.anular_cuenta')
    def test_api_anular_ticket_allows_supervisor(self, mock_anular, mock_acceso):
        self._login_session(es_admin='N', es_supervisor='S')

        response = self.client.post(
            reverse('api_anular_ticket'),
            data=json.dumps({'folio': '1001'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        mock_acceso.assert_called_once()
        mock_anular.assert_called_once_with('1001', permitir_con_consumos=True)

    @patch('POS.views.services.validar_acceso_folio')
    @patch('POS.views.services.agregar_producto_consumo')
    def test_api_agregar_ticket_hides_internal_database_errors(self, mock_agregar, mock_acceso):
        self._login_session()
        mock_agregar.side_effect = RuntimeError("ODBC SQL Server Driver internal table detail XY123")

        response = self.client.post(
            reverse('api_agregar_ticket'),
            data=json.dumps({
                'folio': '1001',
                'punto': '01',
                'cuenta': '1',
                'producto_padre': {
                    'producto': 'P01',
                    'clase': 'C1',
                    'grupo': 'G1',
                    'precio': 5000,
                    'cantidad': 1,
                }
            }),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 500)
        mock_acceso.assert_called_once()
        payload = response.json()
        self.assertEqual(payload['status'], 'error')
        self.assertNotIn('XY123', payload['message'])
        self.assertNotIn('ODBC', payload['message'])

    @patch('POS.views.services.validar_acceso_folio')
    @patch('POS.views.services.agregar_producto_consumo')
    def test_api_agregar_ticket_returns_real_indice_and_subindice(self, mock_agregar, mock_acceso):
        self._login_session()
        mock_agregar.return_value = {
            'indice': 105,
            'subindice': 105,
            'agrupado': False,
            'opciones': [{'indice': 105, 'subindice': 106}],
        }

        response = self.client.post(
            reverse('api_agregar_ticket'),
            data=json.dumps({
                'folio': '1001',
                'punto': '01',
                'cuenta': '1',
                'producto_padre': {
                    'producto': 'M01',
                    'clase': 'C1',
                    'grupo': 'G1',
                    'cantidad': 1,
                },
                'opciones': [{'producto': 'P02', 'clase': 'C1', 'grupo': 'G2', 'cantidad': 1}],
            }),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        mock_acceso.assert_called_once()
        payload = response.json()
        self.assertEqual(payload['status'], 'ok')
        self.assertEqual(payload['indice'], 105)
        self.assertEqual(payload['subindice'], 105)
        self.assertEqual(payload['opciones'], [{'indice': 105, 'subindice': 106}])

    def test_write_endpoints_reject_wrong_http_method_with_405(self):
        self._login_session()
        post_endpoints = [
            'api_agregar_ticket',
            'api_agregar_opciones_menu',
            'api_crear_cuenta',
            'api_mover_producto',
            'api_borrar_ticket',
            'api_comandar_ticket',
            'api_anular_ticket',
            'api_actualizar_cubiertos',
            'api_anular_mesa',
            'api_actualizar_nota',
        ]
        for name in post_endpoints:
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 405, msg=f"{name} debería rechazar GET con 405")
            self.assertEqual(response['Allow'], 'POST')

        resp_verificar = self.client.post(reverse('api_verificar_mesa_vacia', args=['01', '5']))
        self.assertEqual(resp_verificar.status_code, 405)
        self.assertEqual(resp_verificar['Allow'], 'GET')

    def test_write_endpoints_reject_malformed_json_and_missing_fields_with_400(self):
        self._login_session()
        for bad_body in ('{json-invalido', '[]', ''):
            response = self.client.post(
                reverse('api_comandar_ticket'),
                data=bad_body,
                content_type='application/json',
            )
            self.assertEqual(response.status_code, 400)

        missing_cases = [
            ('api_comandar_ticket', {}),
            ('api_crear_cuenta', {}),
            ('api_anular_mesa', {}),
            ('api_anular_ticket', {}),
            ('api_actualizar_cubiertos', {'folio': '1001'}),
            ('api_mover_producto', {'folio': '1001', 'indice': 10}),
            ('api_borrar_ticket', {'folio': '1001'}),
            ('api_actualizar_nota', {'folio': '1001', 'nota_nueva': 'SIN SAL'}),
            ('api_agregar_ticket', {'folio': '1001'}),
            ('api_agregar_opciones_menu', {'folio': '1001', 'punto': '01'}),
        ]
        for name, payload in missing_cases:
            response = self.client.post(
                reverse(name),
                data=json.dumps(payload),
                content_type='application/json',
            )
            self.assertEqual(response.status_code, 400, msg=f"{name} debería responder 400 ante campos faltantes")

    @patch('POS.views.services.verificar_estado_ocupacion', return_value={'folio': '2002', 'vacia': False})
    @patch('POS.views.services.validar_acceso_folio', side_effect=PermissionError('Cuenta ajena.'))
    def test_ajax_endpoints_enforce_anti_idor_403(self, mock_acceso, mock_estado):
        self._login_session(es_admin='N', es_supervisor='N')
        post_cases = [
            ('api_agregar_ticket', {
                'folio': '2002',
                'punto': '01',
                'producto_padre': {'producto': 'P1', 'clase': 'C1', 'grupo': 'G1', 'cantidad': 1},
            }),
            ('api_agregar_opciones_menu', {
                'folio': '2002',
                'punto': '01',
                'indice_padre': 10,
                'opciones': [{'producto': 'P2', 'clase': 'C1', 'grupo': 'G2', 'cantidad': 1}],
            }),
            ('api_crear_cuenta', {'folio': '2002'}),
            ('api_mover_producto', {'folio': '2002', 'indice': 10, 'cuenta_destino': '2'}),
            ('api_borrar_ticket', {'folio': '2002', 'subindice': 10}),
            ('api_comandar_ticket', {'folio': '2002'}),
            ('api_anular_ticket', {'folio': '2002'}),
            ('api_actualizar_cubiertos', {'folio': '2002', 'cubiertos': 3}),
            ('api_anular_mesa', {'folio': '2002'}),
            ('api_actualizar_nota', {'folio': '2002', 'subindice': 10, 'nota_nueva': 'SIN SAL'}),
        ]
        for name, payload in post_cases:
            response = self.client.post(
                reverse(name),
                data=json.dumps(payload),
                content_type='application/json',
            )
            self.assertEqual(response.status_code, 403, msg=f"{name} debería bloquear acceso ajeno con 403")

        response_get = self.client.get(reverse('api_verificar_mesa_vacia', args=['01', '5']))
        self.assertEqual(response_get.status_code, 403)
        self.assertEqual(mock_acceso.call_count, len(post_cases) + 1)

    @patch('POS.views.services.obtener_cuenta_activa')
    @patch('POS.views.services.verificar_tiene_consumos')
    @patch('POS.views.services.validar_acceso_folio')
    @patch('POS.views.services.crear_nueva_cuenta', return_value='0000105')
    def test_abrir_mesa_view_redirects_instead_of_deleted_templates(
        self, mock_crear, mock_acceso, mock_tiene, mock_activa
    ):
        self._login_session()

        # GET en mesa libre debe redirigir a seleccion_mesas (no intentar renderizar cubiertos.html)
        mock_activa.return_value = None
        resp_libre = self.client.get(reverse('abrir_mesa', args=['01', '5']))
        self.assertRedirects(resp_libre, reverse('seleccion_mesas'), fetch_redirect_response=False)

        # GET en mesa abierta sin consumos debe redirigir a seleccion_mesas (no confirmar_anulacion.html)
        mock_activa.return_value = '0000101'
        mock_tiene.return_value = False
        resp_vacia = self.client.get(reverse('abrir_mesa', args=['01', '5']))
        self.assertRedirects(resp_vacia, reverse('seleccion_mesas'), fetch_redirect_response=False)
        mock_acceso.assert_called()

        # GET en mesa ocupada con consumos redirige a comanda
        mock_tiene.return_value = True
        resp_ocupada = self.client.get(reverse('abrir_mesa', args=['01', '5']))
        self.assertRedirects(resp_ocupada, reverse('comanda', args=['01', '5', '0000101']), fetch_redirect_response=False)

        # POST en mesa libre con cubiertos válidos crea cuenta y redirige a comanda
        mock_activa.return_value = None
        resp_post = self.client.post(reverse('abrir_mesa', args=['01', '5']), {'cubiertos': '4'})
        mock_crear.assert_called_once_with('01', '5', 10, '4')
        self.assertRedirects(resp_post, reverse('comanda', args=['01', '5', '0000105']), fetch_redirect_response=False)


class SecurityServicesTests(SimpleTestCase):
    def test_cubiertos_validation_rejects_invalid_values(self):
        with self.assertRaises(ValueError):
            services.crear_nueva_cuenta.__wrapped__('01', '5', 1, 0)
        with self.assertRaises(ValueError):
            services.crear_nueva_cuenta.__wrapped__('01', '5', 1, -3)
        with self.assertRaises(ValueError):
            services.crear_nueva_cuenta.__wrapped__('01', '5', 1, 1000)
        with self.assertRaises(ValueError):
            services.actualizar_cubiertos_cuenta('1001', 'abc')

    @patch('POS.services.mesas.verificar_tiene_consumos', return_value=True)
    @patch('POS.services.mesas.connection')
    def test_anular_cuenta_blocks_when_consumos_exist_and_not_authorized(self, mock_conn, mock_tiene):
        with self.assertRaises(ValueError):
            services.anular_cuenta('1001', permitir_con_consumos=False)
        mock_conn.cursor.assert_not_called()

    @patch('POS.services.comandas.obtener_turno_activo', return_value={'fecha': '17/11/2026', 'turno_bd': '1'})
    @patch('POS.services.comandas.obtener_precio_producto', return_value=9500.0)
    @patch('POS.services.comandas.connection')
    def test_agregar_producto_consumo_uses_server_price_and_rejects_negative_qty(
        self, mock_conn, mock_precio, mock_turno
    ):
        # 1. Cantidad negativa o cero debe fallar antes de tocar la BD
        with self.assertRaises(ValueError):
            services.agregar_producto_consumo.__wrapped__(
                folio='1001',
                punto='01',
                cuenta='1',
                usuario_id=10,
                producto_padre={'clase': 'C1', 'grupo': 'G1', 'producto': 'P1', 'cantidad': -1, 'precio': 10},
                opciones=[],
            )

        # 2. Precio manipulado por el cliente (precio=1) debe ser ignorado y usar 9500.0 del servidor
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
        # fetchone side effects: [None (no agrupable), ('5',) (mesa), (101,) (subindice insertado)]
        mock_cursor.fetchone.side_effect = [None, ('5',), (101,)]

        services.agregar_producto_consumo.__wrapped__(
            folio='1001',
            punto='01',
            cuenta='1',
            usuario_id=10,
            producto_padre={'clase': 'C1', 'grupo': 'G1', 'producto': 'P1', 'cantidad': 2, 'precio': 1},
            opciones=[],
        )

        mock_precio.assert_called_once_with('01', 'C1', 'G1', 'P1')
        # Verificar que el INSERT usó el precio del servidor (9500.0) y no 1
        insert_call_args = mock_cursor.execute.call_args_list[2][0][1]
        self.assertIn(9500.0, insert_call_args)
        self.assertNotIn(1, [x for x in insert_call_args if isinstance(x, float)])

    @patch('POS.services.impresion.connection')
    def test_comandar_ticket_uses_updlock_rowlock_and_prevents_duplicates(self, mock_conn):
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor

        # Primera ejecución: un producto simple pendiente con destino PCocina (1)
        mock_cursor.fetchall.return_value = [
            (10, 10, 2.0, '0000101', 'SIN SAL', 'LOMO SALTADO', 1, None, '0')
        ]
        services.comandar_ticket.__wrapped__('0000101')

        select_sql = mock_cursor.execute.call_args_list[0][0][0]
        self.assertIn('WITH (UPDLOCK, ROWLOCK)', select_sql)
        self.assertIn("c.Status = '0'", select_sql)
        mock_cursor.executemany.assert_called_once()
        insert_sql, insert_rows = mock_cursor.executemany.call_args[0]
        self.assertIn('INSERT INTO PCocina', insert_sql)
        self.assertEqual(len(insert_rows), 1)
        update_sql, update_params = mock_cursor.execute.call_args_list[1][0]
        self.assertIn('SubIndice IN (%s)', update_sql)
        self.assertEqual(update_params, ['0000101', 10])

        # Segunda ejecución sin ítems pendientes: no inserta ni actualiza nuevamente
        mock_cursor.reset_mock()
        mock_cursor.fetchall.return_value = []
        services.comandar_ticket.__wrapped__('0000101')
        mock_cursor.executemany.assert_not_called()
        self.assertEqual(mock_cursor.execute.call_count, 1)

    @patch('POS.services.mesas.obtener_garzon_usuario', return_value='01')
    @patch('POS.services.mesas.connection')
    def test_validar_acceso_folio_enforces_ownership_and_supervisor_override(self, mock_conn, mock_garzon):
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor

        garzon_normal = {'id': 10, 'es_admin': 'N', 'es_supervisor': 'N'}
        supervisor = {'id': 99, 'es_admin': 'N', 'es_supervisor': 'S'}

        with self.assertRaises(ValueError):
            services.validar_acceso_folio('', garzon_normal)

        # Cuenta inexistente o cerrada
        mock_cursor.fetchone.return_value = None
        with self.assertRaises(PermissionError):
            services.validar_acceso_folio('0000101', garzon_normal)

        # Cuenta de otro garzón ('02') bloqueada para garzón ('01')
        mock_cursor.fetchone.return_value = ('01 ', '5 ', '02 ')
        with self.assertRaises(PermissionError):
            services.validar_acceso_folio('0000101', garzon_normal)

        # Coincidencia de punto/mesa errónea
        with self.assertRaises(PermissionError):
            services.validar_acceso_folio('0000101', supervisor, punto='99')
        with self.assertRaises(PermissionError):
            services.validar_acceso_folio('0000101', supervisor, punto='01', numero_mesa='8')

        # Supervisor puede operar sobre folio ajeno si coincide punto/mesa
        meta_sup = services.validar_acceso_folio('0000101', supervisor, punto='01', numero_mesa='5')
        self.assertEqual(meta_sup, {'punto': '01', 'mesa': '5', 'garzon': '02'})

        # Garzón dueño puede operar sobre su propia cuenta
        mock_cursor.fetchone.return_value = ('01 ', '5 ', '01 ')
        meta_owner = services.validar_acceso_folio('0000101', garzon_normal, punto='01', numero_mesa='5')
        self.assertEqual(meta_owner, {'punto': '01', 'mesa': '5', 'garzon': '01'})


@override_settings(SESSION_ENGINE='django.contrib.sessions.backends.cache')
class TemplateContrastTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def tearDown(self):
        cache.clear()

    def _login_session(self):
        session = self.client.session
        session['usuario_activo'] = {
            'id': 10,
            'nombre': 'GARZON PRUEBA',
            'es_admin': 'N',
            'es_supervisor': 'N',
        }
        session['nombre_local'] = 'Merquen Test'
        session.save()

    @patch('MerquenPOS.views.services.obtener_nombre_local', return_value='Merquen Test')
    @patch('MerquenPOS.views.services.obtener_usuarios_activos', return_value=[{'nombre': 'ADMIN'}])
    def test_login_template_uses_modern_tokens(self, mock_usuarios, mock_local):
        response = self.client.get(reverse('login'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '--color-boton: #10b981;')
        self.assertContains(response, '--color-fondo: #f1f5f9;')
        self.assertContains(response, 'vendor/bootstrap/css/bootstrap.min.css')
        self.assertContains(response, 'manifest.json')
        self.assertNotContains(response, 'cdn.jsdelivr.net')
        self.assertNotContains(response, 'fonts.googleapis.com')

    @patch('POS.views.services.obtener_turno_activo', return_value={'fecha': '17/11/2026', 'turno_texto': 'DIA'})
    @patch('POS.views.services.getEstadoMesas', return_value=[
        {'numero': '1', 'estado': 'libre', 'bloqueada': False, 'usuarioBloqueo': ''}
    ])
    @patch('POS.views.services.getPuntosVenta', return_value=[{'codigo': '01', 'nombre': 'SALON'}])
    def test_mesas_template_uses_modern_palette_and_subtle_libre(self, mock_puntos, mock_mesas, mock_turno):
        self._login_session()
        response = self.client.get(reverse('seleccion_mesas'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'vendor/bootstrap/css/bootstrap.min.css')
        self.assertContains(response, 'vendor/fontawesome/css/all.min.css')
        self.assertContains(response, 'POS/css/mesas.css')
        self.assertContains(response, 'POS/js/mesas.js')
        self.assertContains(response, 'manifest.json')
        self.assertContains(response, 'opacity: 0.7;')
        self.assertNotContains(response, 'cdn.jsdelivr.net')
        self.assertNotContains(response, 'cdnjs.cloudflare.com')

        css_mesas = (Path(settings.BASE_DIR) / 'static' / 'POS' / 'css' / 'mesas.css').read_text(encoding='utf-8')
        self.assertIn('--border-libre: #cbd5e1;', css_mesas)
        self.assertIn('--border-ocupada: #93c5fd;', css_mesas)
        self.assertIn('--border-impresa: #fca5a5;', css_mesas)

    @patch('POS.views.services.validar_acceso_folio')
    @patch('POS.views.services.obtener_consumos_mesa', return_value=[])
    @patch('POS.views.services.obtener_detalles_cuenta', return_value={
        'cubiertos': 2,
        'nombre_garzon': 'GARZON PRUEBA',
        'cuentas_activas': ['1'],
    })
    @patch('POS.views.services.get_punto_nombre', return_value='SALON PRINCIPAL')
    @patch('POS.views.services.get_familias_punto', return_value=[{'clase': '01', 'nombre': 'COCINA'}])
    @patch('POS.views.services.obtener_turno_activo', return_value={'fecha': '17/11/2026', 'turno_texto': 'DIA'})
    def test_comanda_template_uses_modern_group_and_readable_note_styles(
        self, mock_turno, mock_fam, mock_npunto, mock_det, mock_cons, mock_acceso
    ):
        self._login_session()
        response = self.client.get(reverse('comanda', args=['01', '1', '1001']))
        self.assertEqual(response.status_code, 200)
        mock_acceso.assert_called_once()
        self.assertContains(response, 'vendor/bootstrap/css/bootstrap.min.css')
        self.assertContains(response, 'vendor/fontawesome/css/all.min.css')
        self.assertContains(response, 'POS/css/comanda.css')
        self.assertContains(response, 'POS/js/comanda.js')
        self.assertContains(response, 'manifest.json')
        self.assertContains(response, 'id="modalMultiplicador"')
        self.assertContains(response, 'data-folio="1001"')
        self.assertContains(response, 'data-punto="01"')
        self.assertNotContains(response, 'cdn.jsdelivr.net')
        self.assertNotContains(response, 'cdnjs.cloudflare.com')

        css_comanda = (Path(settings.BASE_DIR) / 'static' / 'POS' / 'css' / 'comanda.css').read_text(encoding='utf-8')
        js_comanda = (Path(settings.BASE_DIR) / 'static' / 'POS' / 'js' / 'comanda.js').read_text(encoding='utf-8')
        self.assertIn('--color-grupo: #0ea5e9;', css_comanda)
        self.assertIn('.nota-ticket', css_comanda)
        self.assertNotIn("noteElement.className = 'text-warning", js_comanda)


class CatalogCacheTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def tearDown(self):
        cache.clear()

    @override_settings(CATALOG_CACHE_TTL=120)
    @patch('POS.services.catalogo.connection')
    def test_catalog_queries_use_cache_within_ttl(self, mock_conn):
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor

        # 1. Familias
        mock_cursor.fetchall.return_value = [('01', 'BEBIDAS ')]
        f1 = services.get_familias_punto('CAF')
        f2 = services.get_familias_punto('CAF')
        self.assertEqual(f1, [{'clase': '01', 'nombre': 'BEBIDAS'}])
        self.assertEqual(f2, f1)
        self.assertEqual(mock_cursor.execute.call_count, 1)

        # 2. Grupos
        mock_cursor.reset_mock()
        mock_cursor.fetchall.return_value = [('G1', 'SIN ALCOHOL ')]
        g1 = services.get_grupos_punto('CAF', '01')
        g2 = services.get_grupos_punto('CAF', '01')
        self.assertEqual(g1, [{'grupo': 'G1', 'nombre': 'SIN ALCOHOL'}])
        self.assertEqual(g2, g1)
        self.assertEqual(mock_cursor.execute.call_count, 1)

        # 3. Productos
        mock_cursor.reset_mock()
        mock_cursor.fetchall.return_value = [('P1', 'COCA COLA ', 2000, '0 ')]
        p1 = services.get_productos_grupo('CAF', '01', 'G1')
        p2 = services.get_productos_grupo('CAF', '01', 'G1')
        self.assertEqual(p1, [{'codigo': 'P1', 'nombre': 'COCA COLA', 'precio': 2000.0, 'es_menu': False}])
        self.assertEqual(p2, p1)
        self.assertEqual(mock_cursor.execute.call_count, 1)

        # 4. Variedades (incluye caché de lista vacía [])
        mock_cursor.reset_mock()
        mock_cursor.fetchall.return_value = []
        v1 = services.obtener_variedades_producto('01', 'G1', 'P1')
        v2 = services.obtener_variedades_producto('01', 'G1', 'P1')
        self.assertEqual(v1, [])
        self.assertEqual(v2, [])
        self.assertEqual(mock_cursor.execute.call_count, 1)

        # 5. Opciones de menú
        mock_cursor.reset_mock()
        mock_cursor.fetchall.return_value = [('1', 'ENSALADA ', '01', 'G2', 'P9', 0)]
        m1 = services.obtener_opciones_menu('01', 'G1', 'M1')
        m2 = services.obtener_opciones_menu('01', 'G1', 'M1')
        self.assertIn('Entradas', m1)
        self.assertEqual(m2, m1)
        self.assertEqual(mock_cursor.execute.call_count, 1)

    @override_settings(CATALOG_CACHE_TTL=0)
    @patch('POS.services.catalogo.connection')
    def test_catalog_cache_disabled_when_ttl_is_zero(self, mock_conn):
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
        mock_cursor.fetchall.return_value = [('01', 'BEBIDAS')]

        services.get_familias_punto('CAF')
        services.get_familias_punto('CAF')
        self.assertEqual(mock_cursor.execute.call_count, 2)


class StaticAssetsAndOfflineTests(SimpleTestCase):
    def test_local_vendor_and_pos_static_files_exist_and_are_non_empty(self):
        base_static = Path(settings.BASE_DIR) / 'static'
        required_files = [
            'vendor/bootstrap/css/bootstrap.min.css',
            'vendor/bootstrap/js/bootstrap.bundle.min.js',
            'vendor/fontawesome/css/all.min.css',
            'vendor/fontawesome/webfonts/fa-solid-900.woff2',
            'vendor/fontawesome/webfonts/fa-solid-900.ttf',
            'vendor/fontawesome/webfonts/fa-regular-400.woff2',
            'vendor/fontawesome/webfonts/fa-regular-400.ttf',
            'vendor/fontawesome/webfonts/fa-brands-400.woff2',
            'vendor/fontawesome/webfonts/fa-brands-400.ttf',
            'vendor/fontawesome/webfonts/fa-v4compatibility.woff2',
            'vendor/fontawesome/webfonts/fa-v4compatibility.ttf',
            'POS/css/mesas.css',
            'POS/js/mesas.js',
            'POS/css/comanda.css',
            'POS/js/comanda.js',
        ]
        for rel in required_files:
            file_path = base_static / rel
            self.assertTrue(file_path.is_file(), msg=f"Falta archivo estático requerido: {rel}")
            self.assertGreater(file_path.stat().st_size, 0, msg=f"Archivo estático vacío: {rel}")

    def test_templates_have_no_external_cdns_and_js_files_have_no_django_tags(self):
        base = Path(settings.BASE_DIR)
        for tpl_rel in ('templates/login.html', 'templates/POS/mesas.html', 'templates/POS/comanda.html'):
            content = (base / tpl_rel).read_text(encoding='utf-8')
            self.assertNotIn('cdn.jsdelivr.net', content, msg=f"CDN detectado en {tpl_rel}")
            self.assertNotIn('cdnjs.cloudflare.com', content, msg=f"CDN detectado en {tpl_rel}")
            self.assertNotIn('fonts.googleapis.com', content, msg=f"CDN detectado en {tpl_rel}")

        for js_rel in ('static/POS/js/mesas.js', 'static/POS/js/comanda.js'):
            js_content = (base / js_rel).read_text(encoding='utf-8')
            self.assertNotIn('{{', js_content, msg=f"Etiqueta Django '{{{{' detectada en {js_rel}")
            self.assertNotIn('{%', js_content, msg=f"Etiqueta Django '{{%' detectada en {js_rel}")
            for dialog_fn in ('alert(', 'prompt(', 'confirm('):
                self.assertNotIn(dialog_fn, js_content, msg=f"Diálogo nativo '{dialog_fn}' detectado en {js_rel}")

    def test_pwa_manifest_and_touch_ergonomics_css(self):
        base = Path(settings.BASE_DIR)
        manifest_path = base / 'static' / 'manifest.json'
        self.assertTrue(manifest_path.is_file(), msg="Falta static/manifest.json")

        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        self.assertEqual(manifest.get('display'), 'standalone')
        self.assertEqual(manifest.get('start_url'), '/')
        self.assertTrue(manifest.get('icons'), msg="manifest.json debe definir al menos un ícono")

        for icon in manifest['icons']:
            src = icon.get('src', '')
            self.assertTrue(src.startswith('/static/'), msg=f"Ruta de ícono inesperada: {src}")
            rel_icon = src[len('/static/'):]
            icon_file = base / 'static' / rel_icon
            self.assertTrue(icon_file.is_file(), msg=f"Ícono declarado en manifest no existe: {rel_icon}")
            self.assertGreater(icon_file.stat().st_size, 0)

        for css_rel in ('static/POS/css/mesas.css', 'static/POS/css/comanda.css'):
            css_content = (base / css_rel).read_text(encoding='utf-8')
            self.assertIn('touch-action: manipulation', css_content, msg=f"Falta touch-action en {css_rel}")

        base_tpl_content = (base / 'templates/base.html').read_text(encoding='utf-8')
        self.assertIn("manifest.json", base_tpl_content, msg="Falta enlace a manifest.json en templates/base.html")
        for tpl_rel in ('templates/base.html', 'templates/login.html', 'templates/POS/mesas.html', 'templates/POS/comanda.html'):
            tpl_content = (base / tpl_rel).read_text(encoding='utf-8')
            self.assertNotIn('serviceWorker', tpl_content, msg=f"No debe registrarse Service Worker en {tpl_rel}")


class SettingsConfigurationTests(SimpleTestCase):
    def test_settings_include_persistent_connections_and_security_headers(self):
        self.assertEqual(settings.DATABASES['default']['CONN_MAX_AGE'], 60)
        self.assertEqual(settings.CACHES['default']['BACKEND'], 'django.core.cache.backends.locmem.LocMemCache')
        self.assertGreaterEqual(settings.CATALOG_CACHE_TTL, 0)
        self.assertNotIn('django.contrib.admin', settings.INSTALLED_APPS)
        self.assertTrue(settings.SECURE_CONTENT_TYPE_NOSNIFF)
        self.assertEqual(settings.X_FRAME_OPTIONS, 'DENY')
        self.assertIn('http://localhost', settings.CSRF_TRUSTED_ORIGINS)
        self.assertIn('http://127.0.0.1', settings.CSRF_TRUSTED_ORIGINS)
        self.assertEqual(len(settings.CSRF_TRUSTED_ORIGINS), len(set(settings.CSRF_TRUSTED_ORIGINS)))
        self.assertIn('POS', settings.LOGGING['loggers'])


class HealthEndpointTests(SimpleTestCase):
    @patch('MerquenPOS.views.services.verificar_conexion_db')
    def test_health_returns_200_when_database_responds(self, mock_db):
        response = self.client.get('/health/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'status': 'ok', 'database': 'ok'})
        mock_db.assert_called_once()

    @patch('MerquenPOS.views.services.verificar_conexion_db', side_effect=Exception('[ODBC] Login failed for user sa'))
    def test_health_returns_503_without_leaking_internal_details(self, mock_db):
        with self.assertLogs('MerquenPOS.views', level='ERROR'):
            response = self.client.get('/health/')
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {'status': 'error', 'database': 'unavailable'})
        self.assertNotIn('ODBC', response.content.decode('utf-8'))
        self.assertNotIn('sa', response.json().values())

    @patch('MerquenPOS.views.services.verificar_conexion_db')
    def test_health_rejects_post_with_405(self, mock_db):
        response = self.client.post('/health/')
        self.assertEqual(response.status_code, 405)
        mock_db.assert_not_called()

    @patch('MerquenPOS.views.services.verificar_conexion_db')
    def test_health_allows_head(self, mock_db):
        self.assertEqual(self.client.head('/health/').status_code, 200)


class RepositoryStructureTests(SimpleTestCase):
    def test_base_template_exists_and_children_extend_it(self):
        base = Path(settings.BASE_DIR)
        base_html = base / 'templates' / 'base.html'
        self.assertTrue(base_html.is_file(), msg="Falta templates/base.html")
        base_content = base_html.read_text(encoding='utf-8')
        for token in (
            'merquenpos.ico', 'manifest.json', 'vendor/bootstrap/css/bootstrap.min.css',
            'vendor/bootstrap/js/bootstrap.bundle.min.js', 'theme-color',
            'block title', 'block extra_head', 'block extra_css', 'block body_attrs',
            'block content', 'block extra_js',
        ):
            self.assertIn(token, base_content, msg=f"base.html no contiene {token}")

        for tpl_rel in ('templates/login.html', 'templates/POS/mesas.html', 'templates/POS/comanda.html'):
            content = (base / tpl_rel).read_text(encoding='utf-8')
            self.assertIn('{% extends "base.html" %}', content, msg=f"{tpl_rel} no extiende base.html")
            self.assertNotIn('<!DOCTYPE', content, msg=f"{tpl_rel} no debe redefinir el documento")

    def test_deploy_templates_and_docs_exist(self):
        base = Path(settings.BASE_DIR)
        for rel in (
            'deploy/web.config.example',
            'deploy/staticfiles_web.config.example',
            'docs/arquitectura.md',
            'docs/despliegue_iis.md',
        ):
            self.assertTrue((base / rel).is_file(), msg=f"Falta {rel}")
