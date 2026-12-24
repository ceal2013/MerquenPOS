(function () {
    'use strict';

    window.MerquenPOS = window.MerquenPOS || {};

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

    function mostrarToast(mensaje, tipo = 'danger', containerId = null, delay = 3500) {
        const container = containerId
            ? document.getElementById(containerId)
            : (document.getElementById('toast-container-comanda') || document.getElementById('toast-container-mesas'));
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

        const toast = new bootstrap.Toast(toastEl, { delay: delay });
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

    window.MerquenPOS.getCookie = getCookie;
    window.MerquenPOS.mostrarToast = mostrarToast;
    window.MerquenPOS.parseJsonResponse = parseJsonResponse;
})();
