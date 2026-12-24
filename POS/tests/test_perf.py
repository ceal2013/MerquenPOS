from pathlib import Path
from unittest.mock import MagicMock, patch
from django.conf import settings
from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from POS import services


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


class OfflineAssetsTests(SimpleTestCase):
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
            'POS/js/common.js',
            'POS/js/mesas.js',
            'POS/css/comanda.css',
            'POS/js/comanda_state.js',
            'POS/js/comanda_catalogo.js',
            'POS/js/comanda_menu.js',
            'POS/js/comanda_ticket.js',
        ]
        for rel in required_files:
            file_path = base_static / rel
            self.assertTrue(file_path.is_file(), msg=f"Falta archivo estático requerido: {rel}")
            self.assertGreater(file_path.stat().st_size, 0, msg=f"Archivo estático vacío: {rel}")
        self.assertFalse(
            (base_static / 'POS/js/comanda.js').exists(),
            msg="El archivo monolítico POS/js/comanda.js debe estar eliminado.",
        )

    def test_templates_have_no_external_cdns(self):
        base = Path(settings.BASE_DIR)
        for tpl_rel in ('templates/base.html', 'templates/login.html', 'templates/POS/mesas.html', 'templates/POS/comanda.html'):
            content = (base / tpl_rel).read_text(encoding='utf-8')
            self.assertNotIn('cdn.jsdelivr.net', content, msg=f"CDN detectado en {tpl_rel}")
            self.assertNotIn('cdnjs.cloudflare.com', content, msg=f"CDN detectado en {tpl_rel}")
            self.assertNotIn('fonts.googleapis.com', content, msg=f"CDN detectado en {tpl_rel}")
