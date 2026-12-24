(function () {
    'use strict';

    window.MerquenPOS = window.MerquenPOS || {};

    const appEl = document.getElementById('comanda-app');
    const folio = appEl ? (appEl.dataset.folio || '') : '';
    const punto = appEl ? (appEl.dataset.punto || '') : '';
    const urlSeleccionMesas = appEl ? (appEl.dataset.urlSeleccionMesas || '/pos/mesas/') : '/pos/mesas/';
    const csrftoken = window.MerquenPOS.getCookie('csrftoken');

    const consumosBD = JSON.parse(document.getElementById('consumos-data').textContent);
    const cuentasActivas = JSON.parse(document.getElementById('cuentas-data').textContent);
    const cuentaVisible = cuentasActivas[0] || '1';

    const comandaInicial = consumosBD.map(item => {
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

    window.MerquenPOS.comanda = {
        config: {
            folio: folio,
            punto: punto,
            urlSeleccionMesas: urlSeleccionMesas,
            csrftoken: csrftoken
        },
        // Cachés en memoria (Map) para navegación instantánea de catálogo durante la sesión de la pantalla
        caches: {
            grupos: new Map(),
            productos: new Map(),
            variedades: new Map(),
            opcionesMenu: new Map()
        },
        state: {
            comanda: comandaInicial,
            cuentasActivas: cuentasActivas,
            cuentaVisible: cuentaVisible,
            nivelActual: 'familias',
            claseActiva: '',
            nombreFamiliaActiva: '',
            multiplicadorActivo: 1,
            comandandoEnCurso: false,
            confirmandoMenu: false,
            creandoCuenta: false,
            actualizandoCubiertos: false,
            guardandoNota: false,
            moviendoProducto: false,
            valorCubiertos: '',
            valorMultiplicador: '',
            menuPadreEditando: null,
            productoPendiente: null,
            menuArmablePendiente: null,
            searchTimeout: null
        },
        modals: {
            nota: null,
            cubiertos: null,
            mover: null,
            variedades: null,
            armarMenu: null,
            multiplicador: null
        },
        mostrarToast: function (mensaje, tipo = 'danger') {
            return window.MerquenPOS.mostrarToast(mensaje, tipo, 'toast-container-comanda');
        },
        parseJsonResponse: window.MerquenPOS.parseJsonResponse
    };
})();
