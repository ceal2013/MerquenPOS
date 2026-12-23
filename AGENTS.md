# AGENTS.md — Memoria Técnica y Reglas de Desarrollo de MerquenPOS

Este archivo define la arquitectura real, las restricciones críticas de la base de datos legacy, los estándares de ingeniería y el flujo de Git obligatorios para cualquier desarrollador o agente que trabaje en **MerquenPOS**. Toda información aquí documentada refleja exclusivamente el estado verificado del repositorio.

---

## 1. Propósito y Alcance del Sistema

**MerquenPOS** es un módulo web satélite construido en **Django 5.2** (`Django==5.2.12`), diseñado específicamente para **garzones operando con tablets** (y dispositivos móviles táctiles) dentro de la red local (LAN/Wi-Fi) de restaurantes y hoteles. Se conecta en tiempo real a la misma base de datos **Microsoft SQL Server legacy** compartida con el sistema principal de escritorio desarrollado en **Visual Basic 6 (VB6)**.

### Alcance incluido (Módulo Web Satélite)
- Inicio de sesión táctil para usuarios vigentes y control de sesión personalizada.
- Visualización en tiempo real del plano de mesas por punto de venta (con auto-refresco cada 30 segundos) respetando bloqueos de concurrencia de VB6 (`ControlMesas`).
- Apertura de mesas con ingreso de cubiertos (`1` a `999`), modificación de cubiertos en línea y detección/anulación de mesas vacías ("mesas fantasma").
- Gestión de subcuentas dentro de una misma mesa y traspaso de productos comandados entre subcuentas.
- Navegación jerárquica de catálogo por punto de venta y búsqueda predictiva por nombre de producto.
- Selección de variedades predefinidas, edición de notas de preparación y confección/completado parcial (por tiempos/marchas) de menús armables.
- Envío de comandas pendientes a las tablas de despacho/impresión de cocina y áreas de preparación.

### Fuera de alcance (Exclusivo del sistema VB6 de escritorio)
- Cierre de caja, registro de pagos y arqueos.
- Emisión de boletas, facturas y documentos tributarios electrónicos.
- Emisión de pre-cuenta impresa (`CtasMesas.Cuenta = '1'`).
- Apertura y cierre de turnos contables (`Turno`).
- Mantenedores maestros (productos, tarifas, usuarios, garzones, puntos de venta, mesas).
- Procesos administrativos y hoteleros (gestión de habitaciones, convenios, cuentas de personal, contabilidad).

---

## 2. Estructura del Repositorio y Regla de Ediciones Quirúrgicas

```text
MerquenPOS/
├── manage.py                     # Utilidad administrativa de Django
├── requirements.txt              # Dependencias fijadas de Python
├── .env.example                  # Plantilla de variables de entorno multi-hotel
├── .gitignore                    # Excluye venv/, env/, __pycache__/, .env, .vscode/, db.sqlite3
├── README.MD                     # Documentación general, instalación y despliegue
├── AGENTS.md                     # Memoria técnica, reglas y flujo Git (este archivo)
├── MerquenPOS/                   # Configuración global del proyecto Django
│   ├── settings.py               # .env, BD mssql, sesiones (4h), cabeceras LAN, logging
│   ├── urls.py                   # Rutas raíz: login, logout y /pos/ (/admin/ deshabilitado)
│   ├── views.py                  # login_global_view (rate limit) y logout_global
│   ├── decorators.py             # @custom_login_required (valida 'usuario_activo' en sesión)
│   ├── wsgi.py                   # Punto de entrada WSGI para IIS / wfastcgi
│   └── asgi.py                   # Punto de entrada ASGI generado por Django
├── POS/                          # Aplicación principal del Punto de Venta
│   ├── services.py               # (~1.246 líneas) Única capa de SQL Server (5 bloques funcionales)
│   ├── views.py                  # (~457 líneas) 3 vistas HTML y 17 endpoints AJAX JSON
│   ├── urls.py                   # Definición de rutas bajo /pos/
│   ├── tests.py                  # (~222 líneas) 12 pruebas unitarias con SimpleTestCase y mocks
│   ├── models.py                 # Vacío (NO usar modelos administrados del ORM)
│   ├── admin.py                  # Sin registros (admin de Django deshabilitado)
│   ├── apps.py                   # Configuración de la app POS
│   └── migrations/               # Sin migraciones propias (solo __init__.py)
├── templates/
│   ├── login.html                # (~171 líneas) Pantalla táctil de inicio de sesión
│   └── POS/
│       ├── mesas.html            # (~204 líneas) Plano de mesas, tabs por punto y modales táctiles
│       └── comanda.html          # (~258 líneas) Ticket, catálogo, subcuentas y menús armables
└── static/
    ├── logomerquen.png           # Logotipo corporativo
    ├── merquenpos.ico            # Favicon del sistema
    ├── manifest.json             # Manifiesto PWA ligero (modo standalone, sin Service Worker)
    ├── icons/                    # Íconos PNG cuadrados para pantalla de inicio (192x192, 512x512)
    ├── POS/                      # CSS y JS propios cacheables por IIS
    │   ├── css/                  # mesas.css, comanda.css
    │   └── js/                   # mesas.js, comanda.js
    └── vendor/                   # Dependencias locales offline (sin CDN externo)
        ├── bootstrap/            # Bootstrap 5.3.3 (CSS y JS bundle)
        └── fontawesome/          # Font Awesome 6.4.0 (CSS y webfonts/)
```

### Notas estructurales verificadas
- `POS/services.py` está organizado en 5 bloques explícitos: **(1)** Configuración global y login, **(2)** Plano de mesas, **(3)** Gestión de cuentas y folios, **(4)** Catálogo de menú dinámico y **(5)** Gestión de la comanda (`Consumos`) y despacho.
- `POS/views.py` mantiene en `abrir_mesa_view` referencias GET a `POS/confirmar_anulacion.html` y `POS/cubiertos.html`, plantillas que no existen en `templates/POS/` porque la operación actual desde `templates/POS/mesas.html` resuelve apertura de cubiertos y anulación de mesas vacías mediante modales Bootstrap y endpoints AJAX.
- `STATIC_ROOT` apunta a `BASE_DIR / 'staticfiles'` (generado en servidor mediante `collectstatic`).

### Regla estricta para archivos grandes (Ediciones Quirúrgicas)
Los siguientes archivos concentran la mayor parte de la lógica y la interfaz:
- `POS/services.py`
- `POS/views.py`
- `templates/POS/comanda.html`
- `templates/POS/mesas.html`

**Norma obligatoria:** Realizar siempre cambios acotados y quirúrgicos únicamente sobre las funciones, endpoints o bloques HTML/JS/CSS directamente relacionados con la tarea actual. **Nunca** reescribir estos archivos completos innecesariamente, no reformatear líneas ajenas y no alterar lógica funcional no solicitada.

---

## 3. Stack Tecnológico y Configuración Multi-Hotel

| Capa | Tecnología / Estándar |
| :--- | :--- |
| **Runtime** | Python 3.11+ **64-bit** |
| **Framework Backend** | Django 5.x (`Django==5.2.12`) |
| **Conector SQL Server** | `mssql-django==1.7`, `pyodbc==5.3.0`, **ODBC Driver 17 for SQL Server** |
| **Configuración** | `python-dotenv==1.2.2` (carga explícita de `BASE_DIR / '.env'`) |
| **Servidor IIS** | `wfastcgi==3.0.0` |
| **Frontend** | HTML5, CSS3, **Bootstrap 5.3**, Font Awesome 6.4, **JavaScript Vanilla (ES6+)** |
| **Localización** | `LANGUAGE_CODE = 'es-cl'`, `TIME_ZONE = 'America/Santiago'` (`USE_I18N=True`, `USE_TZ=True`) |

- **Restricción de frontend:** No introducir frameworks JS pesados (React, Vue, Angular, etc.) ni pipelines de compilación (Node, npm, Vite, Webpack). El proyecto se despliega directamente en Windows Server/IIS sin paso de build JS.
- **Configuración agnóstica por entorno (multi-hotel):** Prohibido hardcodear `SECRET_KEY`, credenciales de SQL Server, nombres de base de datos, IPs o dominios de clientes en código fuente o plantillas. Toda parametrización por hotel se inyecta desde `.env`:
  - Servidor y seguridad: `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `DJANGO_SECRET_KEY`, `DJANGO_LOG_LEVEL` (opcional, por defecto `INFO`).
  - Base de datos y rendimiento: `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_DRIVER`, `DB_CONN_MAX_AGE`, `CATALOG_CACHE_TTL` (por defecto `120` s; `0` desactiva el caché de catálogo).
- **Validación de secretos en producción:** Con `DJANGO_DEBUG=False`, `MerquenPOS/settings.py` lanza `ImproperlyConfigured` si `DJANGO_SECRET_KEY` está vacía o conserva los placeholders de desarrollo (`django-insecure-dev-key-change-me` o `escribe_aqui_una_clave_secreta_para_produccion`).
- **Higiene de entorno:** Toda variable de entorno nueva debe documentarse inmediatamente en `.env.example`. El archivo `.env` real **nunca** se versiona y debe permanecer siempre en `.gitignore`.
- **Cookies en LAN sin SSL:** Actualmente `SESSION_COOKIE_SECURE = False` y `CSRF_COOKIE_SECURE = False` para operación en redes LAN HTTP internas, manteniendo `SESSION_COOKIE_HTTPONLY = True`, `SESSION_COOKIE_SAMESITE = 'Lax'`, `CSRF_COOKIE_SAMESITE = 'Lax'`, `SECURE_CONTENT_TYPE_NOSNIFF = True`, `X_FRAME_OPTIONS = 'DENY'`, `SESSION_COOKIE_AGE = 14400` (4 h) y `SESSION_SAVE_EVERY_REQUEST = True`.

---

## 4. Arquitectura Backend y Base de Datos Legacy (CRÍTICO)

### Reglas inviolables de persistencia
1. **Sin ORM para tablas legacy:** `POS/models.py` está vacío intencionalmente. **Prohibido** crear modelos administrados, ejecutar `makemigrations` o aplicar `migrate` que alteren o creen restricciones sobre tablas legacy compartidas con VB6. El panel `/admin/` permanece deshabilitado en `MerquenPOS/urls.py`.
2. **SQL crudo centralizado en `POS/services.py`:** Prohibido escribir consultas SQL en `views.py` o en cualquier otro módulo. Todo acceso a datos se ejecuta con `connection.cursor()` dentro de `POS/services.py`.
3. **Consultas 100% parametrizadas:** Utilizar siempre placeholders `%s` (`cursor.execute(sql, params)` / `cursor.executemany`). **Prohibido** concatenar o interpolar entradas de usuario dentro de cadenas SQL. (La única interpolación controlada permitida es el nombre de tabla desde la whitelist interna `destinos_impresion` y placeholders `%s` dinámicos para listas `IN`.)
4. **Limpieza de campos `CHAR` legacy:** VB6 suele dejar espacios a la derecha en columnas `CHAR`; limpiar siempre cadenas con `.strip()` en Python o `LTRIM(RTRIM(...))` en SQL.
5. **Transacciones atómicas (`@transaction.atomic`):** Toda operación crítica de escritura múltiple o reserva de correlativos debe ejecutarse bajo `@transaction.atomic`. Actualmente lo aplican: `generar_nuevo_folio`, `crear_nueva_cuenta`, `crear_cuenta_extra`, `agregar_producto_consumo`, `agregar_opciones_a_menu_existente` y `comandar_ticket`.

### Tablas legacy reales verificadas en `POS/services.py`

| Categoría | Tabla | Columnas relevantes usadas en código | Propósito |
| :--- | :--- | :--- | :--- |
| **Configuración** | `ValoresPOS` | `NCliente` | Nombre del local/restaurante mostrado en login y cabecera. |
| **Acceso y personal** | `Usuarios` | `Id`, `Nombre`, `Password`, `Cargo`, `Admin`, `Supervisor`, `Garzon`, `Vigente` | Usuarios vigentes (`Vigente = 'S'`), roles y vínculo a garzón. |
| **Acceso y personal** | `Garzones` | `Codigo`, `Nombre` | Maestro de garzones para mostrar responsable de mesa. |
| **Control operativo** | `Turno` | `FechaProceso`, `Turno` (`'1'`, `'2'`, `'3'`) | Fecha contable y turno activo (`1: Desayuno`, `2: Almuerzo`, `3: Cena`). **Usar siempre `FechaProceso`, nunca la fecha del SO.** |
| **Control operativo** | `Puntos` | `Codigo`, `Nombre` | Puntos de venta / sectores (Salón, Terraza, Bar, etc.). |
| **Control operativo** | `Mesas` | `Punto`, `Mesa` | Catálogo de mesas por punto de venta (ordenadas por `LEN(Mesa), Mesa`). |
| **Control operativo** | `ControlMesas` | `PVenta`, `NumMesa`, `Usuario`, `Status` | Bloqueo de concurrencia (`Status = '1'` indica mesa en uso por otro usuario/VB6). |
| **Control operativo** | `NumTables` | `Folio` | Reserva correlativa de folios (entero incremental formateado a 7 dígitos con `zfill(7)`). |
| **Cuentas** | `CtasMesas` | `Punto`, `Mesa`, `Garzon`, `Cubiertos`, `Hora`, `Status`, `Tipo`, `Docto`, `Fecha`, `Folio`, `Turno`, `Dscto`, `Cuenta`, `Hab`, `Propina`, `sw`, `Cuentas`, `Total`, `Convenio`, `Atencion`, `Habitacion`, `FolioCnv`, `Sucursal`, `Paquete`, `Admin`, `CCosto`, `Personal`, `TotalPersonal`, `Moneda` | Cabecera de cuenta y subcuentas por mesa (`Moneda = 'P'`). |
| **Catálogo** | `Familias` | `Clase`, `NClase` | Nivel 1 del catálogo. |
| **Catálogo** | `Grupos` | `Clase`, `Grupo`, `NGrupo`, `Vigente` | Nivel 2 del catálogo (`Vigente = 'S'`). |
| **Catálogo** | `GrupoPuntos` | `Punto`, `Clase`, `Grupo` | Habilita familias y grupos por cada punto de venta. |
| **Catálogo** | `Productos` | `Clase`, `Grupo`, `Producto`, `NProducto`, `Valor`, `Menu`, `Baja`, `Despacho`, `Despacho2` | Productos activos (`Baja <> 'S'`), flag de menú y destinos de despacho. |
| **Catálogo** | `Tarifas` | `Punto`, `Clase`, `Grupo`, `Codigo`, `Valor` | Precios diferenciados por punto de venta (`ISNULL(t.Valor, p.Valor)`). |
| **Catálogo** | `Variedades` | `VClase`, `VGrupo`, `VProducto`, `Variedad` | Opciones rápidas de preparación/cocción por producto. |
| **Catálogo** | `Menus` | `Familia`, `Seccion`, `Codigo`, `Menu`, `Clase`, `Grupo`, `Producto` | Definición de opciones de menús armables por categoría (`Menu` `'0'..'5'`). |
| **Consumos** | `Consumos` | `SubIndice` (identidad via `OUTPUT INSERTED.SubIndice`), `Indice`, `Folio`, `Punto`, `Mesa`, `Clase`, `Grupo`, `Producto`, `Cantidad`, `Valor`, `Valorreal`, `Cuenta`, `Nota`, `Flag`, `Status`, `sw`, `Menu`, `mClase`, `mGrupo`, `mCodigo`, `Id`, `Fecha`, `Turno`, `Hora`, `Pc`, `Tipo`, `Docto`, `Comanda`, `ValorUsd`, `ValorUsdReal` | Detalle de productos consumidos (`Pc = 'WEB_POS'`). |
| **Despacho / Impresión** | `PCocina` (1), `PBar` (2), `PParrilla` (3), `PReposteria` (4), `PFrio` (5) | `Indice`, `SubIndice`, `Nproducto`, `Cantidad`, `folio`, `menu`, `nota` | Colas de impresión consumidas por el sistema/impresoras del local. |

### Convenciones clave legacy
- **`Status`:** En `CtasMesas` y `Consumos`, `'0'` = activo/abierto y `'1'` = cerrado/anulado. En `ControlMesas`, `'1'` = mesa bloqueada (en uso en otro terminal/VB6).
- **`sw`:** `''`, `'0'` o `NULL` = registro válido; `'1'` = anulado.
- **`CtasMesas.Cuenta`:** `'1'` indica pre-cuenta impresa (en el plano de mesas tiene prioridad visual `impresa` sobre `ocupada`).
- **`CtasMesas.Cuentas` y `Consumos.Cuenta`:** Identifican el número de subcuenta (`'1'`, `'2'`, ...) dentro del mismo `Folio`.
- **`Consumos.Flag`:** `'0'`, `''` o `NULL` = pendiente en tablet (se puede editar nota o borrar); `'1'` = comandado/enviado a despacho (bloquea borrado y edición de nota).
- **`Indice` / `SubIndice`:** En productos simples y en el ítem padre de un menú, `Indice == SubIndice`. En las opciones hijas de un menú, `Indice` apunta al `SubIndice` del padre (`Indice != SubIndice`), `Valor = 0` y `Valorreal = 0` (el cobro reside solo en el padre).
- **`Menu`:** `'1'` identifica productos/líneas pertenecientes a un menú armable; `'0'` identifica productos simples.

### Restricción crítica de Login (Compatibilidad VB6)
La tabla `Usuarios` almacena las contraseñas en **texto plano** (`Usuarios.Password`) por requerimiento obligatorio de compatibilidad con el sistema principal de escritorio en Visual Basic 6. **No alterar ese esquema ni reemplazar el valor por hashes** sin planificar y ejecutar una migración coordinada del sistema VB6.

---

## 5. Reglas de Negocio Verificadas en el Código

### Sesión personalizada y permisos
- La autenticación no utiliza `django.contrib.auth.models.User`; guarda `usuario_activo` (`id`, `nombre`, `cargo`, `es_admin`, `es_supervisor`) y `nombre_local` en `request.session`, protegido por `@custom_login_required` (`MerquenPOS/decorators.py`).
- En `MerquenPOS/views.py`, `login_global_view` aplica rate limiting en caché de **5 intentos fallidos por 60 segundos** (clave `login_attempts:<ip>:<usuario_lower>`), ejecuta `request.session.cycle_key()` tras autenticar (mitiga session fixation) y `logout_global` ejecuta `request.session.flush()`.
- `obtener_garzon_usuario` obtiene `Usuarios.Garzon`; si está vacío y `Supervisor == 'S'`, asigna `'000'` (venta directa).
- **Diferenciación de permisos en anulaciones:**
  - `api_anular_mesa` invoca `anular_cuenta(folio, permitir_con_consumos=False)`: permite a cualquier garzón liberar una mesa fantasma vacía, pero rechaza con `403` si existen consumos.
  - `api_anular_ticket` evalúa `es_admin == 'S'` o `es_supervisor == 'S'` y pasa `permitir_con_consumos=es_autorizado` (devuelve `403` si un garzón sin privilegios intenta anular una cuenta con productos).

### Catálogo jerárquico y precios autoritativos
- El catálogo se filtra estrictamente por `Punto` a través de `GrupoPuntos`: `Familias` → `Grupos` (`Vigente = 'S'`) → `Productos` (`Baja <> 'S'`).
- La búsqueda rápida (`buscar_productos_por_nombre`) usa `LIKE %termino%` con `TOP 20` y `JOIN GrupoPuntos`.
- Los precios se resuelven con `ISNULL(t.Valor, p.Valor)` cruzando `Tarifas` por `(Punto, Clase, Grupo, Codigo)`.
- `agregar_producto_consumo` **ignora cualquier precio enviado desde el navegador**, consulta `obtener_precio_producto` en el servidor, exige cantidades `> 0` y agrupa automáticamente productos simples no comandados si coinciden en `Folio`, `Producto`, `Clase`, `Grupo`, `Cuenta`, `Nota` y `Valor`.

### Subcuentas, menús armables, tiempos parciales, notas y traspasos
- **Subcuentas:** `crear_cuenta_extra` clona una fila activa de `CtasMesas` para el mismo `Folio` asignando `ISNULL(MAX(CAST(Cuentas AS INT)), 0) + 1` y `Total = 0`.
- **Menús armables:** `obtener_opciones_menu` lee `Menus` (`Familia`, `Seccion`, `Codigo`) y agrupa las opciones en 6 categorías (`'0': Aperitivos`, `'1': Entradas`, `'2': Fondos`, `'3': Bebidas`, `'4': Postres`, `'5': Bajativos`).
- **Llenado parcial (marchas/tiempos):** `obtener_consumos_mesa` calcula `TotalCategorias` por producto menú; cuando las opciones hijas acumuladas son menores a `cantidad * TotalCategorias`, la interfaz muestra el botón `[+]` para añadir opciones faltantes a un menú padre ya existente mediante `agregar_opciones_a_menu_existente` (hereda `Mesa`, `mClase`, `mGrupo`, `mCodigo` e `Indice` del padre; en el frontend exige que el padre ya tenga `subindice` guardado/comandado).
- **Variedades y notas:** Las variedades de `Variedades` se guardan en `Consumos.Nota`. La edición de notas (`api_actualizar_nota`, convertida a mayúsculas en el cliente) y el borrado (`api_borrar_ticket`) operan únicamente sobre ítems con `Flag = '0'` (o vacío/NULL). En menús armables no se permite borrar opciones hijas individualmente desde la UI; se borra el menú completo.
- **Traspaso en bloque:** `mover_producto_cuenta` actualiza `Consumos.Cuenta = cuenta_destino` filtrando por `Folio` e `Indice` (sin restringir por cuenta de origen) y registros válidos (`sw` nulo/vacío/`'0'`), trasladando juntos al padre y a todos sus hijos.

### Envío de comandas y rescate de menú padre rezagado
- `comandar_ticket(folio)` procesa todos los registros con `Flag` `'0'` / `''` / `NULL`:
  1. Determina los destinos según `Productos.Despacho` y `Productos.Despacho2` mapeados a `1: PCocina`, `2: PBar`, `3: PParrilla`, `4: PReposteria`, `5: PFrio`.
  2. **Productos simples:** Se insertan en las tablas indicadas por `Despacho` y `Despacho2` con `menu = '0'`.
  3. **Menús armables:** Detecta si alguno de los hijos nuevos apunta a un padre que ya había sido comandado antes (`Flag = '1'`). De ser así, **rescata al padre rezagado** y antepone `(AGREGADO) ` a su nota en la tabla de despacho para alertar a cocina/bar. El padre se envía a **todas las tablas de destino de los hijos nuevos**, y cada hijo se envía a sus propios destinos con `menu = '1'`.
  4. Al finalizar `executemany`, actualiza `Flag = '1'` en los registros pendientes del `Folio`.

---

## 6. Estándares de Seguridad, Velocidad y UX para Tablets

### Seguridad
- **Control de acceso a nivel de recurso (anti-IDOR):** En endpoints AJAX que operan sobre `folio`, `punto` o `mesa`, validar que la cuenta exista y esté activa (`Status = '0'`), respetar permisos de garzón/supervisor y no confiar en identificadores enviados sin validación del servidor.
- **Validación de entradas y manejo de errores:** Validar JSON malformados, campos requeridos y rangos numéricos devolviendo `400` o `403` limpios. Nunca exponer trazas Python ni mensajes internos ODBC/SQL al cliente: registrar con `logger.exception(...)` y responder con mensaje genérico `500`.
- **Prevención XSS:** Evitar `innerHTML` con texto proveniente de la BD o del usuario. Preferir `textContent`, `createTextNode` o sanitización estricta (`escapeHtml`) tanto para contenido HTML como para atributos de evento.
- **Secretos seguros:** Mantener la validación `ImproperlyConfigured` cuando `DJANGO_DEBUG=False` y nunca introducir fallbacks inseguros para producción.

### Integridad y Concurrencia
- **Prevenir doble envío:** Deshabilitar botones críticos de la tablet (ej. *Confirmar*, *Confirmar Menú*, *Anular Mesa*, *Crear Cuenta*) mientras el `fetch` está en progreso y rehabilitarlos en `finally` solo si falla o continúa abierto el flujo.
- **Esperar confirmación del servidor:** En toda mutación AJAX crítica (agregar, mover, borrar, editar nota, comandar), esperar la respuesta HTTP `2xx` antes de asumir guardado exitoso, modificar definitivamente el estado local o redirigir (evitar llamadas *fire-and-forget*).
- **Concurrencia en despacho:** Proteger `comandar_ticket` frente a envíos simultáneos sobre el mismo `Folio` (evitando duplicados en `PCocina`/`PBar`/etc. si dos taps o dos tablets comandan al mismo tiempo).

### Velocidad
- Reutilizar conexiones ODBC persistentes mediante `CONN_MAX_AGE` (actualmente `60` s vía `DB_CONN_MAX_AGE`).
- Usar `@never_cache` en pantallas operativas (`seleccion_mesas_view`, `abrir_mesa_view`, `comanda_view`), y evaluar caché en memoria para catálogos/configuración de lectura muy frecuente cuando se optimice rendimiento.
- Evitar incorporar nuevas dependencias de internet o CDNs externos (las tablets en hoteles pueden operar en redes LAN aisladas o con salida limitada).
- Mantener los recursos en `static/` listos para ser servidos y cacheados directamente por IIS desde `staticfiles/`.

### UX Táctil (Tablets)
- Diseñar para uso rápido con dedos en movimiento: objetivos táctiles cómodos, alto contraste legible y `touch-action: manipulation` para eliminar retardos/zoom accidental por doble tap.
- Prohibido introducir nuevos `alert()` o `prompt()` nativos del navegador (y reemplazar progresivamente los existentes en `mesas.html` y `comanda.html`) usando modales táctiles de Bootstrap y notificaciones Toast.

---

## 7. Pruebas y Calidad de Código

- **Comando oficial:**
  ```bash
  python manage.py test
  ```
  (En el entorno virtual local Windows: `.\venv\Scripts\python.exe manage.py test` o `python manage.py test POS`.)
- **Cobertura actual en `POS/tests.py` (12 pruebas unitarias sobre `SimpleTestCase` y `unittest.mock`, sin depender de SQL Server real):**
  - `SecurityViewsTests` (5): bloqueo de login tras 5 intentos fallidos, `/admin/` retorna `404`, `api_anular_ticket` retorna `403` para usuarios sin privilegios y `200` para supervisores, `api_agregar_ticket` oculta detalles internos ODBC en `500`.
  - `SecurityServicesTests` (3): validación de rango de cubiertos (`1..999`), bloqueo en `anular_cuenta` con consumos sin autorización, y uso obligatorio del precio del servidor + rechazo de cantidades negativas en `agregar_producto_consumo`.
  - `TemplateContrastTests` (3): verificación de tokens CSS y estilos legibles en `login.html`, `mesas.html` y `comanda.html`.
  - `SettingsConfigurationTests` (1): `CONN_MAX_AGE=60`, `SECURE_CONTENT_TYPE_NOSNIFF`, `X_FRAME_OPTIONS='DENY'`, `CSRF_TRUSTED_ORIGINS` sin duplicados y logger `POS`.
- **Regla de validación:** Ejecutar `python manage.py test` antes de cerrar cualquier cambio y agregar/actualizar pruebas cuando se modifique lógica en `POS/services.py`, `POS/views.py` o `MerquenPOS/views.py`.
- **Estilo de código:** Escribir únicamente comentarios técnicos concisos (restricciones legacy, reglas de negocio no evidentes) y docstrings claros. Prohibido dejar comentarios conversacionales o código muerto comentado innecesario.
- **Documentación sincronizada:** Actualizar `requirements.txt` y `README.MD` siempre que cambien dependencias, variables de entorno o pasos de instalación/prueba.

---

## 8. Flujo de Trabajo en Git y GitHub (Desarrollador Único / Respaldo Seguro)

Este repositorio es operado por un solo desarrollador que utiliza GitHub (`origin`) como control de versiones, respaldo y punto seguro de reversión.

### Reglas de ramas y respaldo
1. **`main` siempre estable y respaldado:** Nunca trabajar ni hacer commits directos sobre `main`. Todo cambio fusionado a `main` debe quedar respaldado en GitHub (`git push origin main`).
2. **Una rama por cada cambio:** Antes de modificar cualquier archivo:
   ```bash
   git checkout main
   git pull origin main
   git checkout -b <tipo>/<tema>
   ```
   Prefijos permitidos: `feat/<tema>`, `fix/<tema>`, `refactor/<tema>`, `docs/<tema>` (y `chore/<tema>` para configuración menor).
3. **Commits atómicos en español (Conventional Commits):**
   Ejemplos:
   - `fix(comanda): evitar doble envio al confirmar`
   - `feat(mesas): reemplazar alertas nativas por notificaciones toast`
   - `docs(repo): crear AGENTS.md con contexto tecnico y flujo git`
4. **Validación obligatoria antes de fusionar:**
   - Ejecutar `python manage.py test` y confirmar que pase sin errores.
   - Revisar `git status` y `git diff` para asegurar que `.env`, credenciales o archivos temporales nunca entren al commit.

### Compuerta de aprobación del usuario (OBLIGATORIA)
El agente **NO** debe hacer `git merge` a `main` ni `git push` automáticamente. Al concluir el trabajo en la rama:
1. Hacer commit en la rama temporal y detenerse.
2. Mostrar un resumen claro de los cambios realizados y el resultado de `python manage.py test` para que el usuario pruebe en su entorno local.
3. **Solo tras confirmación explícita del usuario**, ejecutar:
   ```bash
   git checkout main
   git merge --no-ff <rama>
   git push origin main
   git branch -d <rama>
   ```
   El flag `--no-ff` preserva el bloque completo del cambio en el historial para poder revertirlo íntegramente si fuese necesario.

### Etiquetas de respaldo (Tags) antes de mejoras grandes
Antes de iniciar cambios estructurales o de seguridad importantes, crear un punto de retorno instantáneo en `main`:
```bash
git tag -a v1.0-estable -m "Respaldo previo a mejoras"
git push origin --tags
```

### Guía rápida de reversión
- **Descartar una rama con problemas (antes de fusionar):**
  ```bash
  git checkout main
  git branch -D <rama>
  ```
- **Revertir un merge ya subido a `main`:**
  ```bash
  git revert -m 1 <hash-merge>
  git push origin main
  ```

### Regla en servidores de producción (IIS)
En los servidores Windows de los clientes **solo se ejecuta `git pull origin main`**. Nunca editar código directamente ni hacer `git push` desde producción.

---

## 9. Checklist Rápido de Despliegue en Windows Server + IIS

Al actualizar una instalación de cliente (con entorno virtual `venv` activado y `.env` validado con `DJANGO_DEBUG=False` y `DJANGO_SECRET_KEY` única):

1. **Actualizar código desde la rama estable:**
   ```powershell
   git pull origin main
   ```
2. **Actualizar dependencias (solo si cambió `requirements.txt`):**
   ```powershell
   pip install -r requirements.txt
   ```
3. **Recolectar estáticos (solo si cambió `static/`):**
   ```powershell
   python manage.py collectstatic --noinput
   ```
   > **Importante:** Conservar siempre `staticfiles/web.config` (no usar `--clear` sin respaldarlo previamente) para que IIS continúe sirviendo archivos estáticos correctamente sin pasar por Python.
4. **Recargar la aplicación:** Reiniciar el sitio o reciclar el Application Pool en IIS (o ejecutar `iisreset` si aplica) tras cualquier cambio en archivos `.py` o `.env` para que `wfastcgi` tome la nueva versión.
5. **Verificación rápida en terreno:** Confirmar carga de login, inicio de sesión de un garzón y visualización del plano de mesas desde una tablet en la red local.
