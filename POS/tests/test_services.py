from unittest.mock import MagicMock, patch
from django.test import SimpleTestCase

from POS import services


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

    def test_services_package_reexports_all_public_functions(self):
        self.assertEqual(len(services.__all__), 43)
        for name in services.__all__:
            self.assertTrue(hasattr(services, name), msg=f"Falta re-exportar {name} en POS.services")
            self.assertTrue(callable(getattr(services, name)), msg=f"{name} debe ser invocable")
