(function () {
    'use strict';

    const ctx = window.MerquenPOS.comanda;
    const { config, caches, state, modals, mostrarToast, parseJsonResponse } = ctx;

    function obtenerOpcionesMenuCacheadas(clase, grupo, codigo) {
        const cacheKey = `${clase}|${grupo}|${codigo}`;
        if (caches.opcionesMenu.has(cacheKey)) {
            return Promise.resolve(caches.opcionesMenu.get(cacheKey));
        }

        return fetch(`/pos/api/menu/opciones/${encodeURIComponent(clase)}/${encodeURIComponent(grupo)}/${encodeURIComponent(codigo)}/`)
            .then(res => parseJsonResponse(res, false))
            .then(data => {
                caches.opcionesMenu.set(cacheKey, data);
                return data;
            });
    }

    function completarMenuExistente(index) {
        state.menuPadreEditando = state.comanda[index];

        if (!state.menuPadreEditando || !state.menuPadreEditando.subindice) {
            mostrarToast("Para agregar más opciones a un menú recién ingresado, por favor presione 'Confirmar' primero.", 'warning');
            state.menuPadreEditando = null;
            return;
        }

        const { clase, codigo, grupo } = state.menuPadreEditando;

        obtenerOpcionesMenuCacheadas(clase, grupo, codigo)
            .then(data => {
                if (data.sin_opciones) {
                    mostrarToast('Este menú no tiene opciones configurables.', 'warning');
                    state.menuPadreEditando = null;
                } else {
                    abrirModalArmarMenu(state.menuPadreEditando, data.opciones);
                }
            })
            .catch(err => {
                state.menuPadreEditando = null;
                mostrarToast(err.message || 'No se pudieron cargar las opciones del menú.');
            });
    }

    function abrirModalArmarMenu(menuPadre, opciones) {
        const esEdicion = !!state.menuPadreEditando;

        state.menuArmablePendiente = {
            productoPadre: menuPadre,
            opcionesDisponibles: opciones,
            selecciones: {}
        };

        document.getElementById('nombre-menu-armable').textContent = menuPadre.nombre;
        const accordionContainer = document.getElementById('accordion-opciones-menu');
        accordionContainer.replaceChildren();

        const categorias = Object.keys(opciones);

        categorias.forEach((categoria, index) => {
            const categoriaId = categoria.replace(/\s+/g, '-');
            const opcionesCategoria = opciones[categoria];

            state.menuArmablePendiente.selecciones[categoria] = {};

            let cantidadYaIngresada = 0;
            if (esEdicion) {
                const hijos = state.comanda.filter(item => {
                    if (!item.es_hijo) return false;
                    if (state.menuPadreEditando.subindice && String(item.indice) === String(state.menuPadreEditando.subindice)) return true;
                    if (state.menuPadreEditando.frontend_group_id && item.frontend_group_id === state.menuPadreEditando.frontend_group_id) return true;
                    return false;
                });

                hijos.forEach(hijo => {
                    if (opcionesCategoria.some(opt => String(opt.producto) === String(hijo.codigo) && String(opt.clase) === String(hijo.clase) && String(opt.grupo) === String(hijo.grupo))) {
                        cantidadYaIngresada += hijo.cantidad;
                    }
                });
            }
            const cantidadFaltante = menuPadre.cantidad - cantidadYaIngresada;

            document.getElementById('cantidad-menu-armable').textContent = esEdicion ? `hasta ${cantidadFaltante}` : menuPadre.cantidad;

            const accordionItem = document.createElement('div');
            accordionItem.className = 'accordion-item';

            const h2 = document.createElement('h2');
            h2.className = 'accordion-header';

            if (cantidadFaltante <= 0) {
                const btnDisabled = document.createElement('button');
                btnDisabled.className = 'accordion-button collapsed';
                btnDisabled.type = 'button';
                btnDisabled.disabled = true;

                const spanCat = document.createElement('span');
                spanCat.className = 'fw-bold text-muted';
                spanCat.textContent = categoria;

                const badgeComp = document.createElement('span');
                badgeComp.className = 'badge bg-success ms-auto me-2';
                const iconCheck = document.createElement('i');
                iconCheck.className = 'fa-solid fa-check me-1';
                badgeComp.append(iconCheck, document.createTextNode(' Completo'));

                btnDisabled.append(spanCat, badgeComp);
                h2.appendChild(btnDisabled);
                accordionItem.appendChild(h2);
            } else {
                h2.id = `heading-${categoriaId}`;
                const btnHeader = document.createElement('button');
                btnHeader.className = `accordion-button ${index !== 0 ? 'collapsed' : ''}`;
                btnHeader.type = 'button';
                btnHeader.setAttribute('data-bs-toggle', 'collapse');
                btnHeader.setAttribute('data-bs-target', `#collapse-${categoriaId}`);
                btnHeader.setAttribute('aria-expanded', index === 0 ? 'true' : 'false');

                const spanCat = document.createElement('span');
                spanCat.className = 'fw-bold';
                spanCat.textContent = categoria;

                const badgeCont = document.createElement('span');
                badgeCont.className = 'badge bg-secondary ms-auto me-2';
                badgeCont.id = `contador-cat-${categoriaId}`;
                badgeCont.textContent = `0 / ${cantidadFaltante}`;

                btnHeader.append(spanCat, badgeCont);
                h2.appendChild(btnHeader);

                const collapseDiv = document.createElement('div');
                collapseDiv.id = `collapse-${categoriaId}`;
                collapseDiv.className = `accordion-collapse collapse ${index === 0 ? 'show' : ''}`;
                collapseDiv.setAttribute('data-bs-parent', '#accordion-opciones-menu');

                const bodyDiv = document.createElement('div');
                bodyDiv.className = 'accordion-body p-0';

                const listGroup = document.createElement('div');
                listGroup.className = 'list-group list-group-flush';

                opcionesCategoria.forEach(opcion => {
                    const opcionId = `${opcion.clase}-${opcion.grupo}-${opcion.producto}`;
                    state.menuArmablePendiente.selecciones[categoria][opcionId] = 0;

                    const rowItem = document.createElement('div');
                    rowItem.className = 'list-group-item d-flex justify-content-between align-items-center';

                    const spanProd = document.createElement('span');
                    spanProd.className = 'fw-semibold';
                    spanProd.textContent = opcion.nproducto == null ? '' : String(opcion.nproducto);

                    const inputGroup = document.createElement('div');
                    inputGroup.className = 'input-group menu-qty-group';

                    const btnMenos = document.createElement('button');
                    btnMenos.className = 'btn btn-outline-danger fw-bold btn-menu-qty';
                    btnMenos.type = 'button';
                    btnMenos.textContent = '-';
                    btnMenos.addEventListener('click', () => restarOpcionMenu(categoria, opcionId));

                    const spanQty = document.createElement('span');
                    spanQty.className = 'form-control text-center fw-bold bg-light menu-qty-display';
                    spanQty.id = `qty-span-${opcionId}`;
                    spanQty.textContent = '0';

                    const btnMas = document.createElement('button');
                    btnMas.className = 'btn btn-outline-success fw-bold btn-menu-qty';
                    btnMas.type = 'button';
                    btnMas.dataset.action = 'sumar-opcion';
                    btnMas.textContent = '+';
                    btnMas.addEventListener('click', () => sumarOpcionMenu(categoria, opcionId, cantidadFaltante));

                    inputGroup.append(btnMenos, spanQty, btnMas);
                    rowItem.append(spanProd, inputGroup);
                    listGroup.appendChild(rowItem);
                });

                bodyDiv.appendChild(listGroup);
                collapseDiv.appendChild(bodyDiv);
                accordionItem.append(h2, collapseDiv);
            }

            accordionContainer.appendChild(accordionItem);
        });

        document.getElementById('btn-confirmar-menu-armable').disabled = true;
        modals.armarMenu.show();
    }

    function sumarOpcionMenu(categoria, opcionId, cantidadMaximaCategoria) {
        const seleccionesCategoria = state.menuArmablePendiente.selecciones[categoria];
        const totalActual = Object.values(seleccionesCategoria).reduce((sum, val) => sum + val, 0);

        if (totalActual < cantidadMaximaCategoria) {
            seleccionesCategoria[opcionId]++;
            actualizarUIOpcion(categoria, opcionId, cantidadMaximaCategoria);
        }
    }

    function restarOpcionMenu(categoria, opcionId) {
        const seleccionesCategoria = state.menuArmablePendiente.selecciones[categoria];
        if (seleccionesCategoria[opcionId] > 0) {
            seleccionesCategoria[opcionId]--;

            const categoriaId = categoria.replace(/\s+/g, '-');
            const contadorBadge = document.getElementById(`contador-cat-${categoriaId}`);
            const cantidadMaximaCategoria = contadorBadge ? parseInt(contadorBadge.textContent.split('/')[1].trim(), 10) : 0;
            actualizarUIOpcion(categoria, opcionId, cantidadMaximaCategoria);
        }
    }

    function actualizarUIOpcion(categoria, opcionId, cantidadMaximaCategoria) {
        const seleccionesCategoria = state.menuArmablePendiente.selecciones[categoria];
        const cantidadActualOpcion = seleccionesCategoria[opcionId];

        document.getElementById(`qty-span-${opcionId}`).textContent = cantidadActualOpcion;

        const totalCategoria = Object.values(seleccionesCategoria).reduce((sum, val) => sum + val, 0);
        const categoriaId = categoria.replace(/\s+/g, '-');
        const contadorBadge = document.getElementById(`contador-cat-${categoriaId}`);
        if (contadorBadge) {
            contadorBadge.textContent = `${totalCategoria} / ${cantidadMaximaCategoria}`;
        }

        const collapseContainer = document.getElementById(`collapse-${categoriaId}`);
        if (collapseContainer) {
            const plusButtons = collapseContainer.querySelectorAll('button[data-action="sumar-opcion"]');
            if (totalCategoria >= cantidadMaximaCategoria) {
                plusButtons.forEach(btn => btn.disabled = true);
                if (contadorBadge) contadorBadge.classList.replace('bg-secondary', 'bg-success');
            } else {
                plusButtons.forEach(btn => btn.disabled = false);
                if (contadorBadge) contadorBadge.classList.replace('bg-success', 'bg-secondary');
            }
        }

        validarSeleccionMenuCompleta();
    }

    function validarSeleccionMenuCompleta() {
        if (!state.menuArmablePendiente) return;
        let totalSeleccionado = 0;
        for (const categoria in state.menuArmablePendiente.selecciones) {
            totalSeleccionado += Object.values(state.menuArmablePendiente.selecciones[categoria]).reduce((sum, val) => sum + val, 0);
        }
        document.getElementById('btn-confirmar-menu-armable').disabled = (totalSeleccionado === 0);
    }

    function confirmarMenuArmable() {
        if (!state.menuArmablePendiente || state.confirmandoMenu) return;
        const { productoPadre, selecciones, opcionesDisponibles } = state.menuArmablePendiente;
        const esEdicion = !!state.menuPadreEditando;
        const btnConfirmar = document.getElementById('btn-confirmar-menu-armable');
        const frontendGroupId = esEdicion ? state.menuPadreEditando.frontend_group_id : Date.now();
        const cuentaDestino = esEdicion ? state.menuPadreEditando.cuenta : state.cuentaVisible;

        const opcionesNuevas = [];
        for (const categoria in selecciones) {
            for (const opcionId in selecciones[categoria]) {
                const cantidadSeleccionada = selecciones[categoria][opcionId];

                if (cantidadSeleccionada > 0) {
                    const opcionDataOriginal = opcionesDisponibles[categoria].find(opt =>
                        `${opt.clase}-${opt.grupo}-${opt.producto}` === opcionId
                    );

                    if (opcionDataOriginal) {
                        opcionesNuevas.push({
                            codigo: String(opcionDataOriginal.producto),
                            nombre: opcionDataOriginal.nproducto,
                            precio: 0,
                            cantidad: cantidadSeleccionada,
                            clase: String(opcionDataOriginal.clase),
                            grupo: String(opcionDataOriginal.grupo),
                            estado: 'nuevo',
                            nota: '',
                            cuenta: cuentaDestino,
                            es_hijo: true,
                            menu: '1',
                            indice: esEdicion ? String(state.menuPadreEditando.subindice) : null,
                            subindice: null,
                            total_categorias: 0,
                            frontend_group_id: frontendGroupId
                        });
                    }
                }
            }
        }

        if (esEdicion) {
            if (opcionesNuevas.length === 0) {
                modals.armarMenu.hide();
                return;
            }

            const payload = {
                folio: config.folio,
                punto: config.punto,
                cuenta: state.menuPadreEditando.cuenta,
                indice_padre: state.menuPadreEditando.subindice,
                opciones: opcionesNuevas.map(h => ({
                    producto: h.codigo, clase: h.clase, grupo: h.grupo,
                    cantidad: h.cantidad, nota: h.nota
                }))
            };

            state.confirmandoMenu = true;
            btnConfirmar.disabled = true;

            fetch('/pos/api/ticket/agregar_opciones_menu/', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': config.csrftoken },
                body: JSON.stringify(payload)
            })
            .then(res => parseJsonResponse(res, true))
            .then(data => {
                const opcionesResp = Array.isArray(data.opciones) ? data.opciones : [];
                opcionesNuevas.forEach((h, idx) => {
                    if (opcionesResp[idx]) {
                        h.indice = opcionesResp[idx].indice != null ? String(opcionesResp[idx].indice) : h.indice;
                        h.subindice = opcionesResp[idx].subindice != null ? String(opcionesResp[idx].subindice) : null;
                    }
                });
                state.comanda.push(...opcionesNuevas);
                modals.armarMenu.hide();
                state.menuArmablePendiente = null;
                state.menuPadreEditando = null;
                state.productoPendiente = null;
                ctx.renderizarTicket();
            })
            .catch(err => {
                mostrarToast(err.message || 'No se pudieron agregar las opciones del menú.');
            })
            .finally(() => {
                state.confirmandoMenu = false;
                if (state.menuArmablePendiente) validarSeleccionMenuCompleta();
            });
        } else {
            const itemPadre = {
                ...productoPadre,
                estado: 'nuevo',
                nota: '',
                cuenta: cuentaDestino,
                indice: null,
                subindice: null,
                es_hijo: false,
                frontend_group_id: frontendGroupId,
                menu: '1',
                total_categorias: Object.keys(opcionesDisponibles).length
            };

            const payload = {
                folio: config.folio,
                punto: config.punto,
                cuenta: cuentaDestino,
                producto_padre: {
                    producto: itemPadre.codigo, clase: itemPadre.clase, grupo: itemPadre.grupo,
                    precio: itemPadre.precio, cantidad: itemPadre.cantidad, nota: itemPadre.nota
                },
                opciones: opcionesNuevas.map(h => ({
                    producto: h.codigo, clase: h.clase, grupo: h.grupo,
                    precio: h.precio, cantidad: h.cantidad, nota: h.nota
                }))
            };

            state.confirmandoMenu = true;
            btnConfirmar.disabled = true;

            fetch('/pos/api/ticket/agregar/', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': config.csrftoken },
                body: JSON.stringify(payload)
            })
            .then(res => parseJsonResponse(res, true))
            .then(data => {
                if (data.indice != null) itemPadre.indice = String(data.indice);
                if (data.subindice != null) itemPadre.subindice = String(data.subindice);
                const opcionesResp = Array.isArray(data.opciones) ? data.opciones : [];
                opcionesNuevas.forEach((h, idx) => {
                    if (opcionesResp[idx]) {
                        h.indice = opcionesResp[idx].indice != null ? String(opcionesResp[idx].indice) : itemPadre.indice;
                        h.subindice = opcionesResp[idx].subindice != null ? String(opcionesResp[idx].subindice) : null;
                    } else if (itemPadre.indice) {
                        h.indice = itemPadre.indice;
                    }
                });
                state.comanda.push(itemPadre, ...opcionesNuevas);
                modals.armarMenu.hide();
                state.menuArmablePendiente = null;
                state.menuPadreEditando = null;
                state.productoPendiente = null;
                ctx.renderizarTicket();
            })
            .catch(err => {
                mostrarToast(err.message || 'No se pudo guardar el menú armado.');
            })
            .finally(() => {
                state.confirmandoMenu = false;
                if (state.menuArmablePendiente) validarSeleccionMenuCompleta();
            });
        }
    }

    ctx.obtenerOpcionesMenuCacheadas = obtenerOpcionesMenuCacheadas;
    ctx.completarMenuExistente = completarMenuExistente;
    ctx.abrirModalArmarMenu = abrirModalArmarMenu;
    ctx.confirmarMenuArmable = confirmarMenuArmable;
})();
