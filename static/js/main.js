/**
 * Main entry point for the court chat application.
 * Wires together all modules and initializes the application.
 */

import State from './state.js';
import WS from './websocket.js';
import { getCookie, setCookie } from './utils/cookie.js';
import { getUrlParam, extractConnectHashFromLink, copyToClipboard } from './utils/dom.js';
import { uploadImage } from './utils/upload.js';
import { renderSessionList, updateMyHashDisplay, updateMyInfo } from './ui/sidebar.js';
import { renderMessages } from './ui/chat.js';
import { applyModeUI, updateChatTitle } from './ui/court.js';
import { applyCourtComposerLock, renderAttachments, getMessageContent, clearComposer, updateSendButtonState } from './ui/composer.js';
import {
    handleMyInfo,
    handleConversationList,
    handleConversationCreated,
    handleHistory,
    handleChatMessage,
    handleUserJoined,
    handleUserLeft,
    handleError
} from './handlers/message.js';
import { handleCourtState } from './handlers/court.js';

/**
 * Initialize the application.
 */
function init() {
    // Check for connect hash in URL
    const connectHash = getUrlParam('connect');
    if (connectHash) {
        State.pendingConnectHash = connectHash;
        const connectInfo = document.getElementById('connectInfo');
        if (connectInfo) {
            connectInfo.style.display = 'block';
            connectInfo.textContent = '进入后会用该链接新建一个 1 对 1 法庭。';
        }
    }

    // Focus name input
    const nameInput = document.getElementById('nameInput');
    if (nameInput) {
        nameInput.focus();
        const savedName = getCookie('chat_user_name');
        if (savedName) nameInput.value = savedName;
    }

    // Initial UI setup
    updateSendButtonState();
    renderAttachments();
    renderSessionList();
    applyModeUI('all');

    // Set up state event listeners
    setupStateListeners();

    // Set up DOM event listeners
    setupDOMListeners();
}

/**
 * Set up state change listeners.
 */
function setupStateListeners() {
    State.on('user:changed', () => {
        updateMyInfo();
        updateMyHashDisplay();
    });

    State.on('conversations:changed', () => {
        renderSessionList();
    });

    State.on('currentConversation:changed', (conversationId) => {
        updateChatTitle();
        applyModeUI(conversationId);
        renderSessionList();
        renderMessages();
        applyCourtComposerLock(conversationId);
    });

    State.on('messages:changed', ({ conversationId }) => {
        if (conversationId === State.currentConversationId) {
            renderMessages();
        }
    });

    State.on('courtState:changed', ({ conversationId }) => {
        if (conversationId === State.currentConversationId) {
            updateChatTitle();
            applyCourtComposerLock(conversationId);
            renderMessages();
            // Check if winner should see video
            checkAndShowWinnerVideo(conversationId);
        }
        renderSessionList();
    });

    State.on('pendingImages:changed', () => {
        renderAttachments();
    });

    State.on('uploading:changed', () => {
        updateSendButtonState();
    });
}

/**
 * Set up DOM event listeners.
 */
function setupDOMListeners() {
    // Name input enter key
    const nameInput = document.getElementById('nameInput');
    if (nameInput) {
        nameInput.addEventListener('keypress', (e) => {
            if (e.key === 'Enter') joinChat();
        });
    }

    // Image input change
    const imageInput = document.getElementById('imageInput');
    if (imageInput) {
        imageInput.addEventListener('change', handleImageSelect);
    }

    // Message input enter key (Shift+Enter for newline)
    const messageInput = document.getElementById('messageInput');
    if (messageInput) {
        messageInput.addEventListener('keydown', (e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                sendMessage();
            }
        });

        // Auto-resize textarea
        messageInput.addEventListener('input', () => {
            messageInput.style.height = 'auto';
            messageInput.style.height = Math.min(messageInput.scrollHeight, 120) + 'px';
        });
    }

    // Session list click delegation
    const sessionList = document.getElementById('sessionList');
    if (sessionList) {
        sessionList.addEventListener('click', (e) => {
            // Toggle closed cases
            const toggleBtn = e.target.closest('[data-action="toggle-closed"]');
            if (toggleBtn) {
                State.toggleClosedCases();
                renderSessionList();
                return;
            }
            // Select conversation
            const item = e.target.closest('[data-conversation-id]');
            if (item) {
                selectConversation(item.dataset.conversationId);
            }
        });
    }

    // Attachments click delegation (remove attachment)
    const attachments = document.getElementById('attachments');
    if (attachments) {
        attachments.addEventListener('click', (e) => {
            const thumb = e.target.closest('[data-index]');
            if (thumb) {
                State.removePendingImage(parseInt(thumb.dataset.index, 10));
            }
        });
    }

    // Share link click delegation
    const myHash = document.getElementById('myHash');
    if (myHash) {
        myHash.addEventListener('click', (e) => {
            // Copy link button
            const copyBtn = e.target.closest('[data-action="copy-link"]');
            if (copyBtn) {
                e.preventDefault();
                e.stopPropagation();
                const linkToCopy = copyBtn.dataset.link;
                if (linkToCopy) {
                    navigator.clipboard.writeText(linkToCopy).then(() => {
                        alert('链接已复制到剪贴板！');
                    }).catch(err => {
                        console.error('Copy failed:', err);
                        // Fallback: select text
                        prompt('请手动复制链接:', linkToCopy);
                    });
                }
                return;
            }

            // Show QR button
            const qrBtn = e.target.closest('[data-action="show-qr"]');
            if (qrBtn) {
                e.preventDefault();
                e.stopPropagation();
                showQRCode(qrBtn.dataset.link);
                return;
            }

            // Click on link itself
            const link = e.target.closest('.share-link');
            if (link) {
                e.preventDefault();
                e.stopPropagation();
                const linkToCopy = link.dataset.link;
                if (linkToCopy) {
                    navigator.clipboard.writeText(linkToCopy).then(() => {
                        alert('链接已复制到剪贴板！');
                    }).catch(err => {
                        console.error('Copy failed:', err);
                        prompt('请手动复制链接:', linkToCopy);
                    });
                }
            }
        });
    }
}

/**
 * Handle WebSocket messages.
 * @param {Object} data - Message data
 */
function handleWebSocketMessage(data) {
    switch (data.type) {
        case 'my_info':
            handleMyInfo(data);
            break;
        case 'conversation_list':
            handleConversationList(data);
            break;
        case 'conversation_created':
            if (handleConversationCreated(data)) {
                selectConversation(data.conversation.id);
            }
            break;
        case 'history':
            handleHistory(data);
            break;
        case 'chat_message':
            handleChatMessage(data);
            break;
        case 'court_state':
            handleCourtState(data);
            break;
        case 'video_ready':
            handleVideoReady(data);
            break;
        case 'user_joined':
            handleUserJoined(data);
            break;
        case 'user_left':
            handleUserLeft(data);
            break;
        case 'error':
            handleError(data);
            break;
    }
}

/**
 * Join the chat with the entered name.
 */
function joinChat() {
    const nameInput = document.getElementById('nameInput');
    const name = nameInput ? nameInput.value.trim() : '';
    if (!name) {
        alert('Please enter your name');
        return;
    }

    const savedId = getCookie('chat_user_id');
    const id = savedId || ('user_' + Date.now() + '_' + Math.random().toString(36).substr(2, 9));

    setCookie('chat_user_id', id, 30);
    setCookie('chat_user_name', name, 30);

    State.setUser({ id, name });

    const loginModal = document.getElementById('loginModal');
    if (loginModal) loginModal.classList.add('hidden');

    updateMyInfo();

    // Register message handler and connect
    WS.onMessage(handleWebSocketMessage);
    WS.connect();
}

/**
 * Select a conversation.
 * @param {string} conversationId - Conversation ID
 */
function selectConversation(conversationId) {
    State.setCurrentConversation(conversationId);
    WS.requestHistory(conversationId);

    // Check if AI chat - show notification
    const conv = State.getConversation(conversationId);
    if (conv && conv.kind === 'ai') {
        setTimeout(() => {
            alert('AI 测试已结束');
        }, 100);
    }

    // Check if closed court and user is winner - show video
    checkAndShowWinnerVideo(conversationId);
}

/**
 * Send a message.
 */
function sendMessage() {
    const conversationId = State.currentConversationId;

    if (State.isCourtMode(conversationId) && !State.canSendInCourt(conversationId)) {
        alert('当前回合未轮到你举证，或正在等待判决。');
        return;
    }

    if (State.uploadingCount > 0) {
        alert('Image is still uploading, please wait...');
        return;
    }

    const content = getMessageContent();
    if (content.length === 0) return;

    WS.sendChatMessage(conversationId, content);
    clearComposer();
    applyCourtComposerLock(conversationId);
}

/**
 * Create a new session/conversation.
 */
function newSession() {
    const link = prompt('粘贴分享链接（包含 ?connect=... ）');
    if (!link) return;
    const ch = extractConnectHashFromLink(link) || link.trim();
    if (!ch) {
        alert('链接无效');
        return;
    }
    WS.createConversation(ch);
}

/**
 * Concede the current court case.
 */
function concedeCase() {
    const conversationId = State.currentConversationId;
    if (!State.isCourtMode(conversationId)) return;

    const st = State.getCourtState(conversationId);
    if (st && st.status && st.status !== 'open') {
        alert('本庭审已结案。');
        return;
    }

    if (!confirm('确认认可对方观点并结案吗？此操作不可撤销。')) return;

    WS.concedeCase(conversationId);
}

/**
 * Open the image picker.
 */
function openImagePicker() {
    const imageInput = document.getElementById('imageInput');
    if (imageInput) imageInput.click();
}

/**
 * Handle image file selection.
 * @param {Event} e - Change event
 */
async function handleImageSelect(e) {
    const files = Array.from(e.target.files || []);
    e.target.value = '';
    if (!files.length) return;

    for (const f of files) {
        State.setUploadingCount(State.uploadingCount + 1);
        try {
            const path = await uploadImage(f);
            State.addPendingImage(path);
        } catch (err) {
            alert(err && err.message ? err.message : 'Upload failed');
        } finally {
            State.setUploadingCount(State.uploadingCount - 1);
        }
    }
}

/**
 * Show QR code modal for a link.
 * @param {string} link - The link to encode
 */
function showQRCode(link) {
    // Create or get QR modal
    let modal = document.getElementById('qrModal');
    if (!modal) {
        modal = document.createElement('div');
        modal.id = 'qrModal';
        modal.className = 'qr-modal hidden';
        modal.innerHTML = `
            <div class="qr-modal-content">
                <h3>扫码添加法庭</h3>
                <div id="qrCodeContainer"></div>
                <button class="close-btn" onclick="closeQRModal()">关闭</button>
            </div>
        `;
        document.body.appendChild(modal);

        // Close on backdrop click
        modal.addEventListener('click', (e) => {
            if (e.target === modal) closeQRModal();
        });
    }

    const container = document.getElementById('qrCodeContainer');
    if (container) {
        // Use Google Chart API for QR code (no external library needed)
        const qrUrl = `https://api.qrserver.com/v1/create-qr-code/?size=200x200&data=${encodeURIComponent(link)}`;
        container.innerHTML = `<img src="${qrUrl}" alt="QR Code" width="200" height="200" />`;
    }

    modal.classList.remove('hidden');
}

/**
 * Close QR code modal.
 */
function closeQRModal() {
    const modal = document.getElementById('qrModal');
    if (modal) modal.classList.add('hidden');
}

/**
 * Handle video ready message from server.
 * @param {Object} data - Video ready data
 */
function handleVideoReady(data) {
    const videoUrl = data.video_url;
    if (!videoUrl) return;

    showVideoModal(videoUrl);
}

/**
 * Show video modal for celebration.
 * @param {string} videoUrl - URL of the video
 */
function showVideoModal(videoUrl) {
    // Create or get video modal
    let modal = document.getElementById('videoModal');
    if (!modal) {
        modal = document.createElement('div');
        modal.id = 'videoModal';
        modal.className = 'video-modal hidden';
        modal.innerHTML = `
            <div class="video-modal-content">
                <button class="video-close-btn" onclick="closeVideoModal()">✕</button>
                <h3>🎉 恭喜胜诉！</h3>
                <video id="celebrationVideo" autoplay loop playsinline>
                    <source src="" type="video/mp4">
                    您的浏览器不支持视频播放
                </video>
            </div>
        `;
        document.body.appendChild(modal);

        // Close on backdrop click
        modal.addEventListener('click', (e) => {
            if (e.target === modal) closeVideoModal();
        });
    }

    const video = document.getElementById('celebrationVideo');
    if (video) {
        const source = video.querySelector('source');
        if (source) {
            source.src = videoUrl;
        }
        video.load();
        video.play().catch(err => {
            console.error('Video play failed:', err);
        });
    }

    modal.classList.remove('hidden');
}

/**
 * Close video modal.
 */
function closeVideoModal() {
    const modal = document.getElementById('videoModal');
    if (modal) {
        modal.classList.add('hidden');
        const video = document.getElementById('celebrationVideo');
        if (video) {
            video.pause();
        }
    }
}

/**
 * Check if user is winner of a closed court and show video.
 * @param {string} conversationId - Conversation ID
 */
const _videoShownFor = new Set(); // Track which sessions have shown video

function checkAndShowWinnerVideo(conversationId) {
    // Only show once per session per page load
    if (_videoShownFor.has(conversationId)) return;

    const st = State.getCourtState(conversationId);
    if (!st) return;

    // Only for closed courts
    if (!st.status || st.status === 'open') return;

    const mySide = st.my_side;
    const scoreRed = st.score_red || 50;
    const scoreBlue = st.score_blue || 50;

    // Determine winner side
    let winnerSide = null;
    if (scoreRed > scoreBlue) {
        winnerSide = 'red';
    } else if (scoreBlue > scoreRed) {
        winnerSide = 'blue';
    }

    // Check if I am the winner
    if (winnerSide && mySide === winnerSide) {
        _videoShownFor.add(conversationId);
        // Show video after a short delay
        setTimeout(() => {
            showVideoModal('/uploads/celebration_video.mp4');
        }, 500);
    }
}

// Expose functions to global scope for HTML onclick handlers
window.joinChat = joinChat;
window.sendMessage = sendMessage;
window.newSession = newSession;
window.concedeCase = concedeCase;
window.openImagePicker = openImagePicker;
window.selectConversation = selectConversation;
window.closeQRModal = closeQRModal;
window.closeVideoModal = closeVideoModal;

// Backwards compatibility
window.requestArbitration = concedeCase;
window.handleKeyPress = (event) => {
    if (event.key === 'Enter') sendMessage();
};
window.copyLink = (link) => {
    copyToClipboard(link).then(() => {
        alert('链接已复制到剪贴板！');
    });
};

// Initialize on DOM ready
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
} else {
    init();
}
