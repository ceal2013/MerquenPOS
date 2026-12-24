import json
from unittest.mock import patch
from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from django.urls import reverse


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

    @patch('POS.views.services.liberar_bloqueo_mesa')
    @patch('POS.views.services.verificar_bloqueo_activo_mesa', return_value=True)
    @patch('POS.views.services.validar_acceso_folio', return_value={'punto': '01', 'mesa': '5', 'garzon': '01'})
    @patch('POS.views.services.anular_cuenta')
    def test_api_anular_ticket_denies_non_privileged_user_with_consumos(
        self, mock_anular, mock_acceso, mock_lock, mock_liberar
    ):
        self._login_session(es_admin='N', es_supervisor='N')
        mock_anular.side_effect = ValueError("No se puede anular una cuenta que tiene productos registrados.")

        response = self.client.post(
            reverse('api_anular_ticket'),
            data=json.dumps({'folio': '1001'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 403)
        mock_acceso.assert_called_once()
        mock_lock.assert_called_once()
        mock_anular.assert_called_once_with('1001', permitir_con_consumos=False)

    @patch('POS.views.services.liberar_bloqueo_mesa')
    @patch('POS.views.services.verificar_bloqueo_activo_mesa', return_value=True)
    @patch('POS.views.services.validar_acceso_folio', return_value={'punto': '01', 'mesa': '5', 'garzon': '01'})
    @patch('POS.views.services.anular_cuenta')
    def test_api_anular_ticket_allows_supervisor(
        self, mock_anular, mock_acceso, mock_lock, mock_liberar
    ):
        self._login_session(es_admin='N', es_supervisor='S')

        response = self.client.post(
            reverse('api_anular_ticket'),
            data=json.dumps({'folio': '1001'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        mock_acceso.assert_called_once()
        mock_lock.assert_called_once()
        mock_anular.assert_called_once_with('1001', permitir_con_consumos=True)
        mock_liberar.assert_called_once()

    @patch('POS.views.services.renovar_bloqueo_mesa', return_value=True)
    @patch('POS.views.services.verificar_bloqueo_activo_mesa', return_value=True)
    @patch('POS.views.services.validar_acceso_folio', return_value={'punto': '01', 'mesa': '5', 'garzon': '01'})
    @patch('POS.views.services.agregar_producto_consumo')
    def test_api_agregar_ticket_hides_internal_database_errors(
        self, mock_agregar, mock_acceso, mock_lock, mock_renovar
    ):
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

    @patch('POS.views.services.renovar_bloqueo_mesa', return_value=True)
    @patch('POS.views.services.verificar_bloqueo_activo_mesa', return_value=True)
    @patch('POS.views.services.validar_acceso_folio', return_value={'punto': '01', 'mesa': '5', 'garzon': '01'})
    @patch('POS.views.services.agregar_producto_consumo')
    def test_api_agregar_ticket_returns_real_indice_and_subindice(
        self, mock_agregar, mock_acceso, mock_lock, mock_renovar
    ):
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
            'api_heartbeat_mesa',
            'api_cerrar_mesa',
            'api_retomar_mesa',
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
            ('api_heartbeat_mesa', {'punto': '01'}),
            ('api_cerrar_mesa', {}),
            ('api_retomar_mesa', {'punto': '01'}),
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
            ('api_cerrar_mesa', {'folio': '2002'}),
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

    @patch('POS.views.services.adquirir_bloqueo_mesa', return_value={'ok': True})
    @patch('POS.views.services.obtener_cuenta_activa')
    @patch('POS.views.services.verificar_tiene_consumos')
    @patch('POS.views.services.validar_acceso_folio')
    @patch('POS.views.services.crear_nueva_cuenta', return_value='0000105')
    def test_abrir_mesa_view_redirects_instead_of_deleted_templates(
        self, mock_crear, mock_acceso, mock_tiene, mock_activa, mock_bloqueo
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
