# Despliegue en Windows Server + IIS (wfastcgi)

> Guía de consulta bajo demanda. Reglas duras y flujo Git en [`AGENTS.md`](../AGENTS.md).
> En servidores de clientes **solo** se ejecuta `git pull origin main`; nunca editar código ni hacer `git push` desde producción.

## 1. Instalación inicial

1. **Requisitos:** Python 3.11+ **64-bit**, ODBC Driver 17 for SQL Server, rol IIS con **CGI** habilitado.
2. **Clonar** el repositorio en una ruta del servidor (ej. `C:\Web\MerquenPOS`).
3. **Entorno virtual 64-bit e instalación de dependencias:**
   ```powershell
   cd C:\Web\MerquenPOS
   python -m venv venv
   .\venv\Scripts\activate
   pip install -r requirements.txt
   ```
4. **Archivo `.env`:** copiar `.env.example` a `.env` y completar los valores del hotel. En producción: `DJANGO_DEBUG=False`, `DJANGO_SECRET_KEY` única por cliente, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS` y credenciales SQL Server. Nunca versionar `.env`.
5. **Registrar wfastcgi en IIS** (una sola vez por servidor):
   ```powershell
   .\venv\Scripts\wfastcgi-enable
   ```
6. **`web.config` del sitio:** copiar `deploy/web.config.example` a la raíz del proyecto como `web.config` y ajustar rutas (`PYTHONPATH`, `scriptProcessor`). El archivo real está en `.gitignore`.
7. **Archivos estáticos:**
   ```powershell
   python manage.py collectstatic --noinput
   ```
   Copiar `deploy/staticfiles_web.config.example` a `staticfiles\web.config` y crear en IIS un directorio virtual `/static` que apunte a `staticfiles\`, para que IIS sirva los estáticos sin invocar a Python.
8. **Permisos:** conceder al grupo `IIS_IUSRS` lectura/ejecución sobre la carpeta del proyecto y el `venv`. **Obligatorio:** otorgar permisos de **Lectura y Escritura (Modificar)** al usuario/grupo `IIS_IUSRS` sobre la carpeta `logs\` en Windows Server para que `RotatingFileHandler` (`logs\merquenpos.log`) no falle al arrancar FastCGI (`wfastcgi`).
9. **Application Pool:** sin código administrado, pipeline integrado; reciclar tras cualquier cambio.

## 2. Actualización de una instalación existente

Con el `venv` activado y `.env` validado:

1. `git pull origin main`
2. `pip install -r requirements.txt` (solo si cambió `requirements.txt`)
3. `python manage.py collectstatic --noinput` (solo si cambió `static/`). **No usar `--clear`** sin respaldar `staticfiles\web.config`.
4. Reciclar el Application Pool o reiniciar el sitio (o `iisreset`) tras cambios en `.py` o `.env`.

## 3. Diagnóstico con `/health/`

`GET /health/` no requiere login y ejecuta `SELECT 1` en SQL Server:

| Respuesta | Significado |
| :--- | :--- |
| `200` `{"status": "ok", "database": "ok"}` | Aplicación y base de datos operativas |
| `503` `{"status": "error", "database": "unavailable"}` | La BD no responde; ver detalle en `logs\merquenpos.log` |

Verificación en terreno: abrir `/health/`, cargar el login, iniciar sesión con un garzón y ver el plano de mesas desde una tablet de la red local.

## 4. Concurrencia de mesas y caché en memoria

La variable `MESA_LOCK_TTL` en `.env` (por defecto `330` segundos = 5 min 30 s) controla la vigencia en `django.core.cache` del heartbeat de los bloqueos web (`ControlMesas.Pc = 'WEB_*'`). Debe mantenerse por encima de los 5 minutos (`300 s`) de inactividad del navegador.

> **Nota sobre `LocMemCache`:** La configuración por defecto usa `LocMemCache` (heartbeats de `ControlMesas`, caché de catálogo y rate limiting de login), lo que asume **un único proceso worker FastCGI (`wfastcgi`)** en el Application Pool de IIS. Si en el futuro se habilitan múltiples procesos worker, deberá configurarse un backend de caché compartido (ej. Redis o Memcached).

## 5. Logs

`logs\merquenpos.log` rota automáticamente (5 MB, 5 respaldos). Nivel configurable con `DJANGO_LOG_LEVEL` (por defecto `INFO`).

> **Importante:** En Windows Server, asegúrate de que el grupo `IIS_IUSRS` tenga permisos de **Lectura y Escritura (Modificar)** sobre `logs\`. Sin ese permiso, `RotatingFileHandler` fallará al iniciar el proceso FastCGI (`wfastcgi`) y el sitio devolverá error `500`.
