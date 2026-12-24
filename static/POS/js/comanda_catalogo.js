(function () {
    'use strict';

    const ctx = window.MerquenPOS.comanda;
    const { config, caches, state, modals, mostrarToast, parseJsonResponse } = ctx;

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

    // --- LÓGICA DE BÚSQUEDA ---
    function handleSearchInput(event) {
        clearTimeout(state.searchTimeout);
        const inputEl = event && event.target ? event.target : document.getElementById('input-buscar-producto');
        const searchTerm = inputEl ? inputEl.value.trim() : '';
        const clearBtn = document.getElementById('btn-limpiar-busqueda');

        clearBtn.style.display = searchTerm.length > 0 ? 'block' : 'none';

        if (searchTerm.length >= 2) {
            state.searchTimeout = setTimeout(() => performSearch(searchTerm), 300);
        } else {
            if (document.getElementById('lbl-ruta-menu').innerText.startsWith('Resultados para:')) {
                cambiarNivel('familias', 'FAMILIAS');
            }
        }
    }

    function performSearch(term) {
        fetch(`/pos/api/productos/buscar/?q=${encodeURIComponent(term)}&punto=${encodeURIComponent(config.punto)}`)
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
        state.claseActiva = clase;
        state.nombreFamiliaActiva = nombreFamilia;
        const cacheKey = `${punto}|${clase}`;

        if (caches.grupos.has(cacheKey)) {
            renderizarGrupos(punto, clase, nombreFamilia, caches.grupos.get(cacheKey));
            return;
        }

        fetch(`/pos/api/grupos/${encodeURIComponent(punto)}/${encodeURIComponent(clase)}/`)
            .then(response => parseJsonResponse(response, false))
            .then(data => {
                const grupos = data.grupos || [];
                caches.grupos.set(cacheKey, grupos);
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
        cambiarNivel('productos', `${state.nombreFamiliaActiva} > ${nombreGrupo}`);
    }

    function cargarProductos(punto, clase, grupo, nombreGrupo) {
        const cacheKey = `${punto}|${clase}|${grupo}`;

        if (caches.productos.has(cacheKey)) {
            renderizarProductos(clase, grupo, nombreGrupo, caches.productos.get(cacheKey));
            return;
        }

        fetch(`/pos/api/productos/${encodeURIComponent(punto)}/${encodeURIComponent(clase)}/${encodeURIComponent(grupo)}/`)
            .then(response => parseJsonResponse(response, false))
            .then(data => {
                const productos = data.productos || [];
                caches.productos.set(cacheKey, productos);
                renderizarProductos(clase, grupo, nombreGrupo, productos);
            })
            .catch(err => {
                mostrarToast(err.message || 'No se pudieron cargar los productos.');
            });
    }

    function cambiarNivel(nuevoNivel, titulo) {
        state.nivelActual = nuevoNivel;
        document.getElementById('lbl-ruta-menu').innerText = titulo;
        document.getElementById('grid-familias').classList.add('d-none');
        document.getElementById('grid-grupos').classList.add('d-none');
        document.getElementById('grid-productos').classList.add('d-none');

        const btnVolver = document.getElementById('btn-volver-catalogo');
        if (state.nivelActual === 'familias') {
            btnVolver.classList.add('d-none');
            document.getElementById('grid-familias').classList.remove('d-none');
            document.getElementById('lbl-ruta-menu').innerText = 'FAMILIAS';
        } else if (state.nivelActual === 'grupos') {
            btnVolver.classList.remove('d-none');
            document.getElementById('grid-grupos').classList.remove('d-none');
        } else if (state.nivelActual === 'productos') {
            btnVolver.classList.remove('d-none');
            document.getElementById('grid-productos').classList.remove('d-none');
        }
    }

    function subirNivel() {
        const rutaMenu = document.getElementById('lbl-ruta-menu').innerText;
        if (state.nivelActual === 'productos') {
            if (rutaMenu.startsWith('Resultados para:')) {
                resetSearchView();
            } else {
                cambiarNivel('grupos', state.nombreFamiliaActiva);
            }
        } else if (state.nivelActual === 'grupos') {
            cambiarNivel('familias', 'FAMILIAS');
        }
    }

    // --- MULTIPLICADOR TÁCTIL ---
    function aplicarMultiplicador(cantidad) {
        const cantInt = parseInt(cantidad, 10);
        if (isNaN(cantInt) || cantInt < 1 || cantInt > 99) {
            mostrarToast('Ingrese una cantidad entre 1 y 99.', 'warning');
            return;
        }
        state.multiplicadorActivo = cantInt;
        document.getElementById('txt-multiplicador').textContent = String(state.multiplicadorActivo);
        const btnMult = document.getElementById('btn-multiplicador');
        if (state.multiplicadorActivo > 1) {
            btnMult.classList.remove('btn-outline-secondary');
            btnMult.classList.add('btn-warning');
        } else {
            btnMult.classList.remove('btn-warning');
            btnMult.classList.add('btn-outline-secondary');
        }
        if (modals.multiplicador) {
            modals.multiplicador.hide();
        }
    }

    function pedirMultiplicador() {
        state.valorMultiplicador = '';
        const displayMult = document.getElementById('displayMultiplicador');
        if (displayMult) displayMult.textContent = '';
        if (modals.multiplicador) {
            modals.multiplicador.show();
        }
    }

    function seleccionarAtajoMultiplicador(cantidad) {
        aplicarMultiplicador(cantidad);
    }

    function agregarNumeroMultiplicador(num) {
        if (state.valorMultiplicador === '' && num === '0') return;
        if (state.valorMultiplicador.length >= 2) return;
        state.valorMultiplicador += num;
        const displayMult = document.getElementById('displayMultiplicador');
        if (displayMult) displayMult.textContent = state.valorMultiplicador;
    }

    function borrarNumeroMultiplicador() {
        state.valorMultiplicador = state.valorMultiplicador.slice(0, -1);
        const displayMult = document.getElementById('displayMultiplicador');
        if (displayMult) displayMult.textContent = state.valorMultiplicador;
    }

    function confirmarMultiplicador() {
        if (state.valorMultiplicador === '') {
            mostrarToast('Ingrese una cantidad entre 1 y 99.', 'warning');
            return;
        }
        aplicarMultiplicador(state.valorMultiplicador);
    }

    // --- FLUJO DE AGREGAR AL TICKET Y VARIEDADES ---
    function agregarAlTicket(codigo, nombre, precio, clase, grupo, es_menu = false) {
        const cantAUsar = state.multiplicadorActivo;
        state.multiplicadorActivo = 1;
        document.getElementById('txt-multiplicador').textContent = '1';
        const btnMult = document.getElementById('btn-multiplicador');
        btnMult.classList.remove('btn-warning');
        btnMult.classList.add('btn-outline-secondary');

        state.productoPendiente = { codigo, nombre, precio, clase, grupo, cantidad: cantAUsar, es_menu };

        if (es_menu) {
            ctx.obtenerOpcionesMenuCacheadas(clase, grupo, codigo)
                .then(data => {
                    if (data.sin_opciones || Object.keys(data.opciones || {}).length === 0) {
                        consultarYProcesarVariedades();
                    } else {
                        ctx.abrirModalArmarMenu(state.productoPendiente, data.opciones);
                    }
                })
                .catch(() => consultarYProcesarVariedades());
        } else {
            consultarYProcesarVariedades();
        }
    }

    function consultarYProcesarVariedades() {
        if (!state.productoPendiente) return;
        const { clase, grupo, codigo, nombre } = state.productoPendiente;
        const cacheKey = `${clase}|${grupo}|${codigo}`;

        if (caches.variedades.has(cacheKey)) {
            const variedades = caches.variedades.get(cacheKey);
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
                caches.variedades.set(cacheKey, variedades);
                if (variedades.length > 0) {
                    abrirModalVariedades(nombre, variedades);
                } else {
                    procesarAgregadoTicket('');
                }
            })
            .catch(err => {
                state.productoPendiente = null;
                mostrarToast(err.message || 'No se pudieron consultar las opciones del producto.');
            });
    }

    function cancelarVariedad() {
        state.productoPendiente = null;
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

        modals.variedades.show();
    }

    function confirmarVariedad(variedad) {
        modals.variedades.hide();
        procesarAgregadoTicket(variedad);
    }

    function procesarAgregadoTicket(nota) {
        if (!state.productoPendiente) return;

        const itemPendiente = { ...state.productoPendiente };
        const cuentaDestino = state.cuentaVisible;
        state.productoPendiente = null;

        fetch('/pos/api/ticket/agregar/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': config.csrftoken },
            body: JSON.stringify({
                folio: config.folio,
                punto: config.punto,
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
                itemExistente = state.comanda.find(item => item.subindice === subindiceReal);
            }
            if (!itemExistente && data.agrupado) {
                itemExistente = state.comanda.find(item =>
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
                state.comanda.push({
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
            ctx.renderizarTicket();
        })
        .catch(err => {
            mostrarToast(err.message || 'No se pudo agregar el producto al ticket.');
        });
    }

    ctx.cargarGrupos = cargarGrupos;
    ctx.handleSearchInput = handleSearchInput;
    ctx.resetSearchView = resetSearchView;
    ctx.agregarAlTicket = agregarAlTicket;
    ctx.consultarYProcesarVariedades = consultarYProcesarVariedades;

    window.subirNivel = subirNivel;
    window.pedirMultiplicador = pedirMultiplicador;
    window.seleccionarAtajoMultiplicador = seleccionarAtajoMultiplicador;
    window.agregarNumeroMultiplicador = agregarNumeroMultiplicador;
    window.borrarNumeroMultiplicador = borrarNumeroMultiplicador;
    window.confirmarMultiplicador = confirmarMultiplicador;
    window.cancelarVariedad = cancelarVariedad;
})();
