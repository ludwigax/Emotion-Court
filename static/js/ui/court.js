/**
 * Court UI module for court/debate rendering.
 */

import State from '../state.js';
import { escapeHtml } from '../utils/dom.js';
import { renderParts } from './chat.js';

/**
 * Extract text from judge parts for markdown rendering.
 * @param {Array} parts - Content parts
 * @returns {string} Plain text
 */
function extractJudgeText(parts) {
    if (!parts || !Array.isArray(parts)) return '';
    return parts
        .filter(p => p && p.type === 'text' && typeof p.data === 'string')
        .map(p => p.data)
        .join('\n');
}

/**
 * Simple markdown to HTML converter.
 * @param {string} text - Markdown text
 * @returns {string} HTML string
 */
function renderMarkdown(text) {
    if (!text) return '';

    // Escape HTML first
    let html = escapeHtml(text);

    // Bold: **text** or __text__
    html = html.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
    html = html.replace(/__(.+?)__/g, '<strong>$1</strong>');

    // Italic: *text* or _text_
    html = html.replace(/\*(.+?)\*/g, '<em>$1</em>');
    html = html.replace(/_(.+?)_/g, '<em>$1</em>');

    // Headers: # ## ###
    html = html.replace(/^### (.+)$/gm, '<h4>$1</h4>');
    html = html.replace(/^## (.+)$/gm, '<h3>$1</h3>');
    html = html.replace(/^# (.+)$/gm, '<h2>$1</h2>');

    // Line breaks
    html = html.replace(/\n/g, '<br>');

    return html;
}

/**
 * Render court view for a DM conversation.
 * @param {Array} chatMessages - Messages array
 * @returns {string} HTML string
 */
export function renderCourt(chatMessages) {
    const conversationId = State.currentConversationId;
    const conv = State.getConversation(conversationId);
    const opponentName = (conv && conv.title) ? conv.title : '对方';
    const myId = State.user.id;
    const myName = State.user.name || '我';

    const leftBubbles = [];
    const rightBubbles = [];
    let judgeParts = null;

    const st = State.getCourtState(conversationId);
    const mySide = (st && st.my_side) ? st.my_side : 'blue';
    const redName = (mySide === 'red') ? myName : opponentName;
    const blueName = (mySide === 'blue') ? myName : opponentName;

    (chatMessages || []).forEach(msg => {
        if (!msg || msg.system) return;
        if (window.AI_USER_ID && msg.from_id === window.AI_USER_ID) {
            judgeParts = Array.isArray(msg.content) ? msg.content : null;
            return;
        }
        const isMine = msg.from_id === myId;
        const msgSide = isMine ? mySide : (mySide === 'red' ? 'blue' : 'red');
        const parts = Array.isArray(msg.content) ? msg.content : [];
        const bubbleHtml = renderParts(parts);
        const bubble = `<div class="bubble ${msgSide === 'blue' ? 'right' : 'left'}">${bubbleHtml}</div>`;
        if (msgSide === 'blue') rightBubbles.push(bubble); else leftBubbles.push(bubble);
    });

    const leftInitial = redName ? redName.charAt(0).toUpperCase() : 'R';
    const rightInitial = blueName ? blueName.charAt(0).toUpperCase() : 'B';

    const closed = !!(st && st.status && st.status !== 'open');
    const round = closed ? '结案' : ((st && st.round_no) ? String(st.round_no) : 'X');
    const redWin = (st && typeof st.score_red === 'number') ? st.score_red : 50;
    const blueWin = (st && typeof st.score_blue === 'number') ? st.score_blue : 50;

    // Render judge content with markdown
    const judgeText = extractJudgeText(judgeParts);
    const judgeHtml = judgeText
        ? renderMarkdown(judgeText)
        : '<em>等待判决…</em>';

    return `
        <div class="court-room">
            <div class="side-panel side-panel-left">
                <div class="user-info">
                    <div class="avatar">${escapeHtml(leftInitial)}</div>
                    <strong>${escapeHtml(redName)}（红方）</strong>
                </div>
                <div class="bubbles-scroll">
                    ${leftBubbles.join('')}
                </div>
            </div>

            <div class="center-stage">
                <div class="center-top">
                    <!-- Floating Particles -->
                    <span class="particle particle-1">✦</span>
                    <span class="particle particle-2">★</span>

                    <!-- Court Card -->
                    <div class="court-card">
                        <!-- Floating Round Pill -->
                        <div class="round-pill">
                            <span class="round-label">Round</span>
                            <span class="round-number">${escapeHtml(round)}</span>
                        </div>

                        <!-- Donut Chart -->
                        <div class="donut-container">
                            <div class="donut-ring">
                                <div class="donut-chart" style="background: conic-gradient(#8BE0FF 0deg ${redWin * 3.6}deg, #FF8FAB ${redWin * 3.6}deg 360deg);"></div>
                            </div>
                            <div class="vs-center">
                                <span>VS</span>
                            </div>
                        </div>

                        <!-- Stats Row -->
                        <div class="stats-row">
                            <div class="stat-item left">
                                <div class="stat-blob"></div>
                                <span class="stat-label">红方</span>
                                <span class="stat-value">${redWin}%</span>
                            </div>
                            <div class="stat-item right">
                                <div class="stat-blob"></div>
                                <span class="stat-label">蓝方</span>
                                <span class="stat-value">${blueWin}%</span>
                            </div>
                        </div>
                    </div>
                </div>
                <div class="center-bottom">
                    <div class="judge-title">⚖️ AI法官判决</div>
                    <div class="judge-content">${judgeHtml}</div>
                </div>
            </div>

            <div class="side-panel side-panel-right">
                <div class="user-info right">
                    <strong>${escapeHtml(blueName)}（蓝方）</strong>
                    <div class="avatar">${escapeHtml(rightInitial)}</div>
                </div>
                <div class="bubbles-scroll">
                    ${rightBubbles.join('')}
                </div>
            </div>
        </div>
    `;
}

/**
 * Update the chat title based on current conversation.
 */
export function updateChatTitle() {
    const conversationId = State.currentConversationId;
    const conv = State.getConversation(conversationId);
    const titleEl = document.getElementById('chatTitle');

    if (!titleEl) return;

    if (conversationId === 'all') {
        titleEl.textContent = '公共大厅';
    } else if (conv) {
        if (conv.kind === 'dm') {
            const redName = conv.red_name || '红方';
            const blueName = conv.blue_name || '蓝方';
            const ended = (conv.status && conv.status !== 'open');
            titleEl.textContent = `${redName} 与 ${blueName}的争端${ended ? '（结案）' : ''}`;
        } else {
            titleEl.textContent = conv.title || '私聊';
        }
    }
}

/**
 * Apply mode-specific UI classes.
 * @param {string} conversationId - Conversation ID
 */
export function applyModeUI(conversationId) {
    const court = State.isCourtMode(conversationId);

    document.body.classList.toggle('court-active', court);
    document.body.classList.toggle('public-active', !court);

    const msgContainer = document.getElementById('messagesContainer');
    if (msgContainer) {
        msgContainer.classList.toggle('mode-court', court);
        msgContainer.classList.toggle('mode-public', !court);
    }

    const input = document.getElementById('messageInput');
    if (input) input.placeholder = court ? '输入证词...' : '输入消息...';

    const sendBtn = document.querySelector('.btn-evidence');
    if (sendBtn) sendBtn.textContent = court ? '📄 提交证据' : '✉️ 发送信息';

    const concedeBtn = document.querySelector('.btn-peace');
    if (concedeBtn) concedeBtn.textContent = '🤝 我认可对方';
}
