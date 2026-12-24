# Arquitectura y Reglas de Negocio de MerquenPOS

> Documentación de consulta bajo demanda. Las reglas duras y el flujo Git viven en [`AGENTS.md`](../AGENTS.md).

## 1. Estructura del Repositorio y Regla de Ediciones Quirúrgicas

```text
MerquenPOS/
├── manage.py                     # Utilidad administrativa de Django
├── requirements.txt              # Dependencias fijadas de Python
├── .env.example                  # Plantilla de variables de entorno multi-hotel
├── .gitignore                    # Excluye venv/, .env, logs/, web.config reales, staticfiles/
├── .editorconfig / .gitattributes # Estilo de editor y normalización de saltos de línea
├── README.md                     # Documentación general, instalación y despliegue
├── AGENTS.md                     # Reglas duras y flujo Git (conciso)
├── docs/                         # arquitectura.md (este archivo) y despliegue_iis.md
├── deploy/                       # web.config.example y staticfiles_web.config.example (IIS)
├── MerquenPOS/                   # Configuración global del proyecto Django
│   ├── settings.py               # .env, BD mssql, sesiones (4h), cabeceras LAN, logging rotativo
│   ├── urls.py                   # Rutas raíz: login, logout y /pos/ (/admin/ deshabilitado)
│   ├── views.py                  # login_global_view (rate limit), logout_global y health_view (/health/)
│   ├── decorators.py             # @custom_login_required (valida 'usuario_activo' en sesión)
│   ├── wsgi.py                   # Punto de entrada WSGI para IIS / wfastcgi
│   └── asgi.py                   # Punto de entrada ASGI generado por Django
├── POS/                          # Aplicación principal del Punto de Venta
│   ├── services/                 # Única capa de SQL Server, dividida por dominio
│   │   ├── __init__.py           # Re-exporta las 44 funciones públicas (__all__)
│   │   ├── auth.py               # Login, usuarios, turno activo, garzón, healthcheck
│   │   ├── mesas.py              # Puntos de venta, plano de mesas, cuentas y bloqueo ControlMesas
│   │   ├── catalogo.py           # Familias, grupos, productos, tarifas, variedades, menús y caché
│   │   ├── comandas.py           # Consumos, menús armables, notas, subcuentas y traspasos
│   │   └── impresion.py          # comandar_ticket y despacho a áreas de preparación
│   ├── views.py                  # 3 vistas HTML y 20 endpoints AJAX JSON
│   ├── urls.py                   # Definición de rutas bajo /pos/
│   ├── tests/                    # Suite unitaria modular (SimpleTestCase + mocks)
│   │   ├── __init__.py
│   │   ├── test_security.py      # Vistas seguras, anti-IDOR, rate limiting, payloads
│   │   ├── test_services.py      # Reglas de negocio, concurrencia, re-exportaciones
│   │   ├── test_perf.py          # Caché de catálogo y activos vendor offline sin CDNs
│   │   ├── test_ui.py            # Contrastes, base.html, PWA, JS sin diálogos nativos
│   │   └── test_health_settings.py # /health/, settings y estructura deploy/ + docs/
│   ├── models.py                 # Vacío (NO usar modelos administrados del ORM)
│   ├── apps.py                   # Configuración de la app POS
│   └── migrations/               # Sin migraciones propias (solo __init__.py)
├── templates/
│   ├── base.html                 # Plantilla base (head PWA, Bootstrap local, bloques extensibles)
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
    │   └── js/                   # common.js, mesas.js, comanda_state.js, comanda_catalogo.js, comanda_menu.js, comanda_ticket.js
    └── vendor/                   # Dependencias locales offline (sin CDN externo)
        ├── bootstrap/            # Bootstrap 5.3.3 (CSS y JS bundle)
        └── fontawesome/          # Font Awesome 6.4.0 (CSS y webfonts/)
```

### Notas estructurales verificadas
- `POS/services/` está organizado en 5 módulos de dominio: `auth.py` (configuración global, login, turno y healthcheck), `mesas.py` (plano de mesas, cuentas, validación de folios y concurrencia `ControlMesas`), `catalogo.py` (catálogo dinámico, tarifas, variedades, menús y caché), `comandas.py` (consumos, notas, subcuentas y traspasos) e `impresion.py` (despacho a cocina/bar/etc.). `POS/services/__init__.py` re-exporta explícitamente las 44 funciones públicas en `__all__`.
- En el frontend, `static/POS/js/common.js` centraliza `getCookie`, `mostrarToast` y `parseJsonResponse` bajo `window.MerquenPOS`. La pantalla de comanda carga en orden determinista `common.js`, `comanda_state.js`, `comanda_catalogo.js`, `comanda_menu.js` y `comanda_ticket.js` compartiendo estado bajo `window.MerquenPOS.comanda` (sin bundlers ni ES Modules).
- `POS/views.py` mantiene en `abrir_mesa_view` referencias GET a `POS/confirmar_anulacion.html` y `POS/cubiertos.html`, plantillas que no existen en `templates/POS/` porque la operación actual desde `templates/POS/mesas.html` resuelve apertura de cubiertos y anulación de mesas vacías mediante modales Bootstrap y endpoints AJAX.
- `STATIC_ROOT` apunta a `BASE_DIR / 'staticfiles'` (generado en servidor mediante `collectstatic`).
- Las plantillas `login.html`, `POS/mesas.html` y `POS/comanda.html` heredan de `templates/base.html` (bloques `title`, `viewport`, `extra_css`, `extra_head`, `body_attrs`, `content`, `extra_js`). Bootstrap JS bundle se carga en la base antes de `extra_js`.
- `POS.services.verificar_conexion_db` ejecuta `SELECT 1` para `/health/`.

### Regla estricta para archivos grandes (Ediciones Quirúrgicas)
Los siguientes archivos y paquetes concentran la mayor parte de la lógica y la interfaz:
- `POS/services/`
- `POS/views.py`
- `static/POS/js/`
- `templates/POS/comanda.html`
- `templates/POS/mesas.html`

**Norma obligatoria:** Realizar siempre cambios acotados y quirúrgicos únicamente sobre las funciones, endpoints o bloques HTML/JS/CSS directamente relacionados con la tarea actual. **Nunca** reescribir estos archivos completos innecesariamente, no reformatear líneas ajenas y no alterar lógica funcional no solicitada.

---

---

## 2. Arquitectura Backend y Base de Datos Legacy (CRÍTICO)

### Reglas inviolables de persistencia
1. **Sin ORM para tablas legacy:** `POS/models.py` está vacío intencionalmente. **Prohibido** crear modelos administrados, ejecutar `makemigrations` o aplicar `migrate` que alteren o creen restricciones sobre tablas legacy compartidas con VB6. El panel `/admin/` permanece deshabilitado en `MerquenPOS/urls.py`.
2. **SQL crudo centralizado en `POS/services/`:** Prohibido escribir consultas SQL en `views.py` o en cualquier otro módulo. Todo acceso a datos se ejecuta con `connection.cursor()` dentro de `POS/services/`.
3. **Consultas 100% parametrizadas:** Utilizar siempre placeholders `%s` (`cursor.execute(sql, params)` / `cursor.executemany`). **Prohibido** concatenar o interpolar entradas de usuario dentro de cadenas SQL. (La única interpolación controlada permitida es el nombre de tabla desde la whitelist interna `destinos_impresion` y placeholders `%s` dinámicos para listas `IN`.)
4. **Limpieza de campos `CHAR` legacy:** VB6 suele dejar espacios a la derecha en columnas `CHAR`; limpiar siempre cadenas con `.strip()` en Python o `LTRIM(RTRIM(...))` en SQL.
5. **Transacciones atómicas (`@transaction.atomic`):** Toda operación crítica de escritura múltiple o reserva de correlativos debe ejecutarse bajo `@transaction.atomic`. Actualmente lo aplican: `generar_nuevo_folio`, `crear_nueva_cuenta`, `crear_cuenta_extra`, `agregar_producto_consumo`, `agregar_opciones_a_menu_existente` y `comandar_ticket`.

### Tablas legacy reales verificadas en `POS/services/`

| Categoría | Tabla | Columnas relevantes usadas en código | Propósito |
| :--- | :--- | :--- | :--- |
| **Configuración** | `ValoresPOS` | `NCliente` | Nombre del local/restaurante mostrado en login y cabecera. |
| **Acceso y personal** | `Usuarios` | `Id`, `Nombre`, `Password`, `Cargo`, `Admin`, `Supervisor`, `Garzon`, `Vigente` | Usuarios vigentes (`Vigente = 'S'`), roles y vínculo a garzón. |
| **Acceso y personal** | `Garzones` | `Codigo`, `Nombre` | Maestro de garzones para mostrar responsable de mesa. |
| **Control operativo** | `Turno` | `FechaProceso`, `Turno` (`'1'`, `'2'`, `'3'`) | Fecha contable y turno activo (`1: Desayuno`, `2: Almuerzo`, `3: Cena`). **Usar siempre `FechaProceso`, nunca la fecha del SO.** |
| **Control operativo** | `Puntos` | `Codigo`, `Nombre` | Puntos de venta / sectores (Salón, Terraza, Bar, etc.). |
| **Control operativo** | `Mesas` | `Punto`, `Mesa` | Catálogo de mesas por punto de venta (ordenadas por `LEN(Mesa), Mesa`). |
| **Control operativo** | `ControlMesas` | `PVenta` (`char(5)`), `NumMesa` (`char(4)`), `Pc` (`char(20)`), `Usuario` (`char(5)`), `Status` (`int`: `0` libre, `1` en uso) | Bloqueo exclusivo de concurrencia Web ↔ Web y Web ↔ VB6. **Nunca ejecutar `DELETE`:** solo `UPDATE Status = 0/1` e `INSERT` si no existe la fila. |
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
- **`Status`:** En `CtasMesas` y `Consumos`, `'0'` = activo/abierto y `'1'` = cerrado/anulado. En `ControlMesas`, `0` = libre y `1` = en uso (entero).
- **`sw`:** `''`, `'0'` o `NULL` = registro válido; `'1'` = anulado.
- **`CtasMesas.Cuenta`:** `'1'` indica pre-cuenta impresa (en el plano de mesas tiene prioridad visual `impresa` sobre `ocupada`).
- **`CtasMesas.Cuentas` y `Consumos.Cuenta`:** Identifican el número de subcuenta (`'1'`, `'2'`, ...) dentro del mismo `Folio`.
- **`Consumos.Flag`:** `'0'`, `''` o `NULL` = pendiente en tablet (se puede editar nota o borrar); `'1'` = comandado/enviado a despacho (bloquea borrado y edición de nota).
- **`Indice` / `SubIndice`:** En productos simples y en el ítem padre de un menú, `Indice == SubIndice`. En las opciones hijas de un menú, `Indice` apunta al `SubIndice` del padre (`Indice != SubIndice`), `Valor = 0` y `Valorreal = 0` (el cobro reside solo en el padre).
- **`Menu`:** `'1'` identifica productos/líneas pertenecientes a un menú armable; `'0'` identifica productos simples.

### Restricción crítica de Login (Compatibilidad VB6)
La tabla `Usuarios` almacena las contraseñas en **texto plano** (`Usuarios.Password`) por requerimiento obligatorio de compatibilidad con el sistema principal de escritorio en Visual Basic 6. **No alterar ese esquema ni reemplazar el valor por hashes** sin planificar y ejecutar una migración coordinada del sistema VB6.

---

---

## 3. Reglas de Negocio Verificadas en el Código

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

### Concurrencia sobre `ControlMesas` e inactividad de 5 minutos
- **Identificador por sesión (`web_pc_id`):** Al iniciar sesión (y de forma perezosa en `@custom_login_required`), se guarda `request.session['web_pc_id']` con formato `WEB_<SO>_<IP>_<HEX4>` (ej. `WEB_AND_45_A3F1`, ≤ 20 caracteres de `ControlMesas.Pc`, solo `[A-Z0-9_]`), combinando sistema operativo, último octeto IPv4 (`V6`/`0` si no aplica) y sufijo aleatorio de 4 hexadecimales. Esto facilita identificar el dispositivo en SQL Server e impide que otro dispositivo o navegador entre a la misma mesa incluso usando el mismo usuario, mientras permite recargar (`F5`) desde la misma sesión.
- **Respeto estricto a VB6:** Solo las filas con `Pc LIKE 'WEB_%'` pertenecen a MerquenPOS y pueden expirar o liberarse desde web. Si `Pc` no inicia con `WEB_`, jamás se sobreescribe, expira ni libera.
- **Prohibido `DELETE`:** `ControlMesas` solo alterna `Status` entre `0` y `1` (con `INSERT` únicamente cuando la fila `(PVenta, NumMesa)` aún no existe).
- **Inactividad en tablet (4:30 + 30 s = 5:00 min):** `comanda_ticket.js` evalúa el tiempo real (`Date.now()`) desde la última interacción (`pointerdown`, `keydown`, `input`, `click`). Mientras haya actividad reciente, envía `POST /pos/api/mesa/heartbeat/` como máximo cada 60 s. A los 4 min 30 s (`270 s`) abre `#modalInactividad` con cuenta regresiva en vivo de `30 s` → `0 s` (**Seguir atendiendo** / **Salir y liberar mesa**). Al llegar a `0 s` llama a `POST /pos/api/mesa/cerrar/` (comanda pendientes y libera `ControlMesas`) y redirige a `/pos/mesas/?motivo=inactividad&mesa=<numero>`.
- **Red de seguridad en servidor (`MESA_LOCK_TTL`):** Cada bloqueo `WEB_` registra un heartbeat en `django.core.cache` (default `330 s`). Al consultar `getEstadoMesas`, `verificar_estado_ocupacion`, `adquirir_bloqueo_mesa` o `verificar_bloqueo_activo_mesa`, `liberar_bloqueos_web_expirados()` detecta cualquier fila `WEB_*` sin heartbeat vigente, comanda automáticamente los consumos pendientes (`Flag = '0'`) del folio activo mediante `comandar_ticket()` y actualiza `ControlMesas.Status = 0`.
- **Liberación explícita, re-login y pérdidas de bloqueo (`409`):** `seleccion_mesas_view`, `logout_global` y `login_global_view` (cuando ya existía un `web_pc_id` previo en sesión, antes de `cycle_key()`) ejecutan `liberar_bloqueos_sesion(web_pc_id)` para evitar bloqueos huérfanos. Si otra estación tomó la mesa, las escrituras AJAX y el heartbeat responden HTTP `409` (`status: 'lock_lost'`) y la UI redirige al plano de mesas con aviso Toast.
- **Retomar bloqueo propio `WEB_*`:** Desde el plano de mesas, solo cuando `ControlMesas.Status = 1`, `Pc` comienza con `WEB_` y `Usuario` coincide con el `Id` del usuario autenticado (`puedeRetomar` / `puede_retomar`), la UI abre `#modalRetomarMesa` y llama a `POST /pos/api/mesa/retomar/` (`retomar_bloqueo_mesa`), que reasigna `ControlMesas.Pc` y el heartbeat al nuevo `web_pc_id` (invalidando automáticamente la sesión anterior con HTTP `409`). Los bloqueos de otros usuarios o de VB6 (`Pc` sin `WEB_`) nunca pueden retomarse.

---

---

## 4. Mapa de endpoints (rutas bajo `/pos/` salvo indicación)

**Pantallas HTML (3):** `mesas/` (`seleccion_mesas`), `mesa/<punto>/<numero>/` (`abrir_mesa`, redirige), `comanda/<punto>/<numero>/<folio>/` (`comanda`).

**Endpoints AJAX JSON (20):**

| Ruta | Vista | Método | Función |
| :--- | :--- | :--- | :--- |
| `api/grupos/<punto>/<clase>/` | `api_get_grupos` | GET | Grupos de una familia por punto |
| `api/productos/<punto>/<clase>/<grupo>/` | `api_get_productos` | GET | Productos de un grupo con precio por punto |
| `api/productos/buscar/` | `api_buscar_productos` | GET | Búsqueda predictiva por nombre |
| `api/variedades/<clase>/<grupo>/<producto>/` | `api_get_variedades` | GET | Variedades predefinidas |
| `api/menu/opciones/<clase>/<grupo>/<producto>/` | `api_opciones_menu` | GET | Opciones de menú armable por categoría |
| `api/ticket/agregar/` | `api_agregar_ticket` | POST | Agregar producto/menú a la comanda |
| `api/ticket/agregar_opciones_menu/` | `api_agregar_opciones_menu` | POST | Completar menú parcial |
| `api/ticket/borrar/` | `api_borrar_ticket` | POST | Borrar ítem pendiente (`Flag = '0'`) |
| `api/ticket/nota/` | `api_actualizar_nota` | POST | Editar nota de ítem pendiente |
| `api/ticket/mover/` | `api_mover_producto` | POST | Traspaso entre subcuentas |
| `api/ticket/cuenta_extra/` | `api_crear_cuenta` | POST | Crear subcuenta |
| `api/ticket/cubiertos/` | `api_actualizar_cubiertos` | POST | Modificar cubiertos |
| `api/ticket/comandar/` | `api_comandar_ticket` | POST | Enviar pendientes a despacho |
| `api/ticket/anular/` | `api_anular_ticket` | POST | Anular cuenta (con consumos solo admin/supervisor) |
| `api/mesa/verificar/<punto>/<numero>/` | `api_verificar_mesa_vacia` | GET | Detectar mesa fantasma y bloqueo `ControlMesas` |
| `api/mesa/retomar/` | `api_retomar_mesa` | POST | Retomar bloqueo propio `WEB_*` (`409` si ajeno o VB6) |
| `api/mesa/heartbeat/` | `api_heartbeat_mesa` | POST | Renovar heartbeat de bloqueo `WEB_*` (`409` si se perdió) |
| `api/mesa/cerrar/` | `api_cerrar_mesa` | POST | Comandar pendientes (si existen) y liberar `ControlMesas` |
| `api/mesa/anular/` | `api_anular_mesa` | POST | Liberar mesa vacía |
| `api/mesas/<punto>/` | `api_get_mesas_punto` | GET | Estado del plano (auto-refresco 30 s) |

**Rutas globales:** `/` (login), `/logout/`, `/health/` (diagnóstico sin login, solo `GET`/`HEAD`; `200` ok, `503` si SQL Server no responde). `/admin/` está deshabilitado.

