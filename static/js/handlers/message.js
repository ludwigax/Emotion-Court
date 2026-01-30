/**
 * Message handlers for WebSocket messages.
 */

import State from '../state.js';

/**
 * Handle my_info message.
 * @param {Object} data - Message data
 */
export function handleMyInfo(data) {
    State.setUser({ hash: data.connect_hash });
}

/**
 * Handle conversation_list message.
 * @param {Object} data - Message data
 */
export function handleConversationList(data) {
    State.setConversations(data.conversations || []);
}

/**
 * Handle conversation_created message.
 * @param {Object} data - Message data
 * @returns {boolean} Whether to auto-open the conversation
 */
export function handleConversationCreated(data) {
    State.upsertConversation(data.conversation);
    return data.auto_open;
}

/**
 * Handle history message.
 * @param {Object} data - Message data
 */
export function handleHistory(data) {
    State.setMessages(data.conversation_id, data.messages);
}

/**
 * Handle chat_message message.
 * @param {Object} data - Message data
 */
export function handleChatMessage(data) {
    const cid = data.conversation_id || 'all';

    // Server echoes to both sides; skip duplicate render for self
    if (data.from_id === State.user.id) return;

    State.addMessage(cid, { ...data, sent: false });
}

/**
 * Handle user_joined message.
 * @param {Object} data - Message data
 */
export function handleUserJoined(data) {
    State.addMessage('all', {
        system: true,
        text: `(${data.user_name} joined)`,
        timestamp: new Date().toISOString()
    });
}

/**
 * Handle user_left message.
 * @param {Object} data - Message data
 */
export function handleUserLeft(data) {
    State.addMessage('all', {
        system: true,
        text: `(${data.user_name} left)`,
        timestamp: new Date().toISOString()
    });
}

/**
 * Handle error message.
 * @param {Object} data - Message data
 */
export function handleError(data) {
    alert(data.message || 'Error');
}
