(function (root) {
    'use strict';

    function getMetaCsrfToken() {
        if (typeof document === 'undefined') return '';
        return document.querySelector('meta[name="csrf-token"]')?.getAttribute('content') || '';
    }

    function csrfFetch(url, options = {}) {
        const method = (options.method || 'GET').toUpperCase();
        if (['POST', 'PUT', 'PATCH', 'DELETE'].includes(method)) {
            const headers = new Headers(options.headers || {});
            const token = getMetaCsrfToken();
            if (token) {
                headers.set('X-CSRF-Token', token);
            }
            options = { ...options, headers };
        }
        return fetch(url, options);
    }

    root.getMetaCsrfToken = getMetaCsrfToken;
    root.csrfFetch = csrfFetch;
})(typeof window !== 'undefined' ? window : globalThis);

