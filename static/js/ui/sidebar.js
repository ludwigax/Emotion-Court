/**
 * Sidebar UI module.
 */

import State from '../state.js';
import { escapeHtml } from '../utils/dom.js';

/**
 * Generate court title from red and blue names.
 * @param {Object} c - Conversation object
 * @returns {string} Title like "XX 与 XX的争端"
 */
function getCourtTitle(c) {
    const redName = c.red_name || '红方';
    const blueName = c.blue_name || '蓝方';
    return `${redName} 与 ${blueName}的争端`;
}

/**
 * Render the session list in the sidebar.
 */
export function renderSessionList() {
    const container = document.getElementById('sessionList');
    if (!container) return;

    const conversations = State.conversations;
    const currentId = State.currentConversationId;

    // Separate open and closed cases
    const openCases = [];
    const closedCases = [];

    conversations.forEach(c => {
        if (c.id === 'all' || c.kind !== 'dm') {
            openCases.push(c);
        } else if (c.status && c.status !== 'open') {
            closedCases.push(c);
        } else {
            openCases.push(c);
        }
    });

    let html = '';

    // Render open cases
    const list = openCases.length ? openCases : [{ id: 'all', kind: 'public', title: '公共大厅' }];

    list.forEach(c => {
        const isActive = currentId === c.id;
        if (c.id === 'all') {
            html += `
                <div class="user-item all-chat ${isActive ? 'active' : ''}" data-conversation-id="all">
                    <div class="user-avatar">All</div>
                    <div class="user-name">公共大厅</div>
                </div>
            `;
            return;
        }
        const title = c.kind === 'dm' ? getCourtTitle(c) : (c.title || '私聊');
        const initial = (c.red_name || c.title || '?').charAt(0).toUpperCase();
        html += `
            <div class="user-item ${isActive ? 'active' : ''}" data-conversation-id="${c.id}">
                <div class="user-avatar">${escapeHtml(initial)}</div>
                <div class="user-name">${escapeHtml(title)}</div>
            </div>
        `;
    });

    // Render closed cases section
    if (closedCases.length > 0) {
        const expanded = State.closedCasesExpanded;
        html += `
            <div class="closed-cases-section">
                <div class="closed-cases-header" data-action="toggle-closed">
                    <span class="toggle-icon">${expanded ? '▼' : '▶'}</span>
                    <span>已结案 (${closedCases.length})</span>
                </div>
                <div class="closed-cases-list" style="display: ${expanded ? 'block' : 'none'}">
        `;

        closedCases.forEach(c => {
            const isActive = currentId === c.id;
            const title = getCourtTitle(c) + '（结案）';
            const initial = (c.red_name || c.title || '?').charAt(0).toUpperCase();
            html += `
                <div class="user-item closed-case ${isActive ? 'active' : ''}" data-conversation-id="${c.id}">
                    <div class="user-avatar">${escapeHtml(initial)}</div>
                    <div class="user-name">${escapeHtml(title)}</div>
                </div>
            `;
        });

        html += `
                </div>
            </div>
        `;
    }

    container.innerHTML = html;
}

/**
 * Update the user's hash display.
 */
export function updateMyHashDisplay() {
    const hash = State.user.hash;
    if (!hash) return;

    const base = (window.SHARE_BASE_URL || window.location.origin || '').replace(/\/+$/, '');
    const link = `${base}/?connect=${hash}`;
    const el = document.getElementById('myHash');
    if (el) {
        el.innerHTML = `
            <div class="share-link-container">
                <span>分享链接:</span>
                <span class="share-link" data-link="${escapeHtml(link)}" title="点击复制">${escapeHtml(link)}</span>
                <button type="button" class="share-btn" data-action="copy-link" data-link="${escapeHtml(link)}" title="复制链接">📋</button>
                <button type="button" class="share-btn" data-action="show-qr" data-link="${escapeHtml(link)}" title="显示二维码">📱</button>
            </div>
        `;
    }
}

/**
 * Update the logged-in user info display.
 */
export function updateMyInfo() {
    const el = document.getElementById('myInfo');
    if (el && State.user.name) {
        el.textContent = `Logged in as: ${State.user.name}`;
    }
}
