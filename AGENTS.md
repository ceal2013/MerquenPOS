# AGENTS.md — Reglas de Desarrollo de MerquenPOS

Guía concisa y obligatoria para cualquier desarrollador o agente. El detalle se consulta **bajo demanda** en:
- [`docs/arquitectura.md`](docs/arquitectura.md): inventario de tablas legacy, convenciones SQL, mapa de los 17 endpoints AJAX y reglas de negocio profundas.
- [`docs/despliegue_iis.md`](docs/despliegue_iis.md): instalación/actualización en Windows Server + IIS (`deploy/*.example`, `collectstatic`, `/health/`).

---

## 1. Propósito y Alcance

**MerquenPOS** es un módulo web satélite en **Django 5.2** para **garzones con tablets** en la LAN/Wi-Fi de restaurantes y hoteles. Comparte la base **SQL Server legacy** con el sistema de escritorio **VB6**.

- **Incluido:** login táctil, plano de mesas por punto (auto-refresco 30 s, respeta bloqueos `ControlMesas`), apertura de mesas y cubiertos (`1`–`999`), subcuentas y traspasos, catálogo y búsqueda, variedades, notas, menús armables (parciales), envío de comandas a despacho.
- **Fuera de alcance (solo VB6):** cierre de caja, pagos, boletas/facturas, pre-cuenta (`CtasMesas.Cuenta = '1'`), turnos, mantenedores maestros y procesos hoteleros/contables.

## 2. Estructura y Ediciones Quirúrgicas

Directorios clave: `MerquenPOS/` (settings, urls, login, `/health/`), `POS/` (`services/` única capa SQL, `views.py`, `urls.py`, `tests/`), `templates/` (`base.html` + `login.html` + `POS/mesas.html` + `POS/comanda.html`), `static/` (`POS/js/`: `common.js`, `mesas.js`, `comanda_*.js`; `POS/css/`; `vendor/` offline), `deploy/` (plantillas IIS), `docs/`. Árbol completo en `docs/arquitectura.md`.

**Norma obligatoria:** en `POS/services/`, `POS/views.py`, `static/POS/js/`, `templates/POS/comanda.html` y `templates/POS/mesas.html` hacer cambios **acotados y quirúrgicos** solo sobre lo relacionado con la tarea. Nunca reescribir archivos completos, reformatear líneas ajenas ni alterar lógica no solicitada.

## 3. Stack y Configuración Multi-Hotel

- Python 3.11+ **64-bit**, Django `5.2.12`, `mssql-django==1.7`, `pyodbc==5.3.0`, **ODBC Driver 17**, `python-dotenv`, `wfastcgi` (IIS). `LANGUAGE_CODE='es-cl'`, `TIME_ZONE='America/Santiago'`.
- **Frontend:** HTML5, CSS3, Bootstrap 5.3 y Font Awesome 6.4 **locales**, JavaScript Vanilla. **Prohibido** frameworks JS pesados, pipelines de build (Node/npm/Vite/Webpack) y CDNs externos.
- **Multi-hotel:** prohibido hardcodear `SECRET_KEY`, credenciales, nombres de BD, IPs o dominios de clientes. Todo va en `.env`: `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `DJANGO_SECRET_KEY`, `DJANGO_LOG_LEVEL`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_DRIVER`, `DB_CONN_MAX_AGE`, `CATALOG_CACHE_TTL`.
- Con `DJANGO_DEBUG=False`, `settings.py` lanza `ImproperlyConfigured` si la `SECRET_KEY` está vacía o es un placeholder. Mantener esa validación.
- Toda variable nueva se documenta en `.env.example`. `.env`, `web.config` reales, `logs/` y `staticfiles/` **nunca** se versionan.
- Cookies LAN sin SSL: `SESSION_COOKIE_SECURE=False`, `CSRF_COOKIE_SECURE=False`; mantener `HTTPONLY`, `SAMESITE='Lax'`, `NOSNIFF`, `X_FRAME_OPTIONS='DENY'`, sesión 4 h.

## 4. Base de Datos Legacy (CRÍTICO)

1. **Sin ORM para tablas legacy:** `POS/models.py` vacío. **Prohibido** crear modelos administrados, `makemigrations` o `migrate` que alteren tablas compartidas con VB6. `/admin/` permanece deshabilitado.
2. **SQL crudo solo en `POS/services/`** con `connection.cursor()`. Prohibido SQL en `views.py` u otros módulos.
3. **100 % parametrizado** con `%s`. Prohibido concatenar entradas de usuario en SQL (única excepción: nombre de tabla desde la whitelist interna `destinos_impresion` y placeholders `%s` dinámicos para `IN`).
4. **Campos `CHAR` legacy:** limpiar siempre con `.strip()` o `LTRIM(RTRIM(...))`.
5. **`@transaction.atomic`** en escrituras múltiples y reserva de correlativos (`generar_nuevo_folio`, `crear_nueva_cuenta`, `crear_cuenta_extra`, `agregar_producto_consumo`, `agregar_opciones_a_menu_existente`, `comandar_ticket`).
6. **Fecha contable:** usar `Turno.FechaProceso`, nunca la fecha del SO.
7. **Contraseñas en texto plano** (`Usuarios.Password`) por compatibilidad VB6: no alterar ni hashear sin migración coordinada.
8. Convenciones: `Status '0'` = activo, `'1'` = cerrado/anulado (en `ControlMesas`, `'1'` = bloqueada); `sw` nulo/`''`/`'0'` = válido; `Consumos.Flag '0'`/`''`/NULL = pendiente, `'1'` = comandado; en menús, `Indice == SubIndice` en el padre y los hijos llevan `Valor = 0`. Detalle en `docs/arquitectura.md`.

## 5. Seguridad, Integridad y UX Táctil

- **Anti-IDOR:** en endpoints sobre `folio`/`punto`/`mesa`, validar que la cuenta exista y esté activa (`Status = '0'`) y respetar permisos de garzón/supervisor.
- **Errores:** validar JSON y campos devolviendo `400`/`403` limpios. Nunca exponer trazas ni mensajes ODBC/SQL: `logger.exception(...)` y `500` genérico.
- **XSS:** evitar `innerHTML` con datos de BD/usuario; usar `textContent`/`escapeHtml`.
- **Precios:** el servidor ignora el precio del navegador y usa `obtener_precio_producto`; cantidades `> 0`.
- **Anulaciones:** `api_anular_mesa` solo mesas vacías (`403` con consumos); `api_anular_ticket` con consumos solo admin/supervisor.
- **Doble envío / confirmación:** deshabilitar botones críticos durante el `fetch` y esperar `2xx` antes de cambiar estado local o redirigir.
- **Concurrencia:** `comandar_ticket` debe ser seguro ante envíos simultáneos sobre el mismo `Folio`.
- **Rendimiento:** `CONN_MAX_AGE` (60 s), `@never_cache` en pantallas operativas, caché de catálogo (`CATALOG_CACHE_TTL`), estáticos servidos por IIS.
- **UX tablet:** objetivos táctiles amplios, alto contraste, `touch-action: manipulation`. Prohibido `alert()`/`prompt()`/`confirm()` nativos: usar modales Bootstrap y Toasts.
- **Observabilidad:** `GET /health/` (sin login, `GET`/`HEAD`) ejecuta `SELECT 1`; `503` genérico si falla. Logs en `logs/merquenpos.log` con rotación.

## 6. Pruebas y Calidad

- Comando oficial: `python manage.py test` (Windows: `.\venv\Scripts\python.exe manage.py test`). Pruebas con `SimpleTestCase` y mocks, sin SQL Server real.
- Ejecutarlo antes de cerrar cualquier cambio; agregar/actualizar pruebas al modificar `POS/services/`, `POS/views.py` o `MerquenPOS/views.py`.
- Comentarios solo técnicos y concisos; prohibido código muerto comentado o comentarios conversacionales.
- Mantener sincronizados `requirements.txt`, `README.md`, `.env.example` y `docs/` cuando cambien dependencias, variables o pasos de instalación.

## 7. Flujo Git (Desarrollador Único, GitHub `origin` como respaldo)

1. **Nunca** commitear directo en `main`. Una rama por cambio:
   ```bash
   git checkout main
   git pull origin main
   git checkout -b <tipo>/<tema>
   ```
   Prefijos: `feat/`, `fix/`, `refactor/`, `docs/`, `chore/`.
2. **Commits atómicos en español** (Conventional Commits), p. ej. `fix(comanda): evitar doble envio al confirmar`.
3. **Antes de fusionar:** `python manage.py test` en verde y revisar `git status`/`git diff` para que `.env`, credenciales o temporales nunca entren al commit.

### Compuerta de aprobación (OBLIGATORIA)
El agente **NO** hace `git merge` a `main` ni `git push` por su cuenta. Al terminar: commit en la rama, detenerse y entregar resumen de cambios y resultado de las pruebas. **Solo tras confirmación explícita del usuario:**
```bash
git checkout main
git merge --no-ff <rama>
git push origin main
git branch -d <rama>
```

### Respaldo y reversión
- Antes de cambios estructurales o de seguridad grandes: `git tag -a v1.0-estable -m "Respaldo previo a mejoras"` y `git push origin --tags`.
- Descartar rama sin fusionar: `git checkout main` y `git branch -D <rama>`.
- Revertir un merge ya subido: `git revert -m 1 <hash-merge>` y `git push origin main`.
- **Producción (IIS):** solo `git pull origin main`; nunca editar código ni hacer `git push` desde el servidor. Pasos de despliegue en `docs/despliegue_iis.md`.
