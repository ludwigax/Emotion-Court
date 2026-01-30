let ws = null;
let myId = null;
let myName = null;
let myHash = null;

let conversations = [];
let currentConversationId = 'all';
let messages = {all: []};
let historyLoaded = {all: false};
let courtStates = {}; // conversationId -> {my_side, round_no, awaiting, score_red, score_blue}

let pendingConnectHash = null;
let pendingImages = [];
let uploadingCount = 0;

// Cookie helpers
function setCookie(name, value, days) {
    const expires = new Date(Date.now() + days * 864e5).toUTCString();
    document.cookie = name + '=' + encodeURIComponent(value) + '; expires=' + expires + '; path=/';
}

function getCookie(name) {
    const value = document.cookie.split('; ').find(row => row.startsWith(name + '='));
    return value ? decodeURIComponent(value.split('=')[1]) : null;
}

function getUrlParam(param) {
    const urlParams = new URLSearchParams(window.location.search);
    return urlParams.get(param);
}

function extractConnectHashFromLink(link) {
    try {
        const u = new URL(link, window.location.origin);
        const v = u.searchParams.get('connect');
        return v || null;
    } catch {
        return null;
    }
}

function init() {
    const connectHash = getUrlParam('connect');
    if (connectHash) {
        pendingConnectHash = connectHash;
        document.getElementById('connectInfo').style.display = 'block';
        document.getElementById('connectInfo').textContent =
            '进入后会用该链接新建一个 1 对 1 法庭。';
    }

    document.getElementById('nameInput').focus();
    const savedName = getCookie('chat_user_name');
    if (savedName) document.getElementById('nameInput').value = savedName;

    updateSendButtonState();
    renderAttachments();
    renderSessionList();
    applyModeUI('all');
}

function joinChat() {
    const name = document.getElementById('nameInput').value.trim();
    if (!name) {
        alert('Please enter your name');
        return;
    }

    const savedId = getCookie('chat_user_id');
    myId = savedId || ('user_' + Date.now() + '_' + Math.random().toString(36).substr(2, 9));
    myName = name;

    setCookie('chat_user_id', myId, 30);
    setCookie('chat_user_name', myName, 30);

    document.getElementById('loginModal').classList.add('hidden');
    document.getElementById('myInfo').textContent = `Logged in as: ${myName}`;

    connectWebSocket();
}

function connectWebSocket() {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    ws = new WebSocket(`${protocol}//${window.location.host}/ws/${myId}/${encodeURIComponent(myName)}`);

    ws.onopen = () => {
        ws.send(JSON.stringify({type: 'list_conversations'}));
        requestHistory('all');

        if (pendingConnectHash) {
            ws.send(JSON.stringify({type: 'create_conversation', connect_hash: pendingConnectHash}));
            pendingConnectHash = null;
            window.history.replaceState(null, document.title, window.location.pathname);
        }
    };

    ws.onmessage = (event) => {
        const data = JSON.parse(event.data);
        handleMessage(data);
    };

    ws.onclose = () => {
        setTimeout(connectWebSocket, 3000);
    };
}

function handleMessage(data) {
    switch (data.type) {
        case 'my_info':
            myHash = data.connect_hash;
            updateMyHashDisplay();
            break;
        case 'conversation_list':
            setConversations(data.conversations || []);
            break;
        case 'conversation_created':
            upsertConversation(data.conversation);
            if (data.auto_open) {
                selectConversation(data.conversation.id);
            }
            break;
        case 'history':
            applyHistory(data.conversation_id, data.messages);
            break;
        case 'chat_message':
            receiveMessage(data);
            break;
        case 'court_state':
            courtStates[data.conversation_id] = {
                ...(courtStates[data.conversation_id] || {}),
                my_side: data.my_side || (courtStates[data.conversation_id] || {}).my_side,
                round_no: data.round_no,
                awaiting: data.awaiting,
                score_red: data.score_red,
                score_blue: data.score_blue,
                status: data.status,
                ended_reason: data.ended_reason,
                ended_at: data.ended_at
            };
            // Keep the sidebar conversation metadata in sync.
            const idx = conversations.findIndex(c => c && c.id === data.conversation_id);
            if (idx >= 0) {
                conversations[idx] = {
                    ...conversations[idx],
                    round_no: data.round_no,
                    awaiting: data.awaiting,
                    score_red: data.score_red,
                    score_blue: data.score_blue,
                    status: data.status,
                    ended_reason: data.ended_reason,
                    ended_at: data.ended_at
                };
                renderSessionList();
            }
            if (currentConversationId === data.conversation_id) {
                // Update title to reflect possible "结案" change.
                const conv = getConversation(currentConversationId);
                if (conv && conv.kind === 'dm') {
                    const baseTitle = conv.title || '私聊';
                    const ended = (conv.status && conv.status !== 'open');
                    document.getElementById('chatTitle').textContent = `${baseTitle} 法庭${ended ? '（结案）' : ''}`;
                }
                applyCourtComposerLock(currentConversationId);
                renderMessages();
            }
            break;
        case 'user_joined':
            addSystemMessage(`(${data.user_name} joined)`);
            break;
        case 'user_left':
            addSystemMessage(`(${data.user_name} left)`);
            break;
        case 'error':
            alert(data.message || 'Error');
            break;
    }
}

function updateMyHashDisplay() {
    if (!myHash) return;
    const base = (window.SHARE_BASE_URL || window.location.origin || '').replace(/\/+$/, '');
    const link = `${base}/?connect=${myHash}`;
    document.getElementById('myHash').innerHTML =
        `分享链接: <a onclick="copyLink('${link}')" title="点击复制">${link}</a>`;
}

function copyLink(link) {
    navigator.clipboard.writeText(link).then(() => {
        alert('Link copied to clipboard!');
    });
}

function setConversations(list) {
    const normalized = [];
    const seen = new Set();

    // Ensure public chat exists and is first
    normalized.push({id: 'all', kind: 'public', title: '公共大厅'});
    seen.add('all');

    list.forEach(c => {
        if (!c || !c.id) return;
        if (seen.has(c.id)) return;
        seen.add(c.id);
        normalized.push(c);
    });

    conversations = normalized;
    conversations.forEach(c => {
        if (!messages[c.id]) messages[c.id] = [];
        if (historyLoaded[c.id] === undefined) historyLoaded[c.id] = false;
        if (c.kind === 'dm') {
            courtStates[c.id] = {
                ...(courtStates[c.id] || {}),
                my_side: c.my_side || (courtStates[c.id] || {}).my_side,
                round_no: c.round_no,
                awaiting: c.awaiting,
                score_red: c.score_red,
                score_blue: c.score_blue,
                status: c.status,
                ended_reason: c.ended_reason,
                ended_at: c.ended_at
            };
        }
    });
    renderSessionList();
}

function upsertConversation(conv) {
    if (!conv || !conv.id) return;
    if (!messages[conv.id]) messages[conv.id] = [];
    if (historyLoaded[conv.id] === undefined) historyLoaded[conv.id] = false;
    if (conv.kind === 'dm') {
        courtStates[conv.id] = {
            ...(courtStates[conv.id] || {}),
            my_side: conv.my_side || (courtStates[conv.id] || {}).my_side,
            round_no: conv.round_no,
            awaiting: conv.awaiting,
            score_red: conv.score_red,
            score_blue: conv.score_blue,
            status: conv.status,
            ended_reason: conv.ended_reason,
            ended_at: conv.ended_at
        };
    }

    const idx = conversations.findIndex(c => c.id === conv.id);
    if (idx >= 0) {
        conversations[idx] = conv;
    } else {
        conversations.push(conv);
    }
    renderSessionList();
}

function getConversation(conversationId) {
    if (!conversationId) return null;
    if (conversationId === 'all') return {id: 'all', kind: 'public', title: '公共大厅'};
    return conversations.find(c => c.id === conversationId) || null;
}

function isCourtMode(conversationId) {
    const conv = getConversation(conversationId);
    return !!(conv && conv.kind === 'dm');
}

function applyModeUI(conversationId) {
    const court = isCourtMode(conversationId);

    document.body.classList.toggle('court-active', court);
    document.body.classList.toggle('public-active', !court);

    const input = document.getElementById('messageInput');
    if (input) input.placeholder = court ? '输入证词...' : '输入消息...';

    const sendBtn = document.querySelector('.btn-evidence');
    if (sendBtn) sendBtn.textContent = court ? '📄 提交证据' : '✉️ 发送信息';

    const concedeBtn = document.querySelector('.btn-peace');
    if (concedeBtn) concedeBtn.textContent = '🤝 我认可对方';

    applyCourtComposerLock(conversationId);
}

function getCourtState(conversationId) {
    return courtStates[conversationId] || null;
}

function canSendInCourt(conversationId) {
    const st = getCourtState(conversationId);
    if (!st || !st.awaiting || !st.my_side) return false;
    if (st.status && st.status !== 'open') return false;
    return st.awaiting === st.my_side;
}

function applyCourtComposerLock(conversationId) {
    const court = isCourtMode(conversationId);
    const input = document.getElementById('messageInput');
    const attachBtn = document.querySelector('.attach-btn');
    const sendBtn = document.querySelector('.send-btn');
    const concedeBtn = document.querySelector('.btn-peace');

    const canSend = court ? canSendInCourt(conversationId) : true;
    const st = court ? getCourtState(conversationId) : null;
    const closed = !!(st && st.status && st.status !== 'open');

    if (input) {
        input.disabled = court ? (!canSend || closed) : false;
        if (court && closed) input.placeholder = '已结案';
    }
    if (attachBtn) attachBtn.disabled = court ? (!canSend || closed) : false;
    if (sendBtn) sendBtn.disabled = (uploadingCount > 0) || (court ? (!canSend || closed) : false);
    if (concedeBtn) concedeBtn.disabled = court ? closed : false;
}

function renderSessionList() {
    const container = document.getElementById('sessionList');
    if (!container) return;

    let html = '';
    const list = conversations.length ? conversations : [{id: 'all', kind: 'public', title: '公共大厅'}];

    list.forEach(c => {
        const isActive = currentConversationId === c.id;
        if (c.id === 'all') {
            html += `
                <div class="user-item all-chat ${isActive ? 'active' : ''}" onclick="selectConversation('all')">
                    <div class="user-avatar">All</div>
                    <div class="user-name">公共大厅</div>
                </div>
            `;
            return;
        }
        const baseTitle = c.title || '私聊';
        const ended = (c.kind === 'dm') && (c.status && c.status !== 'open');
        const title = c.kind === 'dm' ? `${baseTitle} 法庭${ended ? '（结案）' : ''}` : baseTitle;
        const initial = title.charAt(0).toUpperCase();
        html += `
            <div class="user-item ${isActive ? 'active' : ''}" onclick="selectConversation('${c.id}')">
                <div class="user-avatar">${initial}</div>
                <div class="user-name">${escapeHtml(title)}</div>
            </div>
        `;
    });

    container.innerHTML = html;
}

function selectConversation(conversationId) {
    currentConversationId = conversationId;

    const conv = conversations.find(c => c.id === conversationId);
    if (conversationId === 'all') {
        document.getElementById('chatTitle').textContent = '公共大厅';
    } else {
        const baseTitle = conv && conv.title ? conv.title : '私聊';
        const ended = (conv && conv.kind === 'dm' && conv.status && conv.status !== 'open');
        document.getElementById('chatTitle').textContent =
            (conv && conv.kind === 'dm') ? `${baseTitle} 法庭${ended ? '（结案）' : ''}` : baseTitle;
    }

    const msgContainer = document.getElementById('messagesContainer');
    if (msgContainer) {
        msgContainer.classList.toggle('mode-court', isCourtMode(conversationId));
        msgContainer.classList.toggle('mode-public', !isCourtMode(conversationId));
    }

    applyModeUI(conversationId);

    renderSessionList();
    renderMessages();
    requestHistory(conversationId);
}

function newSession() {
    const link = prompt('粘贴分享链接（包含 ?connect=... ）');
    if (!link) return;
    const ch = extractConnectHashFromLink(link) || link.trim();
    if (!ch) {
        alert('链接无效');
        return;
    }
    if (!ws) {
        alert('尚未连接');
        return;
    }
    ws.send(JSON.stringify({type: 'create_conversation', connect_hash: ch}));
}

function requestHistory(conversationId) {
    if (!ws) return;
    if (historyLoaded[conversationId]) return;
    ws.send(JSON.stringify({type: 'load_history', conversation_id: conversationId, limit: 100}));
}

function applyHistory(conversationId, msgs) {
    if (!conversationId) return;
    if (!Array.isArray(msgs)) msgs = [];
    messages[conversationId] = msgs;
    historyLoaded[conversationId] = true;
    if (currentConversationId === conversationId) renderMessages();
}

function sendMessage() {
    const input = document.getElementById('messageInput');
    const text = input.value.trim();
    if (!ws) return;
    if (isCourtMode(currentConversationId) && !canSendInCourt(currentConversationId)) {
        alert('当前回合未轮到你举证，或正在等待判决。');
        return;
    }
    if (uploadingCount > 0) {
        alert('Image is still uploading, please wait...');
        return;
    }

    const content = [];
    if (text) content.push({type: 'text', data: text});
    pendingImages.forEach(p => content.push({type: 'image', data: p}));
    if (content.length === 0) return;

    const message = {
        type: 'chat_message',
        conversation_id: currentConversationId,
        content: content,
        timestamp: new Date().toISOString()
    };

    ws.send(JSON.stringify(message));
    input.value = '';
    pendingImages = [];
    renderAttachments();

    // Optimistic lock for court turns (server will confirm via court_state).
    if (isCourtMode(currentConversationId)) {
        const st = getCourtState(currentConversationId);
        if (st && st.my_side) {
            st.awaiting = (st.my_side === 'red') ? 'blue' : 'judge';
            courtStates[currentConversationId] = st;
        }
    }
    applyCourtComposerLock(currentConversationId);

    if (!messages[currentConversationId]) messages[currentConversationId] = [];
    messages[currentConversationId].push({
        ...message,
        from_id: myId,
        from_name: myName,
        sent: true
    });
    renderMessages();
}

function receiveMessage(data) {
    const cid = data.conversation_id || 'all';
    if (!messages[cid]) messages[cid] = [];

    // Server echoes to both sides; skip duplicate render for self.
    if (data.from_id === myId) return;

    messages[cid].push({...data, sent: false});
    if (currentConversationId === cid) renderMessages();
}

function addSystemMessage(text) {
    if (!messages.all) messages.all = [];
    messages.all.push({system: true, text: text, timestamp: new Date().toISOString()});
    if (currentConversationId === 'all') renderMessages();
}

function renderMessages() {
    const container = document.getElementById('messagesContainer');
    const chatMessages = messages[currentConversationId] || [];

    if (container && isCourtMode(currentConversationId)) {
        container.innerHTML = renderCourt(chatMessages);
        container.scrollTop = container.scrollHeight;
        return;
    }

    let html = '';
    chatMessages.forEach(msg => {
        if (msg.system) {
            html += `<div class="system-message">${escapeHtml(msg.text)}</div>`;
            return;
        }

        const isSent = msg.from_id === myId;
        const time = new Date(msg.timestamp).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'});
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

    container.innerHTML = html;
    container.scrollTop = container.scrollHeight;
}

function renderCourt(chatMessages) {
    const conv = getConversation(currentConversationId);
    const opponentName = (conv && conv.title) ? conv.title : '对方';

    const leftBubbles = [];
    const rightBubbles = [];
    let judgeParts = null;

    const st = getCourtState(currentConversationId);
    const mySide = (st && st.my_side) ? st.my_side : 'blue';
    const redName = (mySide === 'red') ? (myName || '我') : opponentName;
    const blueName = (mySide === 'blue') ? (myName || '我') : opponentName;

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
    const judgeHtml = judgeParts ? renderParts(judgeParts) : `<div class="msg-text"><em>等待判决…</em></div>`;

    // Note: each side-panel is independently scrollable for now (matches the "no alignment" goal).
    return `
        <div class="court-room">
            <div class="side-panel">
                <div class="user-info">
                    <div class="avatar">${escapeHtml(leftInitial)}</div>
                    <strong>${escapeHtml(redName)}（红方）</strong>
                </div>
                ${leftBubbles.join('')}
            </div>

            <div class="center-stage" aria-hidden="true">
                <div class="round-indicator">庭审回合: ${escapeHtml(round)}</div>

                <div class="win-rate-chart" style="background: conic-gradient(var(--red-border) 0% ${redWin}%, var(--blue-border) ${redWin}% 100%);"></div>
                <div class="chart-labels">
                    <span class="lbl-red">${redWin}% 红方</span>
                    <span class="lbl-blue">${blueWin}% 蓝方</span>
                </div>

                <div class="vs-circle">VS</div>
                <div class="center-hint">${judgeHtml}</div>
            </div>

            <div class="side-panel">
                <div class="user-info right">
                    <strong>${escapeHtml(blueName)}（蓝方）</strong>
                    <div class="avatar">${escapeHtml(rightInitial)}</div>
                </div>
                ${rightBubbles.join('')}
            </div>
        </div>
    `;
}

function renderParts(parts) {
    let out = '';
    parts.forEach(p => {
        if (!p || typeof p !== 'object') return;
        if (p.type === 'text' && typeof p.data === 'string') {
            out += `<div class="msg-text">${escapeHtml(p.data)}</div>`;
        } else if (p.type === 'image' && typeof p.data === 'string') {
            out += `<img class="msg-image" src="${p.data}" loading="lazy" alt="image" />`;
        }
    });
    return out;
}

function handleKeyPress(event) {
    if (event.key === 'Enter') sendMessage();
}

function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

function openImagePicker() {
    document.getElementById('imageInput').click();
}

function requestArbitration() {
    // Backwards-compat stub (old onclick). Kept to avoid breaking cached pages.
    concedeCase();
}

function concedeCase() {
    if (!ws) return;
    if (!isCourtMode(currentConversationId)) return;
    const st = getCourtState(currentConversationId);
    if (st && st.status && st.status !== 'open') {
        alert('本庭审已结案。');
        return;
    }
    if (!confirm('确认认可对方观点并结案吗？此操作不可撤销。')) return;
    ws.send(JSON.stringify({type: 'court_concede', conversation_id: currentConversationId}));
}

async function uploadImage(file) {
    const fd = new FormData();
    fd.append('file', file);
    const res = await fetch('/api/upload', {method: 'POST', body: fd});
    if (!res.ok) {
        let detail = 'Upload failed';
        try {
            const j = await res.json();
            if (j && j.detail) detail = j.detail;
        } catch {}
        throw new Error(detail);
    }
    const data = await res.json();
    return data.path;
}

function updateSendButtonState() {
    const btn = document.querySelector('.send-btn');
    if (!btn) return;
    applyCourtComposerLock(currentConversationId);
}

function renderAttachments() {
    const container = document.getElementById('attachments');
    if (!container) return;

    if (!pendingImages.length) {
        container.style.display = 'none';
        container.innerHTML = '';
        return;
    }

    container.style.display = 'flex';
    container.innerHTML = pendingImages.map((p, idx) =>
        `<img class="attachment-thumb" src="${p}" title="Click to remove" onclick="removeAttachment(${idx})" />`
    ).join('');
}

function removeAttachment(index) {
    pendingImages.splice(index, 1);
    renderAttachments();
}

document.getElementById('nameInput').addEventListener('keypress', (e) => {
    if (e.key === 'Enter') joinChat();
});

document.getElementById('imageInput').addEventListener('change', async (e) => {
    const files = Array.from(e.target.files || []);
    e.target.value = '';
    if (!files.length) return;

    for (const f of files) {
        uploadingCount += 1;
        updateSendButtonState();
        try {
            const path = await uploadImage(f);
            pendingImages.push(path);
            renderAttachments();
        } catch (err) {
            alert(err && err.message ? err.message : 'Upload failed');
        } finally {
            uploadingCount -= 1;
            updateSendButtonState();
        }
    }
});

init();
