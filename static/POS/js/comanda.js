(function () {
    'use strict';

    const appEl = document.getElementById('comanda-app');
    const FOLIO_ACTUAL = appEl ? (appEl.dataset.folio || '') : '';
    const PUNTO_ACTUAL = appEl ? (appEl.dataset.punto || '') : '';
    const URL_SELECCION_MESAS = appEl ? (appEl.dataset.urlSeleccionMesas || '/pos/mesas/') : '/pos/mesas/';

    let nivelActual = 'familias';
    let claseActiva = '';
    let nombreFamiliaActiva = '';
    let multiplicadorActivo = 1;
    let comandandoEnCurso = false;
    let confirmandoMenu = false;
    let creandoCuenta = false;
    let actualizandoCubiertos = false;
    let guardandoNota = false;
    let moviendoProducto = false;

    // Cachés en memoria (Map) para navegación instantánea de catálogo durante la sesión de la pantalla
    const cacheGrupos = new Map();
    const cacheProductos = new Map();
    const cacheVariedades = new Map();
    const cacheOpcionesMenu = new Map();

    function mostrarToast(mensaje, tipo = 'danger') {
        const container = document.getElementById('toast-container-comanda');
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

    async function parseJsonResponse(res, requireOkStatus = true) {
        const data = await res.json().catch(() => ({}));
        if (!res.ok || (requireOkStatus && data.status !== 'ok')) {
            throw new Error(data.message || data.error || 'Error de comunicación con el servidor.');
        }
        return data;
    }

    function crearBotonProducto(p, clase, grupo) {
        const col = document.createElement('div');
        col.className = 'col';

        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'btn-pos btn-producto w-100';

        const content = document.createElement('div');
        const nombreSpan = document.createElement('span');
        nombreSpan.className = 'd-block mb-1';
        nombreSpan.textContent = p.nombre == null ? '' : String(p.nombre);

        const precioBadge = document.createElement('span');
        precioBadge.className = 'badge bg-success';
        precioBadge.textContent = `$${Number(p.precio)}`;

        content.append(nombreSpan, precioBadge);
        if (p.es_menu) {
            const menuBadge = document.createElement('span');
            menuBadge.className = 'badge bg-primary mt-1 ms-1';
            menuBadge.textContent = 'MENÚ';
            content.appendChild(menuBadge);
        }

        btn.appendChild(content);
        btn.addEventListener('click', () => {
            agregarAlTicket(
                String(p.codigo),
                String(p.nombre),
                Number(p.precio),
                String(clase),
                String(grupo),
                Boolean(p.es_menu)
            );
        });

        col.appendChild(btn);
        return col;
    }

    function getCookie(name) {
        let cookieValue = null;
        if (document.cookie && document.cookie !== '') {
            const cookies = document.cookie.split(';');
            for (let i = 0; i < cookies.length; i++) {
                const cookie = cookies[i].trim();
                if (cookie.substring(0, name.length + 1) === (name + '=')) {
                    cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
                    break;
                }
            }
        }
        return cookieValue;
    }
    const csrftoken = getCookie('csrftoken');

    const consumosBD = JSON.parse(document.getElementById('consumos-data').textContent);
    let cuentasActivas = JSON.parse(document.getElementById('cuentas-data').textContent);
    let cuentaVisible = cuentasActivas[0] || '1';

    let comanda = consumosBD.map(item => {
        const indiceStr = item.indice ? String(item.indice) : null;
        const subindiceStr = item.subindice ? String(item.subindice) : null;
        const isMenu = String(item.menu) === '1';

        const esHijo = (isMenu && indiceStr !== null && subindiceStr !== null && indiceStr !== subindiceStr);

        return {
            codigo: String(item.codigo),
            nombre: item.nombre,
            precio: parseFloat(item.precio),
            cantidad: parseFloat(item.cantidad),
            clase: String(item.clase),
            grupo: String(item.grupo),
            estado: String(item.flag) === '1' ? 'guardado' : 'nuevo',
            nota: item.nota || '',
            cuenta: String(item.cuenta),
            indice: indiceStr,
            subindice: subindiceStr,
            menu: isMenu ? '1' : '0',
            es_hijo: esHijo,
            total_categorias: item.total_categorias || 0,
            frontend_group_id: null
        };
    });

    let modalNotaObj, modalCubiertosObj, modalMoverObj, modalVariedadesObj, modalArmarMenuObj, modalMultiplicadorObj;
    let searchTimeout;
    let valorCubiertos = '';
    let valorMultiplicador = '';
    let menuPadreEditando = null;
    let productoPendiente = null;
    let menuArmablePendiente = null;

    document.addEventListener('DOMContentLoaded', function () {
        modalNotaObj = new bootstrap.Modal(document.getElementById('modalNota'));
        modalCubiertosObj = new bootstrap.Modal(document.getElementById('modalCubiertos'));
        modalMoverObj = new bootstrap.Modal(document.getElementById('modalMover'));
        modalVariedadesObj = new bootstrap.Modal(document.getElementById('modalVariedades'));
        modalArmarMenuObj = new bootstrap.Modal(document.getElementById('modalArmarMenu'));
        const modalMultEl = document.getElementById('modalMultiplicador');
        if (modalMultEl) {
            modalMultiplicadorObj = new bootstrap.Modal(modalMultEl);
        }

        document.getElementById('btn-confirmar-menu-armable').addEventListener('click', confirmarMenuArmable);

        document.getElementById('modalArmarMenu').addEventListener('hidden.bs.modal', function () {
            menuArmablePendiente = null;
            menuPadreEditando = null;
        });

        const gridFamilias = document.getElementById('grid-familias');
        gridFamilias.addEventListener('click', function (event) {
            const btn = event.target.closest('.btn-familia');
            if (!btn || !gridFamilias.contains(btn)) return;
            cargarGrupos(btn.dataset.punto || PUNTO_ACTUAL, btn.dataset.clase || '', btn.dataset.nombre || '');
        });

        const searchInput = document.getElementById('input-buscar-producto');
        const clearSearchBtn = document.getElementById('btn-limpiar-busqueda');
        searchInput.addEventListener('input', handleSearchInput);
        clearSearchBtn.addEventListener('click', resetSearchView);

        dibujarTabsCuentas();
        renderizarTicket();
    });

    // --- LÓGICA DE BÚSQUEDA ---
    function handleSearchInput() {
        clearTimeout(searchTimeout);
        const searchTerm = this.value.trim();
        const clearBtn = document.getElementById('btn-limpiar-busqueda');

        clearBtn.style.display = searchTerm.length > 0 ? 'block' : 'none';

        if (searchTerm.length >= 2) {
            searchTimeout = setTimeout(() => performSearch(searchTerm), 300);
        } else {
            if (document.getElementById('lbl-ruta-menu').innerText.startsWith('Resultados para:')) {
                cambiarNivel('familias', 'FAMILIAS');
            }
        }
    }

    function performSearch(term) {
        fetch(`/pos/api/productos/buscar/?q=${encodeURIComponent(term)}&punto=${encodeURIComponent(PUNTO_ACTUAL)}`)
            .then(res => parseJsonResponse(res, false))
            .then(data => {
                const gridProductos = document.getElementById('grid-productos');
                gridProductos.replaceChildren();
                if (data.productos && data.productos.length > 0) {
                    const fragment = document.createDocumentFragment();
                    data.productos.forEach(p => {
                        fragment.appendChild(crearBotonProducto(p, p.clase, p.grupo));
                    });
                    gridProductos.appendChild(fragment);
                } else {
                    const emptyCol = document.createElement('div');
                    emptyCol.className = 'col-12 text-center text-muted mt-5';
                    emptyCol.textContent = `No se encontraron productos para "${term}".`;
                    gridProductos.appendChild(emptyCol);
                }
                cambiarNivel('productos', `Resultados para: "${term}"`);
            })
            .catch(err => {
                mostrarToast(err.message || 'No se pudo realizar la búsqueda.');
            });
    }

    function resetSearchView() {
        const searchInput = document.getElementById('input-buscar-producto');
        searchInput.value = '';
        searchInput.dispatchEvent(new Event('input'));
        searchInput.focus();
    }

    // --- NAVEGACIÓN CATÁLOGO CON CACHÉ EN MEMORIA (Map) ---
    function renderizarGrupos(punto, clase, nombreFamilia, grupos) {
        const gridGrupos = document.getElementById('grid-grupos');
        const fragment = document.createDocumentFragment();
        (grupos || []).forEach(g => {
            const col = document.createElement('div');
            col.className = 'col';
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'btn-pos btn-grupo w-100';
            btn.textContent = g.nombre == null ? '' : String(g.nombre);
            btn.addEventListener('click', () => {
                cargarProductos(punto, clase, String(g.grupo), String(g.nombre));
            });
            col.appendChild(btn);
            fragment.appendChild(col);
        });
        gridGrupos.replaceChildren(fragment);
        cambiarNivel('grupos', nombreFamilia);
    }

    function cargarGrupos(punto, clase, nombreFamilia) {
        claseActiva = clase;
        nombreFamiliaActiva = nombreFamilia;
        const cacheKey = `${punto}|${clase}`;

        if (cacheGrupos.has(cacheKey)) {
            renderizarGrupos(punto, clase, nombreFamilia, cacheGrupos.get(cacheKey));
            return;
        }

        fetch(`/pos/api/grupos/${encodeURIComponent(punto)}/${encodeURIComponent(clase)}/`)
            .then(response => parseJsonResponse(response, false))
            .then(data => {
                const grupos = data.grupos || [];
                cacheGrupos.set(cacheKey, grupos);
                renderizarGrupos(punto, clase, nombreFamilia, grupos);
            })
            .catch(err => {
                mostrarToast(err.message || 'No se pudieron cargar los grupos.');
            });
    }

    function renderizarProductos(clase, grupo, nombreGrupo, productos) {
        const gridProductos = document.getElementById('grid-productos');
        const fragment = document.createDocumentFragment();
        (productos || []).forEach(p => {
            fragment.appendChild(crearBotonProducto(p, clase, grupo));
        });
        gridProductos.replaceChildren(fragment);
        cambiarNivel('productos', `${nombreFamiliaActiva} > ${nombreGrupo}`);
    }

    function cargarProductos(punto, clase, grupo, nombreGrupo) {
        const cacheKey = `${punto}|${clase}|${grupo}`;

        if (cacheProductos.has(cacheKey)) {
            renderizarProductos(clase, grupo, nombreGrupo, cacheProductos.get(cacheKey));
            return;
        }

        fetch(`/pos/api/productos/${encodeURIComponent(punto)}/${encodeURIComponent(clase)}/${encodeURIComponent(grupo)}/`)
            .then(response => parseJsonResponse(response, false))
            .then(data => {
                const productos = data.productos || [];
                cacheProductos.set(cacheKey, productos);
                renderizarProductos(clase, grupo, nombreGrupo, productos);
            })
            .catch(err => {
                mostrarToast(err.message || 'No se pudieron cargar los productos.');
            });
    }

    function obtenerOpcionesMenuCacheadas(clase, grupo, codigo) {
        const cacheKey = `${clase}|${grupo}|${codigo}`;
        if (cacheOpcionesMenu.has(cacheKey)) {
            return Promise.resolve(cacheOpcionesMenu.get(cacheKey));
        }

        return fetch(`/pos/api/menu/opciones/${encodeURIComponent(clase)}/${encodeURIComponent(grupo)}/${encodeURIComponent(codigo)}/`)
            .then(res => parseJsonResponse(res, false))
            .then(data => {
                cacheOpcionesMenu.set(cacheKey, data);
                return data;
            });
    }

    function cambiarNivel(nuevoNivel, titulo) {
        nivelActual = nuevoNivel;
        document.getElementById('lbl-ruta-menu').innerText = titulo;
        document.getElementById('grid-familias').classList.add('d-none');
        document.getElementById('grid-grupos').classList.add('d-none');
        document.getElementById('grid-productos').classList.add('d-none');

        const btnVolver = document.getElementById('btn-volver-catalogo');
        if (nivelActual === 'familias') {
            btnVolver.classList.add('d-none');
            document.getElementById('grid-familias').classList.remove('d-none');
            document.getElementById('lbl-ruta-menu').innerText = 'FAMILIAS';
        } else if (nivelActual === 'grupos') {
            btnVolver.classList.remove('d-none');
            document.getElementById('grid-grupos').classList.remove('d-none');
        } else if (nivelActual === 'productos') {
            btnVolver.classList.remove('d-none');
            document.getElementById('grid-productos').classList.remove('d-none');
        }
    }

    function subirNivel() {
        const rutaMenu = document.getElementById('lbl-ruta-menu').innerText;
        if (nivelActual === 'productos') {
            if (rutaMenu.startsWith('Resultados para:')) {
                resetSearchView();
            } else {
                cambiarNivel('grupos', nombreFamiliaActiva);
            }
        } else if (nivelActual === 'grupos') {
            cambiarNivel('familias', 'FAMILIAS');
        }
    }

    function aplicarMultiplicador(cantidad) {
        const cantInt = parseInt(cantidad, 10);
        if (isNaN(cantInt) || cantInt < 1 || cantInt > 99) {
            mostrarToast('Ingrese una cantidad entre 1 y 99.', 'warning');
            return;
        }
        multiplicadorActivo = cantInt;
        document.getElementById('txt-multiplicador').textContent = String(multiplicadorActivo);
        const btnMult = document.getElementById('btn-multiplicador');
        if (multiplicadorActivo > 1) {
            btnMult.classList.remove('btn-outline-secondary');
            btnMult.classList.add('btn-warning');
        } else {
            btnMult.classList.remove('btn-warning');
            btnMult.classList.add('btn-outline-secondary');
        }
        if (modalMultiplicadorObj) {
            modalMultiplicadorObj.hide();
        }
    }

    function pedirMultiplicador() {
        valorMultiplicador = '';
        const displayMult = document.getElementById('displayMultiplicador');
        if (displayMult) displayMult.textContent = '';
        if (modalMultiplicadorObj) {
            modalMultiplicadorObj.show();
        }
    }

    function seleccionarAtajoMultiplicador(cantidad) {
        aplicarMultiplicador(cantidad);
    }

    function agregarNumeroMultiplicador(num) {
        if (valorMultiplicador === '' && num === '0') return;
        if (valorMultiplicador.length >= 2) return;
        valorMultiplicador += num;
        const displayMult = document.getElementById('displayMultiplicador');
        if (displayMult) displayMult.textContent = valorMultiplicador;
    }

    function borrarNumeroMultiplicador() {
        valorMultiplicador = valorMultiplicador.slice(0, -1);
        const displayMult = document.getElementById('displayMultiplicador');
        if (displayMult) displayMult.textContent = valorMultiplicador;
    }

    function confirmarMultiplicador() {
        if (valorMultiplicador === '') {
            mostrarToast('Ingrese una cantidad entre 1 y 99.', 'warning');
            return;
        }
        aplicarMultiplicador(valorMultiplicador);
    }

    // --- LÓGICA DE TICKET Y CUENTAS ---
    function dibujarTabsCuentas() {
        const contenedor = document.getElementById('tabs-cuentas');
        contenedor.replaceChildren();

        cuentasActivas.forEach(cta => {
            const isActive = (cta === cuentaVisible) ? 'btn-primary' : 'btn-outline-primary';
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
        btnAgregar.disabled = creandoCuenta;
        const iconPlus = document.createElement('i');
        iconPlus.className = 'fa-solid fa-plus';
        btnAgregar.appendChild(iconPlus);
        btnAgregar.addEventListener('click', () => crearCuentaExtra(btnAgregar));
        contenedor.appendChild(btnAgregar);
    }

    function cambiarCuentaVisible(numCuenta) {
        cuentaVisible = numCuenta;
        dibujarTabsCuentas();
        renderizarTicket();
    }

    function crearCuentaExtra(btnEl) {
        if (creandoCuenta) return;
        if (comanda.length === 0) {
            mostrarToast('Debe cargar al menos un producto en la cuenta actual antes de crear sub-cuentas.', 'warning');
            return;
        }
        creandoCuenta = true;
        if (btnEl) btnEl.disabled = true;

        fetch('/pos/api/ticket/cuenta_extra/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrftoken },
            body: JSON.stringify({ folio: FOLIO_ACTUAL })
        })
        .then(res => parseJsonResponse(res, true))
        .then(data => {
            const nuevaCuenta = String(data.nueva_cuenta);
            if (!cuentasActivas.includes(nuevaCuenta)) {
                cuentasActivas.push(nuevaCuenta);
            }
            cambiarCuentaVisible(nuevaCuenta);
        })
        .catch(err => {
            mostrarToast(err.message || 'No se pudo crear la sub-cuenta.');
        })
        .finally(() => {
            creandoCuenta = false;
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

        comanda.forEach((item, index) => {
            if (item.cuenta !== cuentaVisible) return;

            totalCuentaActiva += (item.precio * item.cantidad);
            const subtotalLinea = item.precio * item.cantidad;

            const esPadreMenu = (item.menu === '1' && !item.es_hijo);
            let mostrarBotonMas = false;

            if (esPadreMenu && item.total_categorias > 0) {
                const opcionesRequeridas = item.cantidad * item.total_categorias;
                let opcionesActuales = 0;

                comanda.forEach(hijo => {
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

                    if (cuentasActivas.length > 1) {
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
                                () => completarMenuExistente(index)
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
                            () => completarMenuExistente(index)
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
        const item = comanda[index];
        document.getElementById('mover-item-index').value = index;
        document.getElementById('lbl-producto-mover').textContent = item.nombre;

        const btnContainer = document.getElementById('btn-container-mover');
        btnContainer.replaceChildren();

        cuentasActivas.forEach(cta => {
            if (cta !== item.cuenta) {
                const btn = document.createElement('button');
                btn.type = 'button';
                btn.className = 'btn btn-outline-info fw-bold py-2';
                btn.textContent = `A Cuenta ${cta}`;
                btn.addEventListener('click', () => confirmarMover(cta));
                btnContainer.appendChild(btn);
            }
        });
        modalMoverObj.show();
    }

    function confirmarMover(cuentaDestino) {
        if (moviendoProducto) return;
        const index = document.getElementById('mover-item-index').value;
        const itemPadre = comanda[index];
        if (!itemPadre || !itemPadre.indice) {
            mostrarToast('No se encontró el identificador del producto para moverlo.');
            return;
        }
        const indiceGrupo = String(itemPadre.indice);
        const botones = document.querySelectorAll('#btn-container-mover button');

        moviendoProducto = true;
        botones.forEach(b => b.disabled = true);

        fetch('/pos/api/ticket/mover/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrftoken },
            body: JSON.stringify({
                folio: FOLIO_ACTUAL,
                indice: indiceGrupo,
                cuenta_destino: cuentaDestino
            })
        })
        .then(res => parseJsonResponse(res, true))
        .then(() => {
            comanda.forEach(item => {
                if (item.indice && String(item.indice) === indiceGrupo) {
                    item.cuenta = cuentaDestino;
                }
            });
            modalMoverObj.hide();
            renderizarTicket();
        })
        .catch(err => {
            mostrarToast(err.message || 'No se pudo mover el producto.');
        })
        .finally(() => {
            moviendoProducto = false;
            botones.forEach(b => b.disabled = false);
        });
    }

    function borrarDelTicket(index, btnEl) {
        const itemSeleccionado = comanda[index];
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
                ? comanda.filter(item =>
                    (itemSeleccionado.indice && item.indice && String(item.indice) === String(itemSeleccionado.indice)) ||
                    (itemSeleccionado.frontend_group_id && item.frontend_group_id === itemSeleccionado.frontend_group_id)
                )
                : [itemSeleccionado];

            payload = itemSeleccionado.indice
                ? { folio: FOLIO_ACTUAL, indice_menu: itemSeleccionado.indice }
                : {
                    folio: FOLIO_ACTUAL,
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
                folio: FOLIO_ACTUAL,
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
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrftoken },
            body: JSON.stringify(payload)
        })
        .then(res => parseJsonResponse(res, true))
        .then(() => {
            const setParaBorrar = new Set(itemsParaBorrar);
            comanda = comanda.filter(item => !setParaBorrar.has(item));
            renderizarTicket();
        })
        .catch(err => {
            mostrarToast(err.message || 'No se pudo eliminar el producto.');
            if (btnEl) btnEl.disabled = false;
        });
    }

    // --- FLUJO DE AGREGAR AL TICKET ---
    function agregarAlTicket(codigo, nombre, precio, clase, grupo, es_menu = false) {
        const cantAUsar = multiplicadorActivo;
        multiplicadorActivo = 1;
        document.getElementById('txt-multiplicador').textContent = '1';
        const btnMult = document.getElementById('btn-multiplicador');
        btnMult.classList.remove('btn-warning');
        btnMult.classList.add('btn-outline-secondary');

        productoPendiente = { codigo, nombre, precio, clase, grupo, cantidad: cantAUsar, es_menu };

        if (es_menu) {
            obtenerOpcionesMenuCacheadas(clase, grupo, codigo)
                .then(data => {
                    if (data.sin_opciones || Object.keys(data.opciones || {}).length === 0) {
                        consultarYProcesarVariedades();
                    } else {
                        abrirModalArmarMenu(productoPendiente, data.opciones);
                    }
                })
                .catch(() => consultarYProcesarVariedades());
        } else {
            consultarYProcesarVariedades();
        }
    }

    function consultarYProcesarVariedades() {
        if (!productoPendiente) return;
        const { clase, grupo, codigo, nombre } = productoPendiente;
        const cacheKey = `${clase}|${grupo}|${codigo}`;

        if (cacheVariedades.has(cacheKey)) {
            const variedades = cacheVariedades.get(cacheKey);
            if (variedades && variedades.length > 0) {
                abrirModalVariedades(nombre, variedades);
            } else {
                procesarAgregadoTicket('');
            }
            return;
        }

        fetch(`/pos/api/variedades/${encodeURIComponent(clase)}/${encodeURIComponent(grupo)}/${encodeURIComponent(codigo)}/`)
            .then(res => parseJsonResponse(res, false))
            .then(data => {
                const variedades = data.variedades || [];
                cacheVariedades.set(cacheKey, variedades);
                if (variedades.length > 0) {
                    abrirModalVariedades(nombre, variedades);
                } else {
                    procesarAgregadoTicket('');
                }
            })
            .catch(err => {
                productoPendiente = null;
                mostrarToast(err.message || 'No se pudieron consultar las opciones del producto.');
            });
    }

    function cancelarVariedad() {
        productoPendiente = null;
    }

    function abrirModalVariedades(nombreProducto, variedades) {
        document.getElementById('lbl-producto-variedad').textContent = nombreProducto;
        const grid = document.getElementById('grid-variedades');
        grid.replaceChildren();

        variedades.forEach(v => {
            const col = document.createElement('div');
            col.className = 'col-6';
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'btn btn-outline-primary w-100 py-3 fw-bold fs-6';
            btn.textContent = String(v);
            btn.addEventListener('click', () => confirmarVariedad(String(v)));
            col.appendChild(btn);
            grid.appendChild(col);
        });

        const colSin = document.createElement('div');
        colSin.className = 'col-12 mt-3';
        const btnSin = document.createElement('button');
        btnSin.type = 'button';
        btnSin.className = 'btn btn-light w-100 py-3 fw-bold text-secondary';
        btnSin.textContent = 'Sin variedad predefinida';
        btnSin.addEventListener('click', () => confirmarVariedad(''));
        colSin.appendChild(btnSin);
        grid.appendChild(colSin);

        modalVariedadesObj.show();
    }

    function confirmarVariedad(variedad) {
        modalVariedadesObj.hide();
        procesarAgregadoTicket(variedad);
    }

    function procesarAgregadoTicket(nota) {
        if (!productoPendiente) return;

        const itemPendiente = { ...productoPendiente };
        const cuentaDestino = cuentaVisible;
        productoPendiente = null;

        fetch('/pos/api/ticket/agregar/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrftoken },
            body: JSON.stringify({
                folio: FOLIO_ACTUAL,
                punto: PUNTO_ACTUAL,
                clase: itemPendiente.clase,
                grupo: itemPendiente.grupo,
                producto: itemPendiente.codigo,
                precio: itemPendiente.precio,
                cantidad: itemPendiente.cantidad,
                cuenta: cuentaDestino,
                nota: nota
            })
        })
        .then(res => parseJsonResponse(res, true))
        .then(data => {
            const indiceReal = data.indice != null ? String(data.indice) : null;
            const subindiceReal = data.subindice != null ? String(data.subindice) : null;

            let itemExistente = null;
            if (data.agrupado && subindiceReal) {
                itemExistente = comanda.find(item => item.subindice === subindiceReal);
            }
            if (!itemExistente && data.agrupado) {
                itemExistente = comanda.find(item =>
                    item.codigo === itemPendiente.codigo &&
                    item.clase === itemPendiente.clase &&
                    item.grupo === itemPendiente.grupo &&
                    item.estado === 'nuevo' &&
                    item.nota === nota &&
                    item.cuenta === cuentaDestino &&
                    item.menu === '0'
                );
            }

            if (itemExistente) {
                itemExistente.cantidad += itemPendiente.cantidad;
                if (indiceReal) itemExistente.indice = indiceReal;
                if (subindiceReal) itemExistente.subindice = subindiceReal;
            } else {
                comanda.push({
                    codigo: itemPendiente.codigo,
                    nombre: itemPendiente.nombre,
                    precio: parseFloat(itemPendiente.precio),
                    cantidad: itemPendiente.cantidad,
                    clase: itemPendiente.clase,
                    grupo: itemPendiente.grupo,
                    estado: 'nuevo',
                    nota: nota,
                    cuenta: cuentaDestino,
                    indice: indiceReal,
                    subindice: subindiceReal,
                    menu: '0',
                    es_hijo: false,
                    total_categorias: 0,
                    frontend_group_id: null
                });
            }
            renderizarTicket();
        })
        .catch(err => {
            mostrarToast(err.message || 'No se pudo agregar el producto al ticket.');
        });
    }

    // --- NOTAS Y CUBIERTOS ---
    function abrirNota(index) {
        document.getElementById('nota-item-index').value = index;
        document.getElementById('txt-nota').value = comanda[index].nota;
        modalNotaObj.show();
        setTimeout(() => document.getElementById('txt-nota').focus(), 500);
    }

    function guardarNota() {
        if (guardandoNota) return;
        const index = document.getElementById('nota-item-index').value;
        const item = comanda[index];
        if (!item) return;

        const notaAntigua = item.nota;
        const notaNueva = document.getElementById('txt-nota').value.toUpperCase();
        const btnGuardar = document.getElementById('btn-guardar-nota');

        guardandoNota = true;
        if (btnGuardar) btnGuardar.disabled = true;

        fetch('/pos/api/ticket/nota/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrftoken },
            body: JSON.stringify({
                folio: FOLIO_ACTUAL,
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
            modalNotaObj.hide();
            renderizarTicket();
        })
        .catch(err => {
            mostrarToast(err.message || 'No se pudo guardar la nota.');
        })
        .finally(() => {
            guardandoNota = false;
            if (btnGuardar) btnGuardar.disabled = false;
        });
    }

    function abrirModalCubiertos() {
        valorCubiertos = '';
        document.getElementById('displayCubiertos').textContent = '';
        modalCubiertosObj.show();
    }

    function agregarNumeroCubierto(num) {
        if (valorCubiertos === '' && num === '0') return;
        if (valorCubiertos.length >= 3) return;
        valorCubiertos += num;
        document.getElementById('displayCubiertos').textContent = valorCubiertos;
    }

    function borrarNumeroCubierto() {
        valorCubiertos = valorCubiertos.slice(0, -1);
        document.getElementById('displayCubiertos').textContent = valorCubiertos;
    }

    function confirmarCubiertos() {
        if (actualizandoCubiertos) return;
        if (valorCubiertos === '' || parseInt(valorCubiertos, 10) === 0) {
            mostrarToast('Debe ingresar al menos 1 cubierto.', 'warning');
            return;
        }
        const nuevaCantidad = parseInt(valorCubiertos, 10);
        const btnAceptar = document.getElementById('btn-aceptar-cubiertos');

        actualizandoCubiertos = true;
        if (btnAceptar) btnAceptar.disabled = true;

        fetch('/pos/api/ticket/cubiertos/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrftoken },
            body: JSON.stringify({ folio: FOLIO_ACTUAL, cubiertos: nuevaCantidad })
        })
        .then(res => parseJsonResponse(res, true))
        .then(() => {
            document.getElementById('lbl-cubiertos').textContent = nuevaCantidad;
            modalCubiertosObj.hide();
        })
        .catch(err => {
            mostrarToast(err.message || 'No se pudieron actualizar los cubiertos.');
        })
        .finally(() => {
            actualizandoCubiertos = false;
            if (btnAceptar) btnAceptar.disabled = false;
        });
    }

    // --- LÓGICA DE MENÚS ARMABLES ---
    function completarMenuExistente(index) {
        menuPadreEditando = comanda[index];

        if (!menuPadreEditando || !menuPadreEditando.subindice) {
            mostrarToast("Para agregar más opciones a un menú recién ingresado, por favor presione 'Confirmar' primero.", 'warning');
            menuPadreEditando = null;
            return;
        }

        const { clase, codigo, grupo } = menuPadreEditando;

        obtenerOpcionesMenuCacheadas(clase, grupo, codigo)
            .then(data => {
                if (data.sin_opciones) {
                    mostrarToast('Este menú no tiene opciones configurables.', 'warning');
                    menuPadreEditando = null;
                } else {
                    abrirModalArmarMenu(menuPadreEditando, data.opciones);
                }
            })
            .catch(err => {
                menuPadreEditando = null;
                mostrarToast(err.message || 'No se pudieron cargar las opciones del menú.');
            });
    }

    function abrirModalArmarMenu(menuPadre, opciones) {
        const esEdicion = !!menuPadreEditando;

        menuArmablePendiente = {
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

            menuArmablePendiente.selecciones[categoria] = {};

            let cantidadYaIngresada = 0;
            if (esEdicion) {
                const hijos = comanda.filter(item => {
                    if (!item.es_hijo) return false;
                    if (menuPadreEditando.subindice && String(item.indice) === String(menuPadreEditando.subindice)) return true;
                    if (menuPadreEditando.frontend_group_id && item.frontend_group_id === menuPadreEditando.frontend_group_id) return true;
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
                    menuArmablePendiente.selecciones[categoria][opcionId] = 0;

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
        modalArmarMenuObj.show();
    }

    function sumarOpcionMenu(categoria, opcionId, cantidadMaximaCategoria) {
        const seleccionesCategoria = menuArmablePendiente.selecciones[categoria];
        const totalActual = Object.values(seleccionesCategoria).reduce((sum, val) => sum + val, 0);

        if (totalActual < cantidadMaximaCategoria) {
            seleccionesCategoria[opcionId]++;
            actualizarUIOpcion(categoria, opcionId, cantidadMaximaCategoria);
        }
    }

    function restarOpcionMenu(categoria, opcionId) {
        const seleccionesCategoria = menuArmablePendiente.selecciones[categoria];
        if (seleccionesCategoria[opcionId] > 0) {
            seleccionesCategoria[opcionId]--;

            const categoriaId = categoria.replace(/\s+/g, '-');
            const contadorBadge = document.getElementById(`contador-cat-${categoriaId}`);
            const cantidadMaximaCategoria = contadorBadge ? parseInt(contadorBadge.textContent.split('/')[1].trim(), 10) : 0;
            actualizarUIOpcion(categoria, opcionId, cantidadMaximaCategoria);
        }
    }

    function actualizarUIOpcion(categoria, opcionId, cantidadMaximaCategoria) {
        const seleccionesCategoria = menuArmablePendiente.selecciones[categoria];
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
        if (!menuArmablePendiente) return;
        let totalSeleccionado = 0;
        for (const categoria in menuArmablePendiente.selecciones) {
            totalSeleccionado += Object.values(menuArmablePendiente.selecciones[categoria]).reduce((sum, val) => sum + val, 0);
        }
        document.getElementById('btn-confirmar-menu-armable').disabled = (totalSeleccionado === 0);
    }

    function confirmarMenuArmable() {
        if (!menuArmablePendiente || confirmandoMenu) return;
        const { productoPadre, selecciones, opcionesDisponibles } = menuArmablePendiente;
        const esEdicion = !!menuPadreEditando;
        const btnConfirmar = document.getElementById('btn-confirmar-menu-armable');
        const frontendGroupId = esEdicion ? menuPadreEditando.frontend_group_id : Date.now();
        const cuentaDestino = esEdicion ? menuPadreEditando.cuenta : cuentaVisible;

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
                            indice: esEdicion ? String(menuPadreEditando.subindice) : null,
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
                modalArmarMenuObj.hide();
                return;
            }

            const payload = {
                folio: FOLIO_ACTUAL,
                punto: PUNTO_ACTUAL,
                cuenta: menuPadreEditando.cuenta,
                indice_padre: menuPadreEditando.subindice,
                opciones: opcionesNuevas.map(h => ({
                    producto: h.codigo, clase: h.clase, grupo: h.grupo,
                    cantidad: h.cantidad, nota: h.nota
                }))
            };

            confirmandoMenu = true;
            btnConfirmar.disabled = true;

            fetch('/pos/api/ticket/agregar_opciones_menu/', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrftoken },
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
                comanda.push(...opcionesNuevas);
                modalArmarMenuObj.hide();
                menuArmablePendiente = null;
                menuPadreEditando = null;
                productoPendiente = null;
                renderizarTicket();
            })
            .catch(err => {
                mostrarToast(err.message || 'No se pudieron agregar las opciones del menú.');
            })
            .finally(() => {
                confirmandoMenu = false;
                if (menuArmablePendiente) validarSeleccionMenuCompleta();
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
                folio: FOLIO_ACTUAL,
                punto: PUNTO_ACTUAL,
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

            confirmandoMenu = true;
            btnConfirmar.disabled = true;

            fetch('/pos/api/ticket/agregar/', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrftoken },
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
                comanda.push(itemPadre, ...opcionesNuevas);
                modalArmarMenuObj.hide();
                menuArmablePendiente = null;
                menuPadreEditando = null;
                productoPendiente = null;
                renderizarTicket();
            })
            .catch(err => {
                mostrarToast(err.message || 'No se pudo guardar el menú armado.');
            })
            .finally(() => {
                confirmandoMenu = false;
                if (menuArmablePendiente) validarSeleccionMenuCompleta();
            });
        }
    }

    // --- CIERRE ---
    function accionarCierre() {
        if (comandandoEnCurso) return;
        const itemsNuevos = comanda.filter(i => i.estado === 'nuevo');
        if (itemsNuevos.length === 0) {
            window.location.href = URL_SELECCION_MESAS;
            return;
        }

        const btnConfirmar = document.getElementById('btn-confirmar-comanda');
        const btnRegresar = document.getElementById('btn-regresar-comanda');
        const contenidoOriginal = Array.from(btnConfirmar.childNodes).map(n => n.cloneNode(true));

        comandandoEnCurso = true;
        btnConfirmar.disabled = true;
        btnRegresar.disabled = true;

        const spinner = document.createElement('span');
        spinner.className = 'spinner-border spinner-border-sm me-2';
        spinner.setAttribute('role', 'status');
        spinner.setAttribute('aria-hidden', 'true');
        btnConfirmar.replaceChildren(spinner, document.createTextNode('Enviando...'));

        fetch('/pos/api/ticket/comandar/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrftoken },
            body: JSON.stringify({ folio: FOLIO_ACTUAL })
        })
        .then(res => parseJsonResponse(res, true))
        .then(() => {
            window.location.href = URL_SELECCION_MESAS;
        })
        .catch(err => {
            comandandoEnCurso = false;
            btnConfirmar.disabled = false;
            btnRegresar.disabled = false;
            btnConfirmar.replaceChildren(...contenidoOriginal);
            mostrarToast(err.message || 'No se pudo enviar la comanda. Intente nuevamente.');
        });
    }

    // Exponer acciones de botones estáticos del HTML
    window.abrirModalCubiertos = abrirModalCubiertos;
    window.accionarCierre = accionarCierre;
    window.subirNivel = subirNivel;
    window.pedirMultiplicador = pedirMultiplicador;
    window.seleccionarAtajoMultiplicador = seleccionarAtajoMultiplicador;
    window.agregarNumeroMultiplicador = agregarNumeroMultiplicador;
    window.borrarNumeroMultiplicador = borrarNumeroMultiplicador;
    window.confirmarMultiplicador = confirmarMultiplicador;
    window.cancelarVariedad = cancelarVariedad;
    window.guardarNota = guardarNota;
    window.agregarNumeroCubierto = agregarNumeroCubierto;
    window.borrarNumeroCubierto = borrarNumeroCubierto;
    window.confirmarCubiertos = confirmarCubiertos;
})();
