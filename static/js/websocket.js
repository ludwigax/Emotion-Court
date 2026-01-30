/**
 * WebSocket connection management.
 */

import State from './state.js';

/**
 * WebSocket manager singleton.
 */
const WS = {
    socket: null,
    _messageHandlers: [],

    /**
     * Connect to the WebSocket server.
     */
    connect() {
        const { id, name } = State.user;
        if (!id || !name) {
            console.error('Cannot connect: user not set');
            return;
        }

        const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
        this.socket = new WebSocket(`${protocol}//${window.location.host}/ws/${id}/${encodeURIComponent(name)}`);

        this.socket.onopen = () => {
            this.send({ type: 'list_conversations' });
            this.requestHistory('all');

            if (State.pendingConnectHash) {
                this.send({ type: 'create_conversation', connect_hash: State.pendingConnectHash });
                State.pendingConnectHash = null;
                window.history.replaceState(null, document.title, window.location.pathname);
            }
        };

        this.socket.onmessage = (event) => {
            try {
                const data = JSON.parse(event.data);
                this._notifyHandlers(data);
            } catch (e) {
                console.error('Failed to parse WebSocket message:', e);
            }
        };

        this.socket.onclose = () => {
            setTimeout(() => this.connect(), 3000);
        };

        this.socket.onerror = (error) => {
            console.error('WebSocket error:', error);
        };
    },

    /**
     * Send a message through the WebSocket.
     * @param {Object} data - Message data
     */
    send(data) {
        if (!this.socket || this.socket.readyState !== WebSocket.OPEN) {
            console.error('WebSocket not connected');
            return;
        }
        this.socket.send(JSON.stringify(data));
    },

    /**
     * Register a message handler.
     * @param {Function} handler - Handler function
     */
    onMessage(handler) {
        this._messageHandlers.push(handler);
    },

    /**
     * Unregister a message handler.
     * @param {Function} handler - Handler function
     */
    offMessage(handler) {
        this._messageHandlers = this._messageHandlers.filter(h => h !== handler);
    },

    /**
     * Notify all message handlers.
     * @param {Object} data - Message data
     */
    _notifyHandlers(data) {
        this._messageHandlers.forEach(handler => {
            try {
                handler(data);
            } catch (e) {
                console.error('Message handler error:', e);
            }
        });
    },

    /**
     * Request history for a conversation.
     * @param {string} conversationId - Conversation ID
     */
    requestHistory(conversationId) {
        if (State.isHistoryLoaded(conversationId)) return;
        this.send({ type: 'load_history', conversation_id: conversationId, limit: 100 });
    },

    /**
     * Send a chat message.
     * @param {string} conversationId - Conversation ID
     * @param {Array} content - Message content parts
     */
    sendChatMessage(conversationId, content) {
        if (!content || content.length === 0) return;

        const message = {
            type: 'chat_message',
            conversation_id: conversationId,
            content: content,
            timestamp: new Date().toISOString()
        };

        this.send(message);

        // Add optimistic message to state
        State.addMessage(conversationId, {
            ...message,
            from_id: State.user.id,
            from_name: State.user.name,
            sent: true
        });

        // Optimistic lock for court turns
        if (State.isCourtMode(conversationId)) {
            const st = State.getCourtState(conversationId);
            if (st && st.my_side) {
                State.updateCourtState(conversationId, {
                    ...st,
                    awaiting: (st.my_side === 'red') ? 'blue' : 'judge'
                });
            }
        }
    },

    /**
     * Create a new conversation.
     * @param {string} connectHash - Connect hash
     */
    createConversation(connectHash) {
        this.send({ type: 'create_conversation', connect_hash: connectHash });
    },

    /**
     * Concede the court case.
     * @param {string} conversationId - Conversation ID
     */
    concedeCase(conversationId) {
        this.send({ type: 'court_concede', conversation_id: conversationId });
    }
};

export default WS;
