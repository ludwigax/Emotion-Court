/**
 * DOM utility functions.
 */

/**
 * Escape HTML special characters to prevent XSS.
 * @param {string} text - Text to escape
 * @returns {string} Escaped HTML string
 */
export function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

/**
 * Get URL query parameter value.
 * @param {string} param - Parameter name
 * @returns {string|null} Parameter value or null
 */
export function getUrlParam(param) {
    const urlParams = new URLSearchParams(window.location.search);
    return urlParams.get(param);
}

/**
 * Extract connect hash from a share link.
 * @param {string} link - Share link URL
 * @returns {string|null} Connect hash or null
 */
export function extractConnectHashFromLink(link) {
    try {
        const u = new URL(link, window.location.origin);
        const v = u.searchParams.get('connect');
        return v || null;
    } catch {
        return null;
    }
}

/**
 * Copy text to clipboard.
 * @param {string} text - Text to copy
 * @returns {Promise<void>}
 */
export function copyToClipboard(text) {
    return navigator.clipboard.writeText(text);
}
