(function () {
    'use strict';

    const ctx = window.MerquenPOS.comanda;
    const { config, state, modals, mostrarToast, parseJsonResponse } = ctx;

    // --- LÓGICA DE TICKET Y CUENTAS ---
    function dibujarTabsCuentas() {
        const contenedor = document.getElementById('tabs-cuentas');
        contenedor.replaceChildren();

        state.cuentasActivas.forEach(cta => {
            const isActive = (cta === state.cuentaVisible) ? 'btn-primary' : 'btn-outline-primary';
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = `btn ${isActive} fw-bold px-4 rounded-pill`;
            btn.textContent = `Cuenta ${cta}`;
            btn.addEventListener('click', () => cambiarCuentaVisible(cta));
            contenedor.appendChild(btn);
        });

        const btnAgregar = document.createElement('button');
        btnAgregar.type = 'button';
        btnAgregar.id = 'btn-crear-cuenta-extra';
        btnAgregar.className = 'btn btn-success fw-bold rounded-pill px-3';
        btnAgregar.title = 'Crear Cuenta Extra';
        btnAgregar.disabled = state.creandoCuenta;
        const iconPlus = document.createElement('i');
        iconPlus.className = 'fa-solid fa-plus';
        btnAgregar.appendChild(iconPlus);
        btnAgregar.addEventListener('click', () => crearCuentaExtra(btnAgregar));
        contenedor.appendChild(btnAgregar);
    }

    function cambiarCuentaVisible(numCuenta) {
        state.cuentaVisible = numCuenta;
        dibujarTabsCuentas();
        renderizarTicket();
    }

    function crearCuentaExtra(btnEl) {
        if (state.creandoCuenta) return;
        if (state.comanda.length === 0) {
            mostrarToast('Debe cargar al menos un producto en la cuenta actual antes de crear sub-cuentas.', 'warning');
            return;
        }
        state.creandoCuenta = true;
        if (btnEl) btnEl.disabled = true;

        fetch('/pos/api/ticket/cuenta_extra/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': config.csrftoken },
            body: JSON.stringify({ folio: config.folio })
        })
        .then(res => parseJsonResponse(res, true))
        .then(data => {
            const nuevaCuenta = String(data.nueva_cuenta);
            if (!state.cuentasActivas.includes(nuevaCuenta)) {
                state.cuentasActivas.push(nuevaCuenta);
            }
            cambiarCuentaVisible(nuevaCuenta);
        })
        .catch(err => {
            mostrarToast(err.message || 'No se pudo crear la sub-cuenta.');
        })
        .finally(() => {
            state.creandoCuenta = false;
            const btnActual = document.getElementById('btn-crear-cuenta-extra');
            if (btnActual) btnActual.disabled = false;
        });
    }

    function crearBotonAccion(btnClass, iconClass, title, onClick) {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = btnClass;
        btn.title = title;
        const icon = document.createElement('i');
        icon.className = iconClass;
        btn.appendChild(icon);
        btn.addEventListener('click', () => onClick(btn));
        return btn;
    }

    function renderizarTicket() {
        const tbody = document.getElementById('tbody-ticket');
        tbody.replaceChildren();
        let totalCuentaActiva = 0;

        state.comanda.forEach((item, index) => {
            if (item.cuenta !== state.cuentaVisible) return;

            totalCuentaActiva += (item.precio * item.cantidad);
            const subtotalLinea = item.precio * item.cantidad;

            const esPadreMenu = (item.menu === '1' && !item.es_hijo);
            let mostrarBotonMas = false;

            if (esPadreMenu && item.total_categorias > 0) {
                const opcionesRequeridas = item.cantidad * item.total_categorias;
                let opcionesActuales = 0;

                state.comanda.forEach(hijo => {
                    if (hijo.es_hijo) {
                        const esHijoDB = (item.subindice && hijo.indice === item.subindice);
                        const esHijoFront = (item.frontend_group_id && hijo.frontend_group_id === item.frontend_group_id);
                        if (esHijoDB || esHijoFront) {
                            opcionesActuales += hijo.cantidad;
                        }
                    }
                });

                if (opcionesActuales < opcionesRequeridas) {
                    mostrarBotonMas = true;
                }
            }

            const tr = document.createElement('tr');

            const tdCant = document.createElement('td');
            tdCant.className = 'text-center text-primary fs-5';
            tdCant.textContent = item.cantidad;

            const tdProd = document.createElement('td');
            tdProd.textContent = item.nombre;

            const tdPrecio = document.createElement('td');
            tdPrecio.className = 'text-end';
            tdPrecio.textContent = `$${subtotalLinea.toFixed(0)}`;

            if (item.nota) {
                const noteElement = document.createElement('small');
                noteElement.className = 'nota-ticket';
                const noteIcon = document.createElement('i');
                noteIcon.className = 'fa-solid fa-arrow-turn-up fa-rotate-90 me-1';
                noteElement.append(noteIcon, document.createTextNode(` ${item.nota}`));
                tdProd.appendChild(document.createElement('br'));
                tdProd.appendChild(noteElement);
            }

            const tdAcciones = document.createElement('td');
            tdAcciones.className = 'text-end text-nowrap';
            const accionesWrap = document.createElement('div');
            accionesWrap.className = 'acciones-linea';

            if (item.estado === 'guardado') {
                if (!item.es_hijo) {
                    const spanPrint = document.createElement('span');
                    spanPrint.className = 'text-success fs-5 align-middle me-1';
                    spanPrint.title = 'Comandado';
                    const iconPrint = document.createElement('i');
                    iconPrint.className = 'fa-solid fa-print';
                    spanPrint.appendChild(iconPrint);
                    accionesWrap.appendChild(spanPrint);

                    if (state.cuentasActivas.length > 1) {
                        accionesWrap.appendChild(
                            crearBotonAccion(
                                'btn btn-sm btn-info text-white btn-accion-linea',
                                'fa-solid fa-arrow-right-arrow-left',
                                'Mover a otra cuenta',
                                () => abrirModalMover(index)
                            )
                        );
                    }
                    if (mostrarBotonMas) {
                        accionesWrap.appendChild(
                            crearBotonAccion(
                                'btn btn-sm btn-success text-white btn-accion-linea',
                                'fa-solid fa-plus',
                                'Agregar opciones al menú',
                                () => ctx.completarMenuExistente(index)
                            )
                        );
                    }
                }
            } else {
                if (!item.es_hijo && mostrarBotonMas) {
                    accionesWrap.appendChild(
                        crearBotonAccion(
                            'btn btn-sm btn-success text-white btn-accion-linea',
                            'fa-solid fa-plus',
                            'Agregar opciones al menú',
                            () => ctx.completarMenuExistente(index)
                        )
                    );
                }
                accionesWrap.appendChild(
                    crearBotonAccion(
                        'btn btn-sm btn-warning btn-accion-linea',
                        'fa-solid fa-pencil',
                        'Agregar Nota',
                        () => abrirNota(index)
                    )
                );
                accionesWrap.appendChild(
                    crearBotonAccion(
                        'btn btn-sm btn-outline-danger btn-accion-linea btn-accion-borrar',
                        'fa-solid fa-trash-can',
                        'Eliminar',
                        (btn) => borrarDelTicket(index, btn)
                    )
                );
            }

            tdAcciones.appendChild(accionesWrap);

            tr.append(tdCant, tdProd, tdPrecio, tdAcciones);
            tbody.appendChild(tr);
        });

        document.getElementById('lbl-total').textContent = '$ ' + totalCuentaActiva.toFixed(0);
    }

    // --- TRASPASOS Y BORRADO ---
    function abrirModalMover(index) {
        const item = state.comanda[index];
        document.getElementById('mover-item-index').value = index;
        document.getElementById('lbl-producto-mover').textContent = item.nombre;

        const btnContainer = document.getElementById('btn-container-mover');
        btnContainer.replaceChildren();

        state.cuentasActivas.forEach(cta => {
            if (cta !== item.cuenta) {
                const btn = document.createElement('button');
                btn.type = 'button';
                btn.className = 'btn btn-outline-info fw-bold py-2';
                btn.textContent = `A Cuenta ${cta}`;
                btn.addEventListener('click', () => confirmarMover(cta));
                btnContainer.appendChild(btn);
            }
        });
        modals.mover.show();
    }

    function confirmarMover(cuentaDestino) {
        if (state.moviendoProducto) return;
        const index = document.getElementById('mover-item-index').value;
        const itemPadre = state.comanda[index];
        if (!itemPadre || !itemPadre.indice) {
            mostrarToast('No se encontró el identificador del producto para moverlo.');
            return;
        }
        const indiceGrupo = String(itemPadre.indice);
        const botones = document.querySelectorAll('#btn-container-mover button');

        state.moviendoProducto = true;
        botones.forEach(b => b.disabled = true);

        fetch('/pos/api/ticket/mover/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': config.csrftoken },
            body: JSON.stringify({
                folio: config.folio,
                indice: indiceGrupo,
                cuenta_destino: cuentaDestino
            })
        })
        .then(res => parseJsonResponse(res, true))
        .then(() => {
            state.comanda.forEach(item => {
                if (item.indice && String(item.indice) === indiceGrupo) {
                    item.cuenta = cuentaDestino;
                }
            });
            modals.mover.hide();
            renderizarTicket();
        })
        .catch(err => {
            mostrarToast(err.message || 'No se pudo mover el producto.');
        })
        .finally(() => {
            state.moviendoProducto = false;
            botones.forEach(b => b.disabled = false);
        });
    }

    function borrarDelTicket(index, btnEl) {
        const itemSeleccionado = state.comanda[index];
        if (!itemSeleccionado) return;
        if (itemSeleccionado.estado !== 'nuevo') {
            mostrarToast('No se pueden borrar productos que ya han sido comandados.', 'warning');
            return;
        }

        if (itemSeleccionado.es_hijo) {
            mostrarToast('Las opciones de un menú no se pueden borrar individualmente. Debe borrar el menú completo.', 'warning');
            return;
        }

        let itemsParaBorrar = [];
        let payload = null;
        const esMenuPadre = itemSeleccionado.menu === '1';

        if (esMenuPadre) {
            const idGrupo = itemSeleccionado.indice || itemSeleccionado.frontend_group_id;
            itemsParaBorrar = idGrupo
                ? state.comanda.filter(item =>
                    (itemSeleccionado.indice && item.indice && String(item.indice) === String(itemSeleccionado.indice)) ||
                    (itemSeleccionado.frontend_group_id && item.frontend_group_id === itemSeleccionado.frontend_group_id)
                )
                : [itemSeleccionado];

            payload = itemSeleccionado.indice
                ? { folio: config.folio, indice_menu: itemSeleccionado.indice }
                : {
                    folio: config.folio,
                    subindice: itemSeleccionado.subindice || null,
                    producto: itemSeleccionado.codigo,
                    clase: itemSeleccionado.clase,
                    grupo: itemSeleccionado.grupo,
                    cuenta: itemSeleccionado.cuenta,
                    nota: itemSeleccionado.nota
                };
        } else {
            itemsParaBorrar = [itemSeleccionado];
            payload = {
                folio: config.folio,
                subindice: itemSeleccionado.subindice || null,
                producto: itemSeleccionado.codigo,
                clase: itemSeleccionado.clase,
                grupo: itemSeleccionado.grupo,
                cuenta: itemSeleccionado.cuenta,
                nota: itemSeleccionado.nota
            };
        }

        if (btnEl) btnEl.disabled = true;

        fetch('/pos/api/ticket/borrar/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': config.csrftoken },
            body: JSON.stringify(payload)
        })
        .then(res => parseJsonResponse(res, true))
        .then(() => {
            const setParaBorrar = new Set(itemsParaBorrar);
            state.comanda = state.comanda.filter(item => !setParaBorrar.has(item));
            renderizarTicket();
        })
        .catch(err => {
            mostrarToast(err.message || 'No se pudo eliminar el producto.');
            if (btnEl) btnEl.disabled = false;
        });
    }

    // --- NOTAS Y CUBIERTOS ---
    function abrirNota(index) {
        document.getElementById('nota-item-index').value = index;
        document.getElementById('txt-nota').value = state.comanda[index].nota;
        modals.nota.show();
        setTimeout(() => document.getElementById('txt-nota').focus(), 500);
    }

    function guardarNota() {
        if (state.guardandoNota) return;
        const index = document.getElementById('nota-item-index').value;
        const item = state.comanda[index];
        if (!item) return;

        const notaAntigua = item.nota;
        const notaNueva = document.getElementById('txt-nota').value.toUpperCase();
        const btnGuardar = document.getElementById('btn-guardar-nota');

        state.guardandoNota = true;
        if (btnGuardar) btnGuardar.disabled = true;

        fetch('/pos/api/ticket/nota/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': config.csrftoken },
            body: JSON.stringify({
                folio: config.folio,
                subindice: item.subindice || null,
                producto: item.codigo,
                clase: item.clase,
                grupo: item.grupo,
                cuenta: item.cuenta,
                nota_antigua: notaAntigua,
                nota_nueva: notaNueva
            })
        })
        .then(res => parseJsonResponse(res, true))
        .then(() => {
            item.nota = notaNueva;
            modals.nota.hide();
            renderizarTicket();
        })
        .catch(err => {
            mostrarToast(err.message || 'No se pudo guardar la nota.');
        })
        .finally(() => {
            state.guardandoNota = false;
            if (btnGuardar) btnGuardar.disabled = false;
        });
    }

    function abrirModalCubiertos() {
        state.valorCubiertos = '';
        document.getElementById('displayCubiertos').textContent = '';
        modals.cubiertos.show();
    }

    function agregarNumeroCubierto(num) {
        if (state.valorCubiertos === '' && num === '0') return;
        if (state.valorCubiertos.length >= 3) return;
        state.valorCubiertos += num;
        document.getElementById('displayCubiertos').textContent = state.valorCubiertos;
    }

    function borrarNumeroCubierto() {
        state.valorCubiertos = state.valorCubiertos.slice(0, -1);
        document.getElementById('displayCubiertos').textContent = state.valorCubiertos;
    }

    function confirmarCubiertos() {
        if (state.actualizandoCubiertos) return;
        if (state.valorCubiertos === '' || parseInt(state.valorCubiertos, 10) === 0) {
            mostrarToast('Debe ingresar al menos 1 cubierto.', 'warning');
            return;
        }
        const nuevaCantidad = parseInt(state.valorCubiertos, 10);
        const btnAceptar = document.getElementById('btn-aceptar-cubiertos');

        state.actualizandoCubiertos = true;
        if (btnAceptar) btnAceptar.disabled = true;

        fetch('/pos/api/ticket/cubiertos/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': config.csrftoken },
            body: JSON.stringify({ folio: config.folio, cubiertos: nuevaCantidad })
        })
        .then(res => parseJsonResponse(res, true))
        .then(() => {
            document.getElementById('lbl-cubiertos').textContent = nuevaCantidad;
            modals.cubiertos.hide();
        })
        .catch(err => {
            mostrarToast(err.message || 'No se pudieron actualizar los cubiertos.');
        })
        .finally(() => {
            state.actualizandoCubiertos = false;
            if (btnAceptar) btnAceptar.disabled = false;
        });
    }

    // --- INACTIVIDAD (4:30 + 30 s) Y CIERRE ---
    const INACTIVITY_WARNING_MS = 270000;
    const INACTIVITY_LIMIT_MS = 300000;
    const HEARTBEAT_INTERVAL_MS = 60000;

    function detenerMonitorInactividad() {
        if (state.inactivityIntervalId) {
            clearInterval(state.inactivityIntervalId);
            state.inactivityIntervalId = null;
        }
    }

    function redirigirMesas(motivo) {
        detenerMonitorInactividad();
        if (!motivo) {
            window.location.href = config.urlSeleccionMesas;
            return;
        }
        const params = new URLSearchParams({ motivo: motivo });
        if (config.mesa) params.set('mesa', config.mesa);
        window.location.href = `${config.urlSeleccionMesas}?${params.toString()}`;
    }

    function notificarBloqueoPerdido(mensaje) {
        if (state.bloqueoPerdido) return;
        state.bloqueoPerdido = true;
        detenerMonitorInactividad();
        if (modals.inactividad && state.modalInactividadVisible) {
            modals.inactividad.hide();
            state.modalInactividadVisible = false;
        }
        mostrarToast(mensaje || 'Se perdió el bloqueo exclusivo de la mesa.', 'warning', 4500);
        setTimeout(() => redirigirMesas('bloqueo_perdido'), 900);
    }

    function registrarActividadUsuario() {
        if (state.modalInactividadVisible || state.cierreInactividadEnCurso || state.bloqueoPerdido) {
            return;
        }
        state.lastActivityAt = Date.now();
    }

    function enviarHeartbeat(forzar = false) {
        if (state.heartbeatEnCurso || state.bloqueoPerdido || state.cierreInactividadEnCurso) {
            return;
        }
        const ahora = Date.now();
        if (!forzar) {
            if (ahora - state.lastHeartbeatSentAt < HEARTBEAT_INTERVAL_MS) return;
            if (state.lastActivityAt <= state.lastActivitySyncedAt) return;
        }

        const marcaActividad = state.lastActivityAt;
        state.heartbeatEnCurso = true;
        state.lastHeartbeatSentAt = ahora;

        fetch(config.urlHeartbeat, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': config.csrftoken },
            body: JSON.stringify({ punto: config.punto, mesa: config.mesa })
        })
        .then(async res => {
            if (res.status === 409) {
                const data = await res.json().catch(() => ({}));
                notificarBloqueoPerdido(data.message || data.error || 'Se perdió el bloqueo exclusivo de la mesa.');
                return;
            }
            if (res.ok) {
                state.lastActivitySyncedAt = Math.max(state.lastActivitySyncedAt, marcaActividad);
            }
        })
        .catch(() => {
            // Reintentará en el siguiente ciclo mientras exista conexión.
        })
        .finally(() => {
            state.heartbeatEnCurso = false;
        });
    }

    function actualizarContadorInactividad(segundos) {
        const contadorEl = document.getElementById('cuenta-regresiva-inactividad');
        if (contadorEl) {
            contadorEl.textContent = `${segundos} s`;
        }
    }

    function evaluarInactividad() {
        if (state.bloqueoPerdido || state.cierreInactividadEnCurso || state.comandandoEnCurso) {
            return;
        }
        const elapsedMs = Date.now() - state.lastActivityAt;

        if (elapsedMs < INACTIVITY_WARNING_MS) {
            if (state.modalInactividadVisible && modals.inactividad) {
                state.modalInactividadVisible = false;
                modals.inactividad.hide();
            }
            enviarHeartbeat(false);
            return;
        }

        if (elapsedMs < INACTIVITY_LIMIT_MS) {
            const restantes = Math.max(1, Math.ceil((INACTIVITY_LIMIT_MS - elapsedMs) / 1000));
            actualizarContadorInactividad(restantes);
            if (!state.modalInactividadVisible && modals.inactividad) {
                state.modalInactividadVisible = true;
                modals.inactividad.show();
            }
            return;
        }

        actualizarContadorInactividad(0);
        cerrarMesaYSalir({ porInactividad: true });
    }

    function renovarPorModalInactividad() {
        if (state.cierreInactividadEnCurso || state.bloqueoPerdido) return;
        state.lastActivityAt = Date.now();
        state.modalInactividadVisible = false;
        if (modals.inactividad) {
            modals.inactividad.hide();
        }
        enviarHeartbeat(true);
    }

    function cerrarMesaYSalir(opciones = {}) {
        const porInactividad = Boolean(opciones.porInactividad);
        if (state.comandandoEnCurso || state.cierreInactividadEnCurso) return;

        const itemsNuevos = state.comanda.filter(i => i.estado === 'nuevo');
        const btnConfirmar = document.getElementById('btn-confirmar-comanda');
        const btnRegresar = document.getElementById('btn-regresar-comanda');
        const btnSeguirInact = document.getElementById('btn-seguir-atendiendo-inactividad');
        const btnSalirInact = document.getElementById('btn-salir-inactividad');
        const contenidoOriginal = btnConfirmar
            ? Array.from(btnConfirmar.childNodes).map(n => n.cloneNode(true))
            : [];

        state.comandandoEnCurso = true;
        if (porInactividad) state.cierreInactividadEnCurso = true;
        if (btnConfirmar) btnConfirmar.disabled = true;
        if (btnRegresar) btnRegresar.disabled = true;
        if (btnSeguirInact) btnSeguirInact.disabled = true;
        if (btnSalirInact) btnSalirInact.disabled = true;

        if (btnConfirmar) {
            const spinner = document.createElement('span');
            spinner.className = 'spinner-border spinner-border-sm me-2';
            spinner.setAttribute('role', 'status');
            spinner.setAttribute('aria-hidden', 'true');
            const texto = itemsNuevos.length > 0 ? 'Enviando...' : 'Saliendo...';
            btnConfirmar.replaceChildren(spinner, document.createTextNode(texto));
        }

        fetch(config.urlCerrarMesa, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': config.csrftoken },
            body: JSON.stringify({
                folio: config.folio,
                punto: config.punto,
                mesa: config.mesa,
                comandar: true
            })
        })
        .then(async res => {
            const data = await res.json().catch(() => ({}));
            if (res.status === 409) {
                if (porInactividad) {
                    redirigirMesas('inactividad');
                    return;
                }
                notificarBloqueoPerdido(data.message || data.error || 'Se perdió el bloqueo exclusivo de la mesa.');
                return;
            }
            if (!res.ok || data.status !== 'ok') {
                throw new Error(data.message || data.error || 'No se pudo cerrar la mesa.');
            }
            redirigirMesas(porInactividad ? 'inactividad' : null);
        })
        .catch(err => {
            state.comandandoEnCurso = false;
            state.cierreInactividadEnCurso = false;
            if (btnConfirmar) {
                btnConfirmar.disabled = false;
                btnConfirmar.replaceChildren(...contenidoOriginal);
            }
            if (btnRegresar) btnRegresar.disabled = false;
            if (btnSeguirInact) btnSeguirInact.disabled = false;
            if (btnSalirInact) btnSalirInact.disabled = false;
            mostrarToast(err.message || 'No se pudo enviar la comanda. Intente nuevamente.');
        });
    }

    function accionarCierre() {
        cerrarMesaYSalir({ porInactividad: false });
    }

    ctx.renderizarTicket = renderizarTicket;
    ctx.dibujarTabsCuentas = dibujarTabsCuentas;
    ctx.notificarBloqueoPerdido = notificarBloqueoPerdido;

    // Exponer acciones de botones estáticos del HTML
    window.abrirModalCubiertos = abrirModalCubiertos;
    window.accionarCierre = accionarCierre;
    window.guardarNota = guardarNota;
    window.agregarNumeroCubierto = agregarNumeroCubierto;
    window.borrarNumeroCubierto = borrarNumeroCubierto;
    window.confirmarCubiertos = confirmarCubiertos;

    document.addEventListener('DOMContentLoaded', function () {
        modals.nota = new bootstrap.Modal(document.getElementById('modalNota'));
        modals.cubiertos = new bootstrap.Modal(document.getElementById('modalCubiertos'));
        modals.mover = new bootstrap.Modal(document.getElementById('modalMover'));
        modals.variedades = new bootstrap.Modal(document.getElementById('modalVariedades'));
        modals.armarMenu = new bootstrap.Modal(document.getElementById('modalArmarMenu'));
        const modalMultEl = document.getElementById('modalMultiplicador');
        if (modalMultEl) {
            modals.multiplicador = new bootstrap.Modal(modalMultEl);
        }
        const modalInactEl = document.getElementById('modalInactividad');
        if (modalInactEl) {
            modals.inactividad = new bootstrap.Modal(modalInactEl, { backdrop: 'static', keyboard: false });
        }

        const btnSeguirInact = document.getElementById('btn-seguir-atendiendo-inactividad');
        if (btnSeguirInact) {
            btnSeguirInact.addEventListener('click', renovarPorModalInactividad);
        }
        const btnSalirInact = document.getElementById('btn-salir-inactividad');
        if (btnSalirInact) {
            btnSalirInact.addEventListener('click', () => cerrarMesaYSalir({ porInactividad: false }));
        }

        ['pointerdown', 'keydown', 'input', 'click'].forEach(evtName => {
            document.addEventListener(evtName, registrarActividadUsuario, { passive: true, capture: true });
        });
        document.addEventListener('visibilitychange', () => {
            if (!document.hidden) {
                evaluarInactividad();
            }
        });
        state.inactivityIntervalId = setInterval(evaluarInactividad, 1000);

        document.getElementById('btn-confirmar-menu-armable').addEventListener('click', ctx.confirmarMenuArmable);

        document.getElementById('modalArmarMenu').addEventListener('hidden.bs.modal', function () {
            state.menuArmablePendiente = null;
            state.menuPadreEditando = null;
        });

        const gridFamilias = document.getElementById('grid-familias');
        gridFamilias.addEventListener('click', function (event) {
            const btn = event.target.closest('.btn-familia');
            if (!btn || !gridFamilias.contains(btn)) return;
            ctx.cargarGrupos(btn.dataset.punto || config.punto, btn.dataset.clase || '', btn.dataset.nombre || '');
        });

        const searchInput = document.getElementById('input-buscar-producto');
        const clearSearchBtn = document.getElementById('btn-limpiar-busqueda');
        searchInput.addEventListener('input', ctx.handleSearchInput);
        clearSearchBtn.addEventListener('click', ctx.resetSearchView);

        dibujarTabsCuentas();
        renderizarTicket();
    });
})();
