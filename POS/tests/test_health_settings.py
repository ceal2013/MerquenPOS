from pathlib import Path
from unittest.mock import patch
from django.conf import settings
from django.test import SimpleTestCase


class SettingsConfigurationTests(SimpleTestCase):
    def test_settings_include_persistent_connections_and_security_headers(self):
        self.assertEqual(settings.DATABASES['default']['CONN_MAX_AGE'], 60)
        self.assertEqual(settings.CACHES['default']['BACKEND'], 'django.core.cache.backends.locmem.LocMemCache')
        self.assertGreaterEqual(settings.CATALOG_CACHE_TTL, 0)
        self.assertGreaterEqual(settings.MESA_LOCK_TTL, 1)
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

    def test_favicon_redirects_to_static_icon(self):
        response = self.client.get('/favicon.ico')
        self.assertEqual(response.status_code, 301)
        self.assertEqual(response['Location'], '/static/merquenpos.ico')


class DeployAndDocsStructureTests(SimpleTestCase):
    def test_deploy_templates_and_docs_exist(self):
        base = Path(settings.BASE_DIR)
        for rel in (
            'deploy/web.config.example',
            'deploy/staticfiles_web.config.example',
            'docs/arquitectura.md',
            'docs/despliegue_iis.md',
        ):
            self.assertTrue((base / rel).is_file(), msg=f"Falta {rel}")
