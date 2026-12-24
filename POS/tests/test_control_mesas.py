import json
from contextlib import nullcontext
from unittest.mock import MagicMock, patch

from django.core.cache import cache
from django.test import RequestFactory, SimpleTestCase, override_settings
from django.urls import reverse

from MerquenPOS.decorators import generar_web_pc_id
from POS import services


class ControlMesasServicesTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def tearDown(self):
        cache.clear()

    @override_settings(MESA_LOCK_TTL=330)
    @patch('POS.services.mesas.liberar_bloqueos_web_expirados', return_value=0)
    @patch('POS.services.mesas.connection')
    def test_adquirir_bloqueo_insert_update_reload_and_reject_other_device(
        self, mock_conn, mock_exp
    ):
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor

        # 1. Sin fila previa -> INSERT Status=1 y heartbeat en caché
        mock_cursor.fetchone.return_value = None
        res = services.adquirir_bloqueo_mesa.__wrapped__('01', '5', 10, 'WEB_DEVICE111111')
        self.assertEqual(res, {'ok': True})
        insert_sql = mock_cursor.execute.call_args_list[-1][0][0]
        self.assertIn('INSERT INTO ControlMesas', insert_sql)
        self.assertNotIn('DELETE', insert_sql.upper())
        self.assertEqual(cache.get('mesa_lock_hb:01:5'), 'WEB_DEVICE111111')

        # 2. Fila libre (Status=0) -> UPDATE Status=1 sin DELETE
        mock_cursor.reset_mock()
        mock_cursor.fetchone.return_value = (0, 'CAJA01              ', '1    ', 'CAJERO')
        res_libre = services.adquirir_bloqueo_mesa.__wrapped__('01', '5', 10, 'WEB_DEVICE111111')
        self.assertEqual(res_libre, {'ok': True})
        update_sql = mock_cursor.execute.call_args_list[-1][0][0]
        self.assertIn('UPDATE ControlMesas', update_sql)
        self.assertNotIn('DELETE', update_sql.upper())

        # 3. Recarga F5 desde el mismo web_pc_id -> permitido
        mock_cursor.reset_mock()
        mock_cursor.fetchone.return_value = (1, 'WEB_DEVICE111111    ', '10   ', 'GARZON A')
        res_f5 = services.adquirir_bloqueo_mesa.__wrapped__('01', '5', 10, 'WEB_DEVICE111111')
        self.assertEqual(res_f5, {'ok': True})

        # 4. Segundo dispositivo con el MISMO usuario_id -> bloqueado estrictamente
        mock_cursor.reset_mock()
        mock_cursor.fetchone.return_value = (1, 'WEB_DEVICE111111    ', '10   ', 'GARZON A')
        res_otro = services.adquirir_bloqueo_mesa.__wrapped__('01', '5', 10, 'WEB_DEVICE222222')
        self.assertEqual(res_otro, {'ok': False, 'usuario_bloqueo': 'GARZON A', 'es_web': True})
        self.assertEqual(mock_cursor.execute.call_count, 1)

    @patch('POS.services.mesas.liberar_bloqueos_web_expirados', return_value=0)
    @patch('POS.services.mesas.connection')
    def test_vb6_lock_is_never_overwritten_or_released(self, mock_conn, mock_exp):
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor

        # Bloqueo activo desde VB6 (Pc no comienza con WEB_)
        mock_cursor.fetchone.return_value = (1, 'CAJA_RECEPCION      ', '5    ', 'CAJERO VB6')
        res = services.adquirir_bloqueo_mesa.__wrapped__('01', '3', 10, 'WEB_DEVICE111111')
        self.assertEqual(res, {'ok': False, 'usuario_bloqueo': 'CAJERO VB6', 'es_web': False})
        self.assertEqual(mock_cursor.execute.call_count, 1)

        # liberar_bloqueo_mesa y liberar_bloqueos_sesion ignoran cualquier Pc sin WEB_
        mock_cursor.reset_mock()
        self.assertFalse(services.liberar_bloqueo_mesa('01', '3', 'CAJA_RECEPCION'))
        self.assertEqual(services.liberar_bloqueos_sesion.__wrapped__('CAJA_RECEPCION'), 0)
        mock_cursor.execute.assert_not_called()

    @patch('POS.services.mesas.transaction.atomic', side_effect=lambda: nullcontext())
    @patch('POS.services.mesas.comandar_ticket')
    @patch('POS.services.mesas.connection')
    def test_expiracion_web_comanda_pendientes_y_respeta_vb6_y_heartbeats(
        self, mock_conn, mock_comandar, mock_atomic
    ):
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor

        # Mesa 1: WEB_ sin heartbeat y con consumos pendientes -> comanda y libera
        # Mesa 2: WEB_ sin heartbeat y sin pendientes -> libera sin comandar
        # Mesa 3: WEB_ con heartbeat vigente -> no se toca
        # Mesa 4: CAJA01 (VB6) -> ignorada por filtro Pc.startswith('WEB_')
        cache.set('mesa_lock_hb:01:3', 'WEB_VIGENTE00001', timeout=330)
        mock_cursor.fetchall.return_value = [
            ('01   ', '1   ', 'WEB_EXPIRADA0001    '),
            ('01   ', '2   ', 'WEB_EXPIRADA0002    '),
            ('01   ', '3   ', 'WEB_VIGENTE00001    '),
            ('01   ', '4   ', 'CAJA01              '),
        ]
        # Side effects para Mesa 1 (lock, folio, count=2) y Mesa 2 (lock, folio, count=0)
        mock_cursor.fetchone.side_effect = [
            ('WEB_EXPIRADA0001    ',),
            ('0000501',),
            (2,),
            ('WEB_EXPIRADA0002    ',),
            ('0000502',),
            (0,),
        ]

        liberadas = services.liberar_bloqueos_web_expirados(punto='01')
        self.assertEqual(liberadas, 2)
        mock_comandar.assert_called_once_with('0000501')

        sqls = [call[0][0] for call in mock_cursor.execute.call_args_list]
        self.assertIn('LTRIM(RTRIM(Pc)) LIKE %s', sqls[0])
        self.assertEqual(mock_cursor.execute.call_args_list[0][0][1], ['WEB[_]%', '01'])
        self.assertTrue(all('DELETE' not in sql.upper() for sql in sqls))
        updates = [call[0] for call in mock_cursor.execute.call_args_list if 'UPDATE ControlMesas' in call[0][0]]
        self.assertEqual(len(updates), 2)
        self.assertEqual(updates[0][1], ['01', '1', 'WEB_EXPIRADA0001'])
        self.assertEqual(updates[1][1], ['01', '2', 'WEB_EXPIRADA0002'])
        self.assertEqual(cache.get('mesa_lock_hb:01:3'), 'WEB_VIGENTE00001')

    @override_settings(MESA_LOCK_TTL=330)
    @patch('POS.services.mesas.connection')
    def test_renovar_y_liberar_bloqueos(self, mock_conn):
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor

        # Renovar cuando pertenece a la sesión
        mock_cursor.fetchone.return_value = ('WEB_SESION000001    ',)
        self.assertTrue(services.renovar_bloqueo_mesa('01', '7', 'WEB_SESION000001'))
        self.assertEqual(cache.get('mesa_lock_hb:01:7'), 'WEB_SESION000001')

        # Renovar cuando pertenece a otro dispositivo -> False
        mock_cursor.fetchone.return_value = ('WEB_OTRO00000002    ',)
        self.assertFalse(services.renovar_bloqueo_mesa('01', '7', 'WEB_SESION000001'))

        # Liberar una mesa
        mock_cursor.rowcount = 1
        self.assertTrue(services.liberar_bloqueo_mesa('01', '7', 'WEB_SESION000001'))
        self.assertIsNone(cache.get('mesa_lock_hb:01:7'))

        # Liberar todas las mesas de una sesión
        cache.set('mesa_lock_hb:01:8', 'WEB_SESION000001', timeout=330)
        cache.set('mesa_lock_hb:02:1', 'WEB_SESION000001', timeout=330)
        mock_cursor.fetchall.return_value = [('01   ', '8   '), ('02   ', '1   ')]
        self.assertEqual(services.liberar_bloqueos_sesion.__wrapped__('WEB_SESION000001'), 2)
        self.assertIsNone(cache.get('mesa_lock_hb:01:8'))
        self.assertIsNone(cache.get('mesa_lock_hb:02:1'))

    @patch('POS.services.mesas.liberar_bloqueos_web_expirados', return_value=0)
    @patch('POS.services.mesas.connection')
    def test_get_estado_mesas_expira_vencidos_y_usa_status_entero(self, mock_conn, mock_exp):
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
        mock_cursor.fetchall.side_effect = [
            [('1   ',)],
            [],
            [('1   ', 'GARZON X  ', '10   ')],
        ]

        mesas = services.getEstadoMesas('01')
        mock_exp.assert_called_once_with(punto='01')
        sql_bloqueos = mock_cursor.execute.call_args_list[2][0][0]
        self.assertIn('cm.Status = 1', sql_bloqueos)
        self.assertIn('cm.Pc', sql_bloqueos)
        self.assertEqual(mesas[0]['bloqueada'], True)
        self.assertEqual(mesas[0]['usuarioBloqueo'], 'GARZON X')
        self.assertEqual(mesas[0]['puedeRetomar'], False)

    @patch('POS.services.mesas.liberar_bloqueos_web_expirados', return_value=0)
    @patch('POS.services.mesas.connection')
    def test_get_estado_mesas_calcula_puede_retomar_solo_propio_web(self, mock_conn, mock_exp):
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
        mock_cursor.fetchall.side_effect = [
            [('1   ',), ('2   ',), ('3   ',)],
            [],
            [
                ('1   ', 'GARZON A  ', '10   ', 'WEB_AND_45_A1B2     '),
                ('2   ', 'GARZON B  ', '20   ', 'WEB_IOS_88_C3D4     '),
                ('3   ', 'GARZON A  ', '10   ', 'CAJA_SALON          '),
            ],
        ]

        mesas = services.getEstadoMesas('01', usuario_actual_id=10)
        por_num = {m['numero']: m for m in mesas}
        self.assertTrue(por_num['1']['puedeRetomar'])
        self.assertFalse(por_num['2']['puedeRetomar'])
        self.assertFalse(por_num['3']['puedeRetomar'])

    @override_settings(MESA_LOCK_TTL=330)
    @patch('POS.services.mesas.liberar_bloqueos_web_expirados', return_value=0)
    @patch('POS.services.mesas.connection')
    def test_retomar_bloqueo_mesa_permite_propio_web_y_rechaza_ajeno_o_vb6(
        self, mock_conn, mock_exp
    ):
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor

        # 1. Bloqueo propio WEB_ -> reasigna Pc y heartbeat, invalidando la sesión anterior
        cache.set('mesa_lock_hb:01:5', 'WEB_VIEJO0000001', timeout=330)
        mock_cursor.fetchone.return_value = (1, 'WEB_VIEJO0000001    ', '10   ', 'GARZON A')
        res_ok = services.retomar_bloqueo_mesa.__wrapped__('01', '5', 10, 'WEB_NUEVO0000002')
        self.assertEqual(res_ok, {'ok': True, 'retomada': True})
        update_sql, update_params = mock_cursor.execute.call_args_list[-1][0]
        self.assertIn('UPDATE ControlMesas', update_sql)
        self.assertNotIn('DELETE', update_sql.upper())
        self.assertEqual(update_params, ['10', 'WEB_NUEVO0000002', '01', '5'])
        self.assertEqual(cache.get('mesa_lock_hb:01:5'), 'WEB_NUEVO0000002')

        # Sesión vieja ya no conserva el bloqueo
        mock_cursor.reset_mock()
        mock_cursor.fetchone.return_value = ('WEB_NUEVO0000002    ',)
        self.assertFalse(services.renovar_bloqueo_mesa('01', '5', 'WEB_VIEJO0000001'))
        mock_cursor.fetchone.return_value = (1, 'WEB_NUEVO0000002    ')
        self.assertFalse(services.verificar_bloqueo_activo_mesa('01', '5', 'WEB_VIEJO0000001'))

        # 2. Bloqueo WEB_ de otro usuario -> rechazado
        mock_cursor.reset_mock()
        mock_cursor.fetchone.return_value = (1, 'WEB_OTRO00000009    ', '20   ', 'GARZON B')
        res_ajeno = services.retomar_bloqueo_mesa.__wrapped__('01', '5', 10, 'WEB_NUEVO0000002')
        self.assertEqual(res_ajeno, {'ok': False, 'usuario_bloqueo': 'GARZON B', 'es_web': True})
        self.assertEqual(mock_cursor.execute.call_count, 1)

        # 3. Bloqueo VB6 del MISMO usuario -> rechazado estrictamente
        mock_cursor.reset_mock()
        mock_cursor.fetchone.return_value = (1, 'CAJA01              ', '10   ', 'GARZON A')
        res_vb6 = services.retomar_bloqueo_mesa.__wrapped__('01', '5', 10, 'WEB_NUEVO0000002')
        self.assertEqual(res_vb6, {'ok': False, 'usuario_bloqueo': 'GARZON A', 'es_web': False})
        self.assertEqual(mock_cursor.execute.call_count, 1)

    @patch('POS.services.mesas.transaction.atomic', side_effect=lambda: nullcontext())
    @patch('POS.services.mesas.comandar_ticket')
    @patch('POS.services.mesas.connection')
    def test_sql_params_compatible_con_formateo_mssql_debug(
        self, mock_conn, mock_comandar, mock_atomic
    ):
        """Regresión mssql-django (DEBUG=True): ningún SQL debe fallar en `sql % tuple(params)`."""
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor

        # 1. liberar_bloqueos_web_expirados con filtro de punto y mesa expirada
        mock_cursor.fetchall.return_value = [('01   ', '5   ', 'WEB_EXPIRADA0001    ')]
        mock_cursor.fetchone.side_effect = [
            ('WEB_EXPIRADA0001    ',),
            ('0000501',),
            (1,),
        ]
        services.liberar_bloqueos_web_expirados(punto='01')

        # 2. liberar_bloqueos_web_expirados sin filtros
        mock_cursor.fetchall.return_value = []
        services.liberar_bloqueos_web_expirados()

        # 3. getEstadoMesas ejecutando también liberar_bloqueos_web_expirados real
        mock_cursor.fetchall.side_effect = [
            [],              # liberar_bloqueos_web_expirados
            [('1   ',)],     # Mesas
            [],              # CtasMesas
            [],              # ControlMesas
        ]
        services.getEstadoMesas('01')

        self.assertGreaterEqual(mock_cursor.execute.call_count, 5)
        for call in mock_cursor.execute.call_args_list:
            sql, params = call[0][0], call[0][1]
            # Simula mssql/operations.py::last_executed_query bajo DEBUG=True
            formateado = sql % tuple(params)
            self.assertIsInstance(formateado, str)


@override_settings(SESSION_ENGINE='django.contrib.sessions.backends.cache')
class ControlMesasViewsTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def tearDown(self):
        cache.clear()

    def _login_session(self, pc_id='WEB_AABBCCDDEEFF'):
        session = self.client.session
        session['usuario_activo'] = {
            'id': 10,
            'nombre': 'GARZON PRUEBA',
            'es_admin': 'N',
            'es_supervisor': 'N',
        }
        session['nombre_local'] = 'Merquen Test'
        session['web_pc_id'] = pc_id
        session.save()

    @patch('MerquenPOS.views.services.obtener_nombre_local', return_value='Merquen Test')
    @patch('MerquenPOS.views.services.verificar_login', return_value={
        'id': 10, 'nombre': 'GARZON PRUEBA', 'cargo': 'G', 'es_admin': 'N', 'es_supervisor': 'N'
    })
    @patch('MerquenPOS.views.services.liberar_bloqueos_sesion')
    def test_login_genera_web_pc_id_y_logout_libera_bloqueos(
        self, mock_liberar, mock_login, mock_local
    ):
        resp_login = self.client.post(reverse('login'), {'usuario': 'GARZON PRUEBA', 'password': 'ok'})
        self.assertRedirects(resp_login, reverse('seleccion_mesas'), fetch_redirect_response=False)
        pc_id = self.client.session.get('web_pc_id', '')
        self.assertTrue(pc_id.startswith('WEB_'))
        self.assertLessEqual(len(pc_id), 20)

        resp_logout = self.client.get(reverse('logout'))
        self.assertRedirects(resp_logout, reverse('login'), fetch_redirect_response=False)
        mock_liberar.assert_called_once_with(pc_id)
        self.assertNotIn('web_pc_id', self.client.session)

    @patch('MerquenPOS.views.services.obtener_nombre_local', return_value='Merquen Test')
    @patch('MerquenPOS.views.services.verificar_login', return_value={
        'id': 20, 'nombre': 'OTRO GARZON', 'cargo': 'G', 'es_admin': 'N', 'es_supervisor': 'N'
    })
    @patch('MerquenPOS.views.services.liberar_bloqueos_sesion')
    def test_login_sobre_sesion_previa_libera_bloqueos_anteriores(
        self, mock_liberar, mock_login, mock_local
    ):
        self._login_session('WEB_WIN_10_AAAA')
        resp = self.client.post(reverse('login'), {'usuario': 'OTRO GARZON', 'password': 'ok'})
        self.assertRedirects(resp, reverse('seleccion_mesas'), fetch_redirect_response=False)
        mock_liberar.assert_called_once_with('WEB_WIN_10_AAAA')
        nuevo_pc_id = self.client.session.get('web_pc_id', '')
        self.assertTrue(nuevo_pc_id.startswith('WEB_'))
        self.assertNotEqual(nuevo_pc_id, 'WEB_WIN_10_AAAA')

    @patch('POS.views.services.liberar_bloqueos_sesion')
    @patch('POS.views.services.obtener_turno_activo', return_value={'fecha': '17/11/2026', 'turno_texto': 'DIA'})
    @patch('POS.views.services.getEstadoMesas', return_value=[])
    @patch('POS.views.services.getPuntosVenta', return_value=[{'codigo': '01', 'nombre': 'SALON'}])
    def test_seleccion_mesas_libera_bloqueos_de_la_sesion(
        self, mock_puntos, mock_mesas, mock_turno, mock_liberar
    ):
        self._login_session('WEB_112233445566')
        resp = self.client.get(reverse('seleccion_mesas'))
        self.assertEqual(resp.status_code, 200)
        mock_liberar.assert_called_once_with('WEB_112233445566')

    @patch('POS.views.services.obtener_cuenta_activa', return_value=None)
    @patch('POS.views.services.adquirir_bloqueo_mesa', return_value={'ok': False, 'usuario_bloqueo': 'OTRO GARZON', 'es_web': True})
    @patch('POS.views.services.crear_nueva_cuenta')
    def test_abrir_mesa_libre_bloqueada_no_crea_cuenta(self, mock_crear, mock_adq, mock_activa):
        self._login_session('WEB_112233445566')
        resp = self.client.post(reverse('abrir_mesa', args=['01', '5']), {'cubiertos': '2'})
        self.assertRedirects(resp, reverse('seleccion_mesas'), fetch_redirect_response=False)
        mock_adq.assert_called_once_with('01', '5', 10, 'WEB_112233445566')
        mock_crear.assert_not_called()

    @patch('POS.views.services.validar_acceso_folio', return_value={'punto': '01', 'mesa': '5', 'garzon': '01'})
    @patch('POS.views.services.adquirir_bloqueo_mesa', return_value={'ok': False, 'usuario_bloqueo': 'CAJA VB6', 'es_web': False})
    def test_comanda_view_redirige_si_mesa_esta_bloqueada(self, mock_adq, mock_acceso):
        self._login_session('WEB_112233445566')
        resp = self.client.get(reverse('comanda', args=['01', '5', '1001']))
        self.assertRedirects(resp, reverse('seleccion_mesas'), fetch_redirect_response=False)
        mock_adq.assert_called_once_with('01', '5', 10, 'WEB_112233445566')

    @patch('POS.views.services.verificar_estado_ocupacion', return_value={
        'folio': '1001', 'vacia': False, 'bloqueada': True, 'usuario_bloqueo': 'PEDRO', 'puede_retomar': False
    })
    def test_api_verificar_mesa_vacia_informa_bloqueo(self, mock_estado):
        self._login_session('WEB_112233445566')
        resp = self.client.get(reverse('api_verificar_mesa_vacia', args=['01', '5']))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            resp.json(),
            {'bloqueada': True, 'usuario_bloqueo': 'PEDRO', 'puede_retomar': False},
        )
        mock_estado.assert_called_once_with('01', '5', pc_id='WEB_112233445566', usuario_actual_id=10)

        mock_estado.return_value = {
            'folio': '1001', 'vacia': False, 'bloqueada': True, 'usuario_bloqueo': 'GARZON PRUEBA', 'puede_retomar': True
        }
        resp_propio = self.client.get(reverse('api_verificar_mesa_vacia', args=['01', '5']))
        self.assertEqual(resp_propio.status_code, 200)
        self.assertEqual(
            resp_propio.json(),
            {'bloqueada': True, 'usuario_bloqueo': 'GARZON PRUEBA', 'puede_retomar': True},
        )

    @patch('POS.views.services.validar_acceso_folio', return_value={'punto': '01', 'mesa': '5', 'garzon': '01'})
    @patch('POS.views.services.verificar_estado_ocupacion')
    @patch('POS.views.services.retomar_bloqueo_mesa')
    def test_api_retomar_mesa_ok_y_rechazos_409(self, mock_retomar, mock_estado, mock_acceso):
        self._login_session('WEB_NUEVO1111111')

        # 1. Otro usuario o VB6 -> 409
        mock_retomar.return_value = {'ok': False, 'usuario_bloqueo': 'OTRO', 'es_web': False}
        resp_409 = self.client.post(
            reverse('api_retomar_mesa'),
            data=json.dumps({'punto': '01', 'mesa': '5'}),
            content_type='application/json',
        )
        self.assertEqual(resp_409.status_code, 409)
        self.assertEqual(resp_409.json()['status'], 'locked')
        mock_retomar.assert_called_with('01', '5', 10, 'WEB_NUEVO1111111')

        # 2. Mesa propia retomada con consumos -> 200 con url_comanda
        mock_retomar.return_value = {'ok': True, 'retomada': True}
        mock_estado.return_value = {'folio': '1001', 'vacia': False, 'bloqueada': False, 'usuario_bloqueo': '', 'puede_retomar': False}
        resp_ocup = self.client.post(
            reverse('api_retomar_mesa'),
            data=json.dumps({'punto': '01', 'mesa': '5'}),
            content_type='application/json',
        )
        self.assertEqual(resp_ocup.status_code, 200)
        self.assertEqual(resp_ocup.json(), {
            'status': 'ok',
            'libre': False,
            'vacia': False,
            'folio': '1001',
            'url_comanda': reverse('comanda', args=['01', '5', '1001']),
        })

        # 3. Mesa retomada vacía sin consumos -> vacia=True
        mock_estado.return_value = {'folio': '1001', 'vacia': True, 'bloqueada': False, 'usuario_bloqueo': '', 'puede_retomar': False}
        resp_vacia = self.client.post(
            reverse('api_retomar_mesa'),
            data=json.dumps({'punto': '01', 'mesa': '5'}),
            content_type='application/json',
        )
        self.assertEqual(resp_vacia.status_code, 200)
        self.assertTrue(resp_vacia.json()['vacia'])
        self.assertFalse(resp_vacia.json()['libre'])

        # 4. Mesa retomada libre (sin folio activo) -> libre=True
        mock_estado.return_value = None
        resp_libre = self.client.post(
            reverse('api_retomar_mesa'),
            data=json.dumps({'punto': '01', 'mesa': '5'}),
            content_type='application/json',
        )
        self.assertEqual(resp_libre.status_code, 200)
        self.assertEqual(resp_libre.json(), {
            'status': 'ok',
            'libre': True,
            'vacia': True,
            'folio': None,
            'url_comanda': None,
        })

    @patch('POS.views.services.renovar_bloqueo_mesa')
    def test_api_heartbeat_mesa_200_y_409(self, mock_renovar):
        self._login_session('WEB_112233445566')

        mock_renovar.return_value = True
        resp_ok = self.client.post(
            reverse('api_heartbeat_mesa'),
            data=json.dumps({'punto': '01', 'mesa': '5'}),
            content_type='application/json',
        )
        self.assertEqual(resp_ok.status_code, 200)
        self.assertEqual(resp_ok.json(), {'status': 'ok'})

        mock_renovar.return_value = False
        resp_lost = self.client.post(
            reverse('api_heartbeat_mesa'),
            data=json.dumps({'punto': '01', 'mesa': '5'}),
            content_type='application/json',
        )
        self.assertEqual(resp_lost.status_code, 409)
        self.assertEqual(resp_lost.json()['status'], 'lock_lost')

    @patch('POS.views.services.liberar_bloqueo_mesa')
    @patch('POS.views.services.comandar_ticket')
    @patch('POS.views.services.verificar_bloqueo_activo_mesa', return_value=True)
    @patch('POS.views.services.validar_acceso_folio', return_value={'punto': '01', 'mesa': '5', 'garzon': '01'})
    def test_api_cerrar_mesa_y_comandar_liberan_bloqueo(
        self, mock_acceso, mock_lock, mock_comandar, mock_liberar
    ):
        self._login_session('WEB_112233445566')

        resp_cerrar = self.client.post(
            reverse('api_cerrar_mesa'),
            data=json.dumps({'folio': '1001', 'punto': '01', 'mesa': '5', 'comandar': True}),
            content_type='application/json',
        )
        self.assertEqual(resp_cerrar.status_code, 200)
        mock_comandar.assert_called_once_with('1001')
        mock_liberar.assert_called_once_with('01', '5', 'WEB_112233445566')

        mock_comandar.reset_mock()
        mock_liberar.reset_mock()
        resp_com = self.client.post(
            reverse('api_comandar_ticket'),
            data=json.dumps({'folio': '1001'}),
            content_type='application/json',
        )
        self.assertEqual(resp_com.status_code, 200)
        mock_comandar.assert_called_once_with('1001')
        mock_liberar.assert_called_once_with('01', '5', 'WEB_112233445566')

    @patch('POS.views.services.verificar_bloqueo_activo_mesa', return_value=False)
    @patch('POS.views.services.validar_acceso_folio', return_value={'punto': '01', 'mesa': '5', 'garzon': '01'})
    def test_write_endpoints_rechazan_409_si_perdieron_bloqueo(self, mock_acceso, mock_lock):
        self._login_session('WEB_112233445566')
        casos = [
            ('api_agregar_ticket', {
                'folio': '1001',
                'punto': '01',
                'producto_padre': {'producto': 'P1', 'clase': 'C1', 'grupo': 'G1', 'cantidad': 1},
            }),
            ('api_agregar_opciones_menu', {
                'folio': '1001',
                'punto': '01',
                'indice_padre': 10,
                'opciones': [{'producto': 'P2', 'clase': 'C1', 'grupo': 'G2', 'cantidad': 1}],
            }),
            ('api_crear_cuenta', {'folio': '1001'}),
            ('api_mover_producto', {'folio': '1001', 'indice': 10, 'cuenta_destino': '2'}),
            ('api_borrar_ticket', {'folio': '1001', 'subindice': 10}),
            ('api_actualizar_nota', {'folio': '1001', 'subindice': 10, 'nota_nueva': 'SIN SAL'}),
            ('api_actualizar_cubiertos', {'folio': '1001', 'cubiertos': 4}),
            ('api_comandar_ticket', {'folio': '1001'}),
            ('api_anular_ticket', {'folio': '1001'}),
            ('api_anular_mesa', {'folio': '1001'}),
            ('api_cerrar_mesa', {'folio': '1001'}),
        ]
        for name, payload in casos:
            resp = self.client.post(
                reverse(name),
                data=json.dumps(payload),
                content_type='application/json',
            )
            self.assertEqual(resp.status_code, 409, msg=f"{name} debería responder 409 al perder el bloqueo")
            self.assertEqual(resp.json()['status'], 'lock_lost')


class WebPcIdGenerationTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def test_formato_so_ipv4_ipv6_sin_request_y_unicidad(self):
        casos = [
            (
                'Mozilla/5.0 (Linux; Android 13; SM-T500) AppleWebKit/537.36',
                '192.168.1.45',
                r'^WEB_AND_45_[0-9A-F]{4}$',
            ),
            (
                'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15',
                '10.0.0.88',
                r'^WEB_IOS_88_[0-9A-F]{4}$',
            ),
            (
                'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0',
                '192.168.10.12',
                r'^WEB_WIN_12_[0-9A-F]{4}$',
            ),
            (
                'CustomPOSClient/1.0',
                '192.168.1.255',
                r'^WEB_DEV_255_[0-9A-F]{4}$',
            ),
            (
                'Mozilla/5.0 (Windows NT 10.0; Win64; x64)',
                '::1',
                r'^WEB_WIN_V6_[0-9A-F]{4}$',
            ),
        ]
        for ua, ip, patron in casos:
            req = self.factory.get('/', HTTP_USER_AGENT=ua, REMOTE_ADDR=ip)
            pc_id = generar_web_pc_id(req)
            self.assertTrue(pc_id.startswith('WEB_'))
            self.assertLessEqual(len(pc_id), 20)
            self.assertRegex(pc_id, patron)

        # Sin request -> fallback DEV + 0
        pc_sin_req = generar_web_pc_id()
        self.assertLessEqual(len(pc_sin_req), 20)
        self.assertRegex(pc_sin_req, r'^WEB_DEV_0_[0-9A-F]{4}$')

        # Dos llamadas desde el mismo equipo/IP generan sufijos distintos
        req_mismo = self.factory.get(
            '/',
            HTTP_USER_AGENT='Mozilla/5.0 (Windows NT 10.0; Win64; x64)',
            REMOTE_ADDR='192.168.1.12',
        )
        ids = {generar_web_pc_id(req_mismo) for _ in range(10)}
        self.assertGreater(len(ids), 1)
