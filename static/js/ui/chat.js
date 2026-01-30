/**
 * Chat UI module for public chat rendering.
 */

import State from '../state.js';
import { escapeHtml } from '../utils/dom.js';

/**
 * Render message content parts.
 * @param {Array} parts - Content parts
 * @returns {string} HTML string
 */
export function renderParts(parts) {
    let out = '';
    (parts || []).forEach(p => {
        if (!p || typeof p !== 'object') return;
        if (p.type === 'text' && typeof p.data === 'string') {
            out += `<div class="msg-text">${escapeHtml(p.data)}</div>`;
        } else if (p.type === 'image' && typeof p.data === 'string') {
            out += `<img class="msg-image" src="${p.data}" loading="lazy" alt="image" />`;
        }
    });
    return out;
}

/**
 * Render public chat messages.
 * @param {Array} chatMessages - Messages array
 * @returns {string} HTML string
 */
export function renderPublicChat(chatMessages) {
    const myId = State.user.id;
    let html = '';

    chatMessages.forEach(msg => {
        if (msg.system) {
            html += `<div class="system-message">${escapeHtml(msg.text)}</div>`;
            return;
        }

        const isSent = msg.from_id === myId;
        const time = new Date(msg.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
        const initial = (msg.from_name || '?').charAt(0).toUpperCase();
        const parts = Array.isArray(msg.content) ? msg.content : [];
        const bubbleHtml = renderParts(parts);

        html += `
            <div class="message ${isSent ? 'sent' : ''}">
                <div class="message-avatar">${initial}</div>
                <div class="message-content">
                    <div class="message-sender">${isSent ? 'You' : escapeHtml(msg.from_name || '')}</div>
                    <div class="message-bubble">${bubbleHtml}</div>
                    <div class="message-time">${time}</div>
                </div>
            </div>
        `;
    });

    return html;
}

/**
 * Render messages for the current conversation.
 */
export function renderMessages() {
    const container = document.getElementById('messagesContainer');
    if (!container) return;

    const conversationId = State.currentConversationId;
    const chatMessages = State.getMessages(conversationId);

    // Use court renderer for DM conversations
    if (State.isCourtMode(conversationId)) {
        // Import dynamically to avoid circular dependency
        import('./court.js').then(({ renderCourt }) => {
            container.innerHTML = renderCourt(chatMessages);
            container.scrollTop = container.scrollHeight;
        });
        return;
    }

    container.innerHTML = renderPublicChat(chatMessages);
    container.scrollTop = container.scrollHeight;
}
