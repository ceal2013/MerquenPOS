import json
from pathlib import Path
from unittest.mock import patch
from django.conf import settings
from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from django.urls import reverse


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

    @patch('POS.views.services.liberar_bloqueos_sesion')
    @patch('POS.views.services.obtener_turno_activo', return_value={'fecha': '17/11/2026', 'turno_texto': 'DIA'})
    @patch('POS.views.services.getEstadoMesas', return_value=[
        {'numero': '1', 'estado': 'libre', 'bloqueada': False, 'usuarioBloqueo': ''}
    ])
    @patch('POS.views.services.getPuntosVenta', return_value=[{'codigo': '01', 'nombre': 'SALON'}])
    def test_mesas_template_uses_modern_palette_and_subtle_libre(
        self, mock_puntos, mock_mesas, mock_turno, mock_liberar
    ):
        self._login_session()
        response = self.client.get(reverse('seleccion_mesas'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'vendor/bootstrap/css/bootstrap.min.css')
        self.assertContains(response, 'vendor/fontawesome/css/all.min.css')
        self.assertContains(response, 'POS/css/mesas.css')
        self.assertContains(response, 'POS/js/common.js')
        self.assertContains(response, 'POS/js/mesas.js')
        self.assertContains(response, 'manifest.json')
        self.assertContains(response, 'opacity: 0.7;')
        self.assertContains(response, 'id="modalRetomarMesa"')
        self.assertContains(response, 'id="btn-confirmar-retomar-mesa"')
        self.assertNotContains(response, 'cdn.jsdelivr.net')
        self.assertNotContains(response, 'cdnjs.cloudflare.com')

        css_mesas = (Path(settings.BASE_DIR) / 'static' / 'POS' / 'css' / 'mesas.css').read_text(encoding='utf-8')
        self.assertIn('--border-libre: #cbd5e1;', css_mesas)
        self.assertIn('--border-ocupada: #93c5fd;', css_mesas)
        self.assertIn('--border-impresa: #fca5a5;', css_mesas)

    @patch('POS.views.services.adquirir_bloqueo_mesa', return_value={'ok': True})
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
        self, mock_turno, mock_fam, mock_npunto, mock_det, mock_cons, mock_acceso, mock_bloqueo
    ):
        self._login_session()
        response = self.client.get(reverse('comanda', args=['01', '1', '1001']))
        self.assertEqual(response.status_code, 200)
        mock_acceso.assert_called_once()
        self.assertContains(response, 'vendor/bootstrap/css/bootstrap.min.css')
        self.assertContains(response, 'vendor/fontawesome/css/all.min.css')
        self.assertContains(response, 'POS/css/comanda.css')
        self.assertContains(response, 'POS/js/common.js')
        self.assertContains(response, 'POS/js/comanda_state.js')
        self.assertContains(response, 'POS/js/comanda_catalogo.js')
        self.assertContains(response, 'POS/js/comanda_menu.js')
        self.assertContains(response, 'POS/js/comanda_ticket.js')
        self.assertContains(response, 'manifest.json')
        self.assertContains(response, 'id="modalMultiplicador"')
        self.assertContains(response, 'id="modalInactividad"')
        self.assertContains(response, 'id="cuenta-regresiva-inactividad"')
        self.assertContains(response, 'id="btn-seguir-atendiendo-inactividad"')
        self.assertContains(response, 'id="btn-salir-inactividad"')
        self.assertContains(response, 'data-folio="1001"')
        self.assertContains(response, 'data-punto="01"')
        self.assertNotContains(response, 'cdn.jsdelivr.net')
        self.assertNotContains(response, 'cdnjs.cloudflare.com')

        css_comanda = (Path(settings.BASE_DIR) / 'static' / 'POS' / 'css' / 'comanda.css').read_text(encoding='utf-8')
        js_comanda_ticket = (Path(settings.BASE_DIR) / 'static' / 'POS' / 'js' / 'comanda_ticket.js').read_text(encoding='utf-8')
        self.assertIn('--color-grupo: #0ea5e9;', css_comanda)
        self.assertIn('.nota-ticket', css_comanda)
        self.assertNotIn("noteElement.className = 'text-warning", js_comanda_ticket)


class TemplateStructureAndTouchUxTests(SimpleTestCase):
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

    def test_all_pos_js_files_have_no_django_tags_or_native_dialogs(self):
        js_dir = Path(settings.BASE_DIR) / 'static' / 'POS' / 'js'
        js_files = sorted(js_dir.glob('*.js'))
        self.assertTrue(js_files, msg="Debe existir al menos un archivo JS en static/POS/js/")
        for js_path in js_files:
            js_content = js_path.read_text(encoding='utf-8')
            self.assertNotIn('{{', js_content, msg=f"Etiqueta Django '{{{{' detectada en {js_path.name}")
            self.assertNotIn('{%', js_content, msg=f"Etiqueta Django '{{%' detectada en {js_path.name}")
            for dialog_fn in ('alert(', 'prompt(', 'confirm('):
                self.assertNotIn(dialog_fn, js_content, msg=f"Diálogo nativo '{dialog_fn}' detectado en {js_path.name}")
