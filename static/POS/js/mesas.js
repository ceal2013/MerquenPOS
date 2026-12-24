(function () {
    'use strict';

    const REFRESH_INTERVAL_MS = 30000;

    let modalCubiertosObj = null;
    let modalAnularObj = null;
    let modalRetomarObj = null;
    let refreshIntervalId = null;
    let refrescoEnCurso = false;
    let valorActual = '';
    let enviandoCubiertos = false;
    let anulandoMesa = false;
    let retomandoMesa = false;
    let mesaRetomarPendiente = null;

    const bodyData = document.body ? document.body.dataset : {};
    const API_MESAS_BASE = bodyData.apiMesasBase || '/pos/api/mesas/';
    const API_VERIFICAR_BASE = bodyData.apiVerificarBase || '/pos/api/mesa/verificar/';
    const API_ANULAR_MESA = bodyData.apiAnularMesa || '/pos/api/mesa/anular/';
    const API_RETOMAR_MESA = bodyData.apiRetomarMesa || '/pos/api/mesa/retomar/';
    const MESA_ABRIR_BASE = bodyData.mesaAbrirBase || '/pos/mesa/';

    function getDisplayEl() {
        return document.getElementById('displayCubiertos');
    }

    function mostrarToast(mensaje, tipo = 'danger', delay = 3500) {
        return window.MerquenPOS.mostrarToast(mensaje, tipo, 'toast-container-mesas', delay);
    }

    function hayModalAbierto() {
        return Boolean(document.querySelector('.modal.show')) || document.body.classList.contains('modal-open');
    }

    function debeRefrescar() {
        return !document.hidden && !hayModalAbierto();
    }

    function stopAutoRefresh() {
        if (refreshIntervalId) {
            clearInterval(refreshIntervalId);
            refreshIntervalId = null;
        }
    }

    function refrescarPestanaActivaSiCorresponde() {
        if (!debeRefrescar() || refrescoEnCurso) {
            return;
        }
        const activeTab = document.querySelector('#puntosVentaTab .nav-link.active');
        if (activeTab && activeTab.dataset.loaded === 'true') {
            refreshActiveTabData(activeTab.dataset.puntoCodigo);
        }
    }

    function startAutoRefresh() {
        stopAutoRefresh();
        if (document.hidden) {
            return;
        }
        refreshIntervalId = setInterval(refrescarPestanaActivaSiCorresponde, REFRESH_INTERVAL_MS);
    }

    function refreshActiveTabData(puntoCodigo) {
        if (!puntoCodigo || refrescoEnCurso) return;
        refrescoEnCurso = true;

        fetch(`${API_MESAS_BASE}${encodeURIComponent(puntoCodigo)}/`)
            .then(response => {
                if (!response.ok) throw new Error('Error de red al refrescar mesas.');
                return response.json();
            })
            .then(data => {
                if (hayModalAbierto()) return;
                const panel = document.getElementById(`panel-${puntoCodigo}`);
                if (!panel) return;
                const mesasContainer = panel.querySelector('.mesas-container');
                if (!mesasContainer) return;
                updateMesasInDOM(mesasContainer, data.mesas || [], puntoCodigo);
            })
            .catch(error => {
                console.error(`Error durante auto-refresco para punto ${puntoCodigo}:`, error);
            })
            .finally(() => {
                refrescoEnCurso = false;
            });
    }

    function updateMesasInDOM(container, nuevasMesas, puntoCodigo) {
        const mesasActuales = new Map();
        container.querySelectorAll('.col').forEach(col => {
            const card = col.querySelector('.mesa-card');
            if (card && card.dataset.numero) {
                mesasActuales.set(card.dataset.numero, col);
            }
        });

        nuevasMesas.forEach(mesa => {
            const colExistente = mesasActuales.get(mesa.numero);
            const nuevaCol = createMesaCardElement(mesa, puntoCodigo);

            if (colExistente) {
                if (colExistente.outerHTML !== nuevaCol.outerHTML) {
                    colExistente.replaceWith(nuevaCol);
                }
                mesasActuales.delete(mesa.numero);
            } else {
                container.appendChild(nuevaCol);
            }
        });

        mesasActuales.forEach(col => col.remove());
    }

    function createMesaCardElement(mesa, puntoCodigo) {
        const col = document.createElement('div');
        col.className = 'col';

        const numeroTexto = mesa.numero == null ? '' : String(mesa.numero);
        const estadoTexto = mesa.estado == null ? 'libre' : String(mesa.estado);
        const estaBloqueada = Boolean(mesa.bloqueada);
        const puedeRetomar = Boolean(mesa.puedeRetomar);
        const usuarioBloqueo = mesa.usuarioBloqueo == null ? '' : String(mesa.usuarioBloqueo);

        const card = document.createElement('div');
        card.className = `mesa-card estado-${estadoTexto}`;
        card.dataset.punto = String(puntoCodigo);
        card.dataset.numero = numeroTexto;
        card.dataset.bloqueada = estaBloqueada ? 'true' : 'false';
        card.dataset.puedeRetomar = puedeRetomar ? 'true' : 'false';
        card.dataset.usuarioBloqueo = usuarioBloqueo;
        card.dataset.estado = estadoTexto;

        if (estaBloqueada) {
            const badge = document.createElement('div');
            badge.className = 'bloqueo-badge';
            badge.title = `Bloqueada por ${usuarioBloqueo}`;
            const lockIcon = document.createElement('i');
            lockIcon.className = 'fa-solid fa-lock';
            badge.appendChild(lockIcon);
            card.appendChild(badge);
        }

        const pNum = document.createElement('p');
        pNum.className = 'mesa-numero';
        pNum.textContent = numeroTexto;
        card.appendChild(pNum);

        if (estadoTexto === 'libre') {
            const pLibre = document.createElement('p');
            pLibre.className = 'mesa-estado-texto';
            pLibre.style.opacity = '0.7';
            pLibre.textContent = 'LIBRE';
            card.appendChild(pLibre);
        } else {
            const garzon = mesa.nombreGarzon ? String(mesa.nombreGarzon) : 'Ocupada';
            const cubiertos = Number(mesa.cubiertos) || 0;

            const divEstado = document.createElement('div');
            divEstado.className = 'mesa-estado-texto';
            divEstado.title = `Garzón: ${garzon} | Comensales: ${cubiertos}`;

            const spanGarzon = document.createElement('span');
            const iconGarzon = document.createElement('i');
            iconGarzon.className = 'fa-solid fa-clipboard-user me-1';
            spanGarzon.append(iconGarzon, document.createTextNode(` ${garzon}`));

            const spanCub = document.createElement('span');
            const iconCub = document.createElement('i');
            iconCub.className = 'fa-solid fa-utensils me-1';
            spanCub.append(iconCub, document.createTextNode(` ${cubiertos}`));

            divEstado.append(spanGarzon, spanCub);

            const divTiempo = document.createElement('div');
            divTiempo.className = 'mesa-tiempo';
            const divFecha = document.createElement('div');
            divFecha.textContent = mesa.fecha == null ? '' : String(mesa.fecha);
            const divHora = document.createElement('div');
            divHora.textContent = mesa.hora == null ? '' : String(mesa.hora);
            divTiempo.append(divFecha, divHora);

            card.append(divEstado, divTiempo);
        }

        col.appendChild(card);
        return col;
    }

    function abrirModalCubiertos(punto, numero) {
        document.getElementById('formCubiertos').action = `${MESA_ABRIR_BASE}${encodeURIComponent(punto)}/${encodeURIComponent(numero)}/`;
        document.getElementById('lbl-mesa-modal').textContent = numero;
        valorActual = '';
        actualizarPantalla();
        modalCubiertosObj.show();
    }

    function abrirModalRetomar(punto, numero) {
        mesaRetomarPendiente = { punto: punto, numero: numero };
        const lblNum = document.getElementById('lbl-mesa-retomar');
        if (lblNum) lblNum.textContent = numero;
        if (modalRetomarObj) {
            modalRetomarObj.show();
        }
    }

    function ejecutarAlCerrarRetomar(callback) {
        const modalRetomarEl = document.getElementById('modalRetomarMesa');
        if (!modalRetomarObj || !modalRetomarEl || !modalRetomarEl.classList.contains('show')) {
            callback();
            return;
        }
        modalRetomarEl.addEventListener('hidden.bs.modal', callback, { once: true });
        modalRetomarObj.hide();
    }

    function confirmarRetomarMesa() {
        if (retomandoMesa || !mesaRetomarPendiente) return;
        const { punto, numero } = mesaRetomarPendiente;
        const token = (document.querySelector('[name=csrfmiddlewaretoken]') || {}).value || window.MerquenPOS.getCookie('csrftoken');
        const btnRetomar = document.getElementById('btn-confirmar-retomar-mesa');
        const btnCancelar = document.getElementById('btn-cancelar-retomar-mesa');

        retomandoMesa = true;
        if (btnRetomar) btnRetomar.disabled = true;
        if (btnCancelar) btnCancelar.disabled = true;

        fetch(API_RETOMAR_MESA, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': token
            },
            body: JSON.stringify({ punto: punto, mesa: numero })
        })
        .then(async response => {
            const data = await response.json().catch(() => ({}));
            if (response.status === 409) {
                mostrarToast(data.message || data.error || 'No se pudo retomar la mesa porque está en uso.', 'warning', 5000);
                ejecutarAlCerrarRetomar(() => refreshActiveTabData(punto));
                return;
            }
            if (!response.ok || data.status !== 'ok') {
                throw new Error(data.message || data.error || 'No se pudo retomar la mesa.');
            }
            if (data.libre) {
                ejecutarAlCerrarRetomar(() => abrirModalCubiertos(punto, numero));
            } else if (data.vacia) {
                ejecutarAlCerrarRetomar(() => {
                    document.getElementById('lbl-mesa-anular').textContent = numero;
                    document.getElementById('hdn-folio-anular').value = data.folio;
                    document.getElementById('hdn-url-seguir').value = data.url_comanda;
                    modalAnularObj.show();
                });
            } else if (data.url_comanda) {
                window.location.href = data.url_comanda;
            }
        })
        .catch(error => {
            mostrarToast(error.message || 'Error de red al retomar la mesa.', 'danger', 5000);
            ejecutarAlCerrarRetomar(() => refreshActiveTabData(punto));
        })
        .finally(() => {
            retomandoMesa = false;
            if (btnRetomar) btnRetomar.disabled = false;
            if (btnCancelar) btnCancelar.disabled = false;
        });
    }

    function handleMesaCardClick(punto, numero, estaBloqueada, usuarioBloqueo, estadoVisual, puedeRetomar) {
        if (estaBloqueada === true) {
            if (puedeRetomar === true) {
                abrirModalRetomar(punto, numero);
                return;
            }
            mostrarToast(`MESA OCUPADA: siendo utilizada por ${usuarioBloqueo || 'otro usuario'}.`, 'warning');
            return;
        }

        if (estadoVisual === 'libre') {
            abrirModalCubiertos(punto, numero);
        } else {
            fetch(`${API_VERIFICAR_BASE}${encodeURIComponent(punto)}/${encodeURIComponent(numero)}/`)
                .then(async res => {
                    const data = await res.json().catch(() => ({}));
                    if (!res.ok) {
                        throw new Error(data.message || data.error || 'No se pudo verificar el estado de la mesa.');
                    }
                    return data;
                })
                .then(data => {
                    if (data.bloqueada === true) {
                        if (data.puede_retomar === true) {
                            abrirModalRetomar(punto, numero);
                            return;
                        }
                        mostrarToast(`MESA OCUPADA: siendo utilizada por ${data.usuario_bloqueo || 'otro usuario'}.`, 'warning', 5000);
                        refreshActiveTabData(punto);
                        return;
                    }
                    if (data.vacia) {
                        document.getElementById('lbl-mesa-anular').textContent = numero;
                        document.getElementById('hdn-folio-anular').value = data.folio;
                        document.getElementById('hdn-url-seguir').value = data.url_comanda;
                        modalAnularObj.show();
                    } else {
                        window.location.href = data.url_comanda;
                    }
                })
                .catch(error => {
                    console.error('Error al verificar la mesa:', error);
                    mostrarToast(error.message || 'Error de red al verificar el estado de la mesa.');
                });
        }
    }

    function seguirAtendiendo() {
        window.location.href = document.getElementById('hdn-url-seguir').value;
    }

    function confirmarAnulacion() {
        if (anulandoMesa) return;
        const folio = document.getElementById('hdn-folio-anular').value;
        const token = (document.querySelector('[name=csrfmiddlewaretoken]') || {}).value || window.MerquenPOS.getCookie('csrftoken');
        const btnAnular = document.getElementById('btn-confirmar-anular-mesa');

        anulandoMesa = true;
        if (btnAnular) btnAnular.disabled = true;

        fetch(API_ANULAR_MESA, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': token
            },
            body: JSON.stringify({ folio: folio })
        })
        .then(async response => {
            const data = await response.json().catch(() => ({}));
            if (response.status === 409) {
                if (modalAnularObj) modalAnularObj.hide();
                mostrarToast(data.message || data.error || 'La mesa está siendo utilizada en otro dispositivo.', 'warning', 5000);
                const activeTab = document.querySelector('#puntosVentaTab .nav-link.active');
                if (activeTab) refreshActiveTabData(activeTab.dataset.puntoCodigo);
                return;
            }
            if (!response.ok || data.status !== 'ok') {
                throw new Error(data.message || 'No se pudo anular la mesa.');
            }
            window.location.reload();
        })
        .catch(error => {
            mostrarToast(error.message || 'Error de red al anular la mesa.');
        })
        .finally(() => {
            anulandoMesa = false;
            if (btnAnular) btnAnular.disabled = false;
        });
    }

    function actualizarPantalla() {
        const display = getDisplayEl();
        if (display) {
            display.textContent = valorActual === '' ? '' : valorActual;
        }
    }

    function agregarNumero(num) {
        if (valorActual === '' && num === '0') return;
        if (valorActual.length >= 3) return;
        valorActual += num;
        actualizarPantalla();
    }

    function borrarNumero() {
        valorActual = valorActual.slice(0, -1);
        actualizarPantalla();
    }

    function confirmarYEnviar() {
        if (enviandoCubiertos) return;
        if (valorActual === '' || parseInt(valorActual, 10) === 0) {
            mostrarToast('Debe ingresar al menos 1 cubierto.', 'warning');
            return;
        }

        enviandoCubiertos = true;
        const btnAceptar = document.getElementById('btn-aceptar-cubiertos');
        if (btnAceptar) btnAceptar.disabled = true;

        document.getElementById('inputCubiertos').value = valorActual;
        document.getElementById('formCubiertos').submit();
    }

    // Exponer acciones de botones estáticos de modales
    window.agregarNumero = agregarNumero;
    window.borrarNumero = borrarNumero;
    window.confirmarYEnviar = confirmarYEnviar;
    window.seguirAtendiendo = seguirAtendiendo;
    window.confirmarAnulacion = confirmarAnulacion;

    document.addEventListener('DOMContentLoaded', function () {
        const serverMessages = document.querySelectorAll('#server-messages > div');
        if (serverMessages.length > 0) {
            const mapTipo = { error: 'danger', warning: 'warning', success: 'success', info: 'info' };
            serverMessages.forEach(el => {
                const texto = (el.textContent || '').trim();
                if (!texto) return;
                const tipo = mapTipo[el.dataset.level] || 'warning';
                mostrarToast(texto, tipo, 5000);
            });
        }

        const paramsUrl = new URLSearchParams(window.location.search);
        const motivo = paramsUrl.get('motivo');
        if (motivo) {
            const mesaParam = (paramsUrl.get('mesa') || '').trim();
            if (motivo === 'inactividad') {
                const msg = mesaParam
                    ? `La Mesa ${mesaParam} se cerró y comandó automáticamente por inactividad (5 min).`
                    : 'La mesa se cerró y comandó automáticamente por inactividad (5 min).';
                mostrarToast(msg, 'warning', 5500);
            } else if (motivo === 'bloqueo_perdido') {
                const msg = mesaParam
                    ? `Se perdió el bloqueo exclusivo de la Mesa ${mesaParam}.`
                    : 'Se perdió el bloqueo exclusivo de la mesa.';
                mostrarToast(msg, 'warning', 5500);
            }
            paramsUrl.delete('motivo');
            paramsUrl.delete('mesa');
            const restoQuery = paramsUrl.toString();
            const nuevaUrl = window.location.pathname + (restoQuery ? `?${restoQuery}` : '') + window.location.hash;
            window.history.replaceState({}, document.title, nuevaUrl);
        }

        const modalCubiertosEl = document.getElementById('modalCubiertos');
        const modalAnularEl = document.getElementById('modalAnularMesa');
        const modalRetomarEl = document.getElementById('modalRetomarMesa');

        if (modalCubiertosEl) {
            modalCubiertosObj = new bootstrap.Modal(modalCubiertosEl);
            modalCubiertosEl.addEventListener('show.bs.modal', stopAutoRefresh);
            modalCubiertosEl.addEventListener('hidden.bs.modal', () => {
                enviandoCubiertos = false;
                const btnAceptar = document.getElementById('btn-aceptar-cubiertos');
                if (btnAceptar) btnAceptar.disabled = false;
                if (!hayModalAbierto()) startAutoRefresh();
            });
        }

        if (modalAnularEl) {
            modalAnularObj = new bootstrap.Modal(modalAnularEl);
            modalAnularEl.addEventListener('show.bs.modal', stopAutoRefresh);
            modalAnularEl.addEventListener('hidden.bs.modal', () => {
                if (!hayModalAbierto()) startAutoRefresh();
            });
        }

        if (modalRetomarEl) {
            modalRetomarObj = new bootstrap.Modal(modalRetomarEl);
            modalRetomarEl.addEventListener('show.bs.modal', stopAutoRefresh);
            modalRetomarEl.addEventListener('hidden.bs.modal', () => {
                retomandoMesa = false;
                mesaRetomarPendiente = null;
                const btnRetomar = document.getElementById('btn-confirmar-retomar-mesa');
                const btnCancelar = document.getElementById('btn-cancelar-retomar-mesa');
                if (btnRetomar) btnRetomar.disabled = false;
                if (btnCancelar) btnCancelar.disabled = false;
                if (!hayModalAbierto()) startAutoRefresh();
            });
            const btnConfirmarRetomar = document.getElementById('btn-confirmar-retomar-mesa');
            if (btnConfirmarRetomar) {
                btnConfirmarRetomar.addEventListener('click', confirmarRetomarMesa);
            }
        }

        // Polling inteligente: pausa en segundo plano y refresca una vez al volver
        document.addEventListener('visibilitychange', () => {
            if (document.hidden) {
                stopAutoRefresh();
            } else {
                refrescarPestanaActivaSiCorresponde();
                startAutoRefresh();
            }
        });

        startAutoRefresh();

        const tabContent = document.getElementById('puntosVentaTabContent');
        if (tabContent) {
            tabContent.addEventListener('click', function (event) {
                const card = event.target.closest('.mesa-card');
                if (!card || !tabContent.contains(card)) return;
                handleMesaCardClick(
                    card.dataset.punto || '',
                    card.dataset.numero || '',
                    card.dataset.bloqueada === 'true',
                    card.dataset.usuarioBloqueo || '',
                    card.dataset.estado || 'libre',
                    card.dataset.puedeRetomar === 'true'
                );
            });
        }

        const tabContainer = document.getElementById('puntosVentaTab');
        if (tabContainer) {
            tabContainer.addEventListener('show.bs.tab', function (event) {
                const tab = event.target;
                const puntoId = tab.id.replace('tab-', '');

                localStorage.setItem('activeTab_Mesas', puntoId);

                if (tab.dataset.loaded === 'true') {
                    return;
                }

                const puntoCodigo = tab.dataset.puntoCodigo;
                const panelId = tab.dataset.bsTarget;
                const panel = document.querySelector(panelId);
                const mesasContainer = panel ? panel.querySelector('.mesas-container') : null;
                if (!mesasContainer) return;

                fetch(`${API_MESAS_BASE}${encodeURIComponent(puntoCodigo)}/`)
                    .then(response => {
                        if (!response.ok) throw new Error('Error de red al cargar las mesas.');
                        return response.json();
                    })
                    .then(data => {
                        mesasContainer.replaceChildren();

                        if (!data.mesas || data.mesas.length === 0) {
                            const emptyCol = document.createElement('div');
                            emptyCol.className = 'col-12 text-center py-5';
                            const emptyText = document.createElement('p');
                            emptyText.className = 'text-muted';
                            emptyText.textContent = 'No hay mesas configuradas en este sector.';
                            emptyCol.appendChild(emptyText);
                            mesasContainer.appendChild(emptyCol);
                        } else {
                            const fragment = document.createDocumentFragment();
                            data.mesas.forEach(mesa => {
                                fragment.appendChild(createMesaCardElement(mesa, puntoCodigo));
                            });
                            mesasContainer.appendChild(fragment);
                        }

                        tab.dataset.loaded = 'true';
                    })
                    .catch(error => {
                        console.error('Error en la petición AJAX:', error);
                        const errCol = document.createElement('div');
                        errCol.className = 'col-12';
                        const errText = document.createElement('p');
                        errText.className = 'text-center text-danger w-100 py-5';
                        errText.textContent = 'No se pudieron cargar las mesas. Intente de nuevo.';
                        errCol.appendChild(errText);
                        mesasContainer.replaceChildren(errCol);
                    });
            });

            const activeTab = localStorage.getItem('activeTab_Mesas');
            if (activeTab) {
                const tabElement = document.getElementById('tab-' + activeTab);
                if (tabElement) {
                    tabElement.click();
                }
            }
        }
    });
})();
