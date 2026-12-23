(function () {
    'use strict';

    const REFRESH_INTERVAL_MS = 30000;

    let modalCubiertosObj = null;
    let modalAnularObj = null;
    let refreshIntervalId = null;
    let refrescoEnCurso = false;
    let valorActual = '';
    let enviandoCubiertos = false;
    let anulandoMesa = false;

    const bodyData = document.body ? document.body.dataset : {};
    const API_MESAS_BASE = bodyData.apiMesasBase || '/pos/api/mesas/';
    const API_VERIFICAR_BASE = bodyData.apiVerificarBase || '/pos/api/mesa/verificar/';
    const API_ANULAR_MESA = bodyData.apiAnularMesa || '/pos/api/mesa/anular/';
    const MESA_ABRIR_BASE = bodyData.mesaAbrirBase || '/pos/mesa/';

    function getDisplayEl() {
        return document.getElementById('displayCubiertos');
    }

    function mostrarToast(mensaje, tipo = 'danger') {
        const container = document.getElementById('toast-container-mesas');
        if (!container) return;

        const estilos = {
            success: { bg: 'text-bg-success', close: 'btn-close btn-close-white' },
            warning: { bg: 'text-bg-warning text-dark', close: 'btn-close' },
            info: { bg: 'text-bg-info text-dark', close: 'btn-close' },
            danger: { bg: 'text-bg-danger', close: 'btn-close btn-close-white' }
        };
        const estilo = estilos[tipo] || estilos.danger;

        const toastEl = document.createElement('div');
        toastEl.className = `toast align-items-center ${estilo.bg} border-0 shadow`;
        toastEl.setAttribute('role', 'alert');
        toastEl.setAttribute('aria-live', 'assertive');
        toastEl.setAttribute('aria-atomic', 'true');

        const wrapper = document.createElement('div');
        wrapper.className = 'd-flex';

        const body = document.createElement('div');
        body.className = 'toast-body fw-semibold';
        body.textContent = mensaje;

        const closeBtn = document.createElement('button');
        closeBtn.type = 'button';
        closeBtn.className = `${estilo.close} me-2 m-auto`;
        closeBtn.setAttribute('data-bs-dismiss', 'toast');
        closeBtn.setAttribute('aria-label', 'Cerrar');

        wrapper.append(body, closeBtn);
        toastEl.appendChild(wrapper);
        container.appendChild(toastEl);

        const toast = new bootstrap.Toast(toastEl, { delay: 3500 });
        toastEl.addEventListener('hidden.bs.toast', () => toastEl.remove());
        toast.show();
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
        const usuarioBloqueo = mesa.usuarioBloqueo == null ? '' : String(mesa.usuarioBloqueo);

        const card = document.createElement('div');
        card.className = `mesa-card estado-${estadoTexto}`;
        card.dataset.punto = String(puntoCodigo);
        card.dataset.numero = numeroTexto;
        card.dataset.bloqueada = estaBloqueada ? 'true' : 'false';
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

    function handleMesaCardClick(punto, numero, estaBloqueada, usuarioBloqueo, estadoVisual) {
        if (estaBloqueada === true) {
            mostrarToast(`MESA OCUPADA: siendo utilizada por ${usuarioBloqueo || 'otro usuario'}.`, 'warning');
            return;
        }

        if (estadoVisual === 'libre') {
            document.getElementById('formCubiertos').action = `${MESA_ABRIR_BASE}${encodeURIComponent(punto)}/${encodeURIComponent(numero)}/`;
            document.getElementById('lbl-mesa-modal').textContent = numero;
            valorActual = '';
            actualizarPantalla();
            modalCubiertosObj.show();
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
        const token = document.querySelector('[name=csrfmiddlewaretoken]').value;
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
        const modalCubiertosEl = document.getElementById('modalCubiertos');
        const modalAnularEl = document.getElementById('modalAnularMesa');

        if (modalCubiertosEl) {
            modalCubiertosObj = new bootstrap.Modal(modalCubiertosEl);
            modalCubiertosEl.addEventListener('show.bs.modal', stopAutoRefresh);
            modalCubiertosEl.addEventListener('hidden.bs.modal', () => {
                enviandoCubiertos = false;
                const btnAceptar = document.getElementById('btn-aceptar-cubiertos');
                if (btnAceptar) btnAceptar.disabled = false;
                startAutoRefresh();
            });
        }

        if (modalAnularEl) {
            modalAnularObj = new bootstrap.Modal(modalAnularEl);
            modalAnularEl.addEventListener('show.bs.modal', stopAutoRefresh);
            modalAnularEl.addEventListener('hidden.bs.modal', startAutoRefresh);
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
                    card.dataset.estado || 'libre'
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
