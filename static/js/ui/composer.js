/**
 * Composer UI module for message input.
 */

import State from '../state.js';

/**
 * Apply court composer lock state.
 * @param {string} conversationId - Conversation ID
 */
export function applyCourtComposerLock(conversationId) {
    const conv = State.getConversation(conversationId);
    const court = State.isCourtMode(conversationId);
    const isAiChat = conv && conv.kind === 'ai';
    const input = document.getElementById('messageInput');
    const attachBtn = document.querySelector('.attach-btn');
    const sendBtn = document.querySelector('.send-btn');
    const concedeBtn = document.querySelector('.btn-peace');

    // AI chat is disabled
    if (isAiChat) {
        if (input) {
            input.disabled = true;
            input.placeholder = 'AI 测试已结束';
        }
        if (attachBtn) attachBtn.disabled = true;
        if (sendBtn) sendBtn.disabled = true;
        if (concedeBtn) concedeBtn.disabled = true;
        return;
    }

    const canSend = court ? State.canSendInCourt(conversationId) : true;
    const st = court ? State.getCourtState(conversationId) : null;
    const closed = !!(st && st.status && st.status !== 'open');

    if (input) {
        input.disabled = court ? (!canSend || closed) : false;
        if (court && closed) {
            input.placeholder = '已结案';
        } else if (court) {
            input.placeholder = '输入证词...';
        } else {
            input.placeholder = '输入消息...';
        }
    }
    if (attachBtn) attachBtn.disabled = court ? (!canSend || closed) : false;
    if (sendBtn) sendBtn.disabled = (State.uploadingCount > 0) || (court ? (!canSend || closed) : false);
    if (concedeBtn) concedeBtn.disabled = court ? closed : false;
}

/**
 * Render pending image attachments.
 */
export function renderAttachments() {
    const container = document.getElementById('attachments');
    if (!container) return;

    const images = State.pendingImages;

    if (!images.length) {
        container.style.display = 'none';
        container.innerHTML = '';
        return;
    }

    container.style.display = 'flex';
    container.innerHTML = images.map((p, idx) =>
        `<img class="attachment-thumb" src="${p}" title="Click to remove" data-index="${idx}" />`
    ).join('');
}

/**
 * Update send button state based on upload status.
 */
export function updateSendButtonState() {
    applyCourtComposerLock(State.currentConversationId);
}

/**
 * Get message content from input and pending images.
 * @returns {Array} Content parts array
 */
export function getMessageContent() {
    const input = document.getElementById('messageInput');
    const text = input ? input.value.trim() : '';

    const content = [];
    if (text) content.push({ type: 'text', data: text });
    State.pendingImages.forEach(p => content.push({ type: 'image', data: p }));

    return content;
}

/**
 * Clear the message input and pending images.
 */
export function clearComposer() {
    const input = document.getElementById('messageInput');
    if (input) input.value = '';
    State.clearPendingImages();
    renderAttachments();
}
