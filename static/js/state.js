/**
 * Centralized state management with event system.
 */

/**
 * Application state singleton.
 */
const State = {
    // User info
    user: {
        id: null,
        name: null,
        hash: null
    },

    // Conversations
    conversations: [],
    currentConversationId: 'all',

    // Messages by conversation ID
    messages: { all: [] },

    // History loaded flags by conversation ID
    historyLoaded: { all: false },

    // Court states by conversation ID
    courtStates: {},

    // Pending data
    pendingConnectHash: null,
    pendingImages: [],
    uploadingCount: 0,

    // UI state
    closedCasesExpanded: false,

    // Event listeners
    _listeners: {},

    /**
     * Subscribe to a state change event.
     * @param {string} event - Event name
     * @param {Function} fn - Callback function
     */
    on(event, fn) {
        if (!this._listeners[event]) {
            this._listeners[event] = [];
        }
        this._listeners[event].push(fn);
    },

    /**
     * Unsubscribe from a state change event.
     * @param {string} event - Event name
     * @param {Function} fn - Callback function
     */
    off(event, fn) {
        if (!this._listeners[event]) return;
        this._listeners[event] = this._listeners[event].filter(f => f !== fn);
    },

    /**
     * Emit a state change event.
     * @param {string} event - Event name
     * @param {*} data - Event data
     */
    emit(event, data) {
        if (!this._listeners[event]) return;
        this._listeners[event].forEach(fn => {
            try {
                fn(data);
            } catch (e) {
                console.error('Event handler error:', e);
            }
        });
    },

    /**
     * Set user info.
     * @param {Object} data - User data { id, name, hash }
     */
    setUser(data) {
        this.user = { ...this.user, ...data };
        this.emit('user:changed', this.user);
    },

    /**
     * Set conversations list.
     * @param {Array} list - Conversations array
     */
    setConversations(list) {
        const normalized = [];
        const seen = new Set();

        // Ensure public chat exists and is first
        normalized.push({ id: 'all', kind: 'public', title: '公共大厅' });
        seen.add('all');

        list.forEach(c => {
            if (!c || !c.id) return;
            if (seen.has(c.id)) return;
            seen.add(c.id);
            normalized.push(c);
        });

        this.conversations = normalized;

        // Initialize messages and history flags for new conversations
        this.conversations.forEach(c => {
            if (!this.messages[c.id]) this.messages[c.id] = [];
            if (this.historyLoaded[c.id] === undefined) this.historyLoaded[c.id] = false;
            if (c.kind === 'dm') {
                this.updateCourtState(c.id, {
                    my_side: c.my_side,
                    round_no: c.round_no,
                    awaiting: c.awaiting,
                    score_red: c.score_red,
                    score_blue: c.score_blue,
                    status: c.status,
                    ended_reason: c.ended_reason,
                    ended_at: c.ended_at
                });
            }
        });

        this.emit('conversations:changed', this.conversations);
    },

    /**
     * Add or update a conversation.
     * @param {Object} conv - Conversation object
     */
    upsertConversation(conv) {
        if (!conv || !conv.id) return;

        if (!this.messages[conv.id]) this.messages[conv.id] = [];
        if (this.historyLoaded[conv.id] === undefined) this.historyLoaded[conv.id] = false;

        if (conv.kind === 'dm') {
            this.updateCourtState(conv.id, {
                my_side: conv.my_side,
                round_no: conv.round_no,
                awaiting: conv.awaiting,
                score_red: conv.score_red,
                score_blue: conv.score_blue,
                status: conv.status,
                ended_reason: conv.ended_reason,
                ended_at: conv.ended_at
            });
        }

        const idx = this.conversations.findIndex(c => c.id === conv.id);
        if (idx >= 0) {
            this.conversations[idx] = conv;
        } else {
            this.conversations.push(conv);
        }

        this.emit('conversations:changed', this.conversations);
    },

    /**
     * Get a conversation by ID.
     * @param {string} conversationId - Conversation ID
     * @returns {Object|null} Conversation object or null
     */
    getConversation(conversationId) {
        if (!conversationId) return null;
        if (conversationId === 'all') return { id: 'all', kind: 'public', title: '公共大厅' };
        return this.conversations.find(c => c.id === conversationId) || null;
    },

    /**
     * Set current conversation.
     * @param {string} conversationId - Conversation ID
     */
    setCurrentConversation(conversationId) {
        this.currentConversationId = conversationId;
        this.emit('currentConversation:changed', conversationId);
    },

    /**
     * Update court state for a conversation.
     * @param {string} conversationId - Conversation ID
     * @param {Object} data - Court state data
     */
    updateCourtState(conversationId, data) {
        const existing = this.courtStates[conversationId] || {};
        this.courtStates[conversationId] = {
            ...existing,
            my_side: data.my_side || existing.my_side,
            round_no: data.round_no,
            awaiting: data.awaiting,
            score_red: data.score_red,
            score_blue: data.score_blue,
            status: data.status,
            ended_reason: data.ended_reason,
            ended_at: data.ended_at
        };

        // Keep sidebar conversation metadata in sync
        const idx = this.conversations.findIndex(c => c && c.id === conversationId);
        if (idx >= 0) {
            this.conversations[idx] = {
                ...this.conversations[idx],
                round_no: data.round_no,
                awaiting: data.awaiting,
                score_red: data.score_red,
                score_blue: data.score_blue,
                status: data.status,
                ended_reason: data.ended_reason,
                ended_at: data.ended_at
            };
        }

        this.emit('courtState:changed', { conversationId, state: this.courtStates[conversationId] });
    },

    /**
     * Get court state for a conversation.
     * @param {string} conversationId - Conversation ID
     * @returns {Object|null} Court state or null
     */
    getCourtState(conversationId) {
        return this.courtStates[conversationId] || null;
    },

    /**
     * Set messages for a conversation (history load).
     * @param {string} conversationId - Conversation ID
     * @param {Array} msgs - Messages array
     */
    setMessages(conversationId, msgs) {
        if (!conversationId) return;
        this.messages[conversationId] = Array.isArray(msgs) ? msgs : [];
        this.historyLoaded[conversationId] = true;
        this.emit('messages:changed', { conversationId, messages: this.messages[conversationId] });
    },

    /**
     * Add a message to a conversation.
     * @param {string} conversationId - Conversation ID
     * @param {Object} msg - Message object
     */
    addMessage(conversationId, msg) {
        if (!conversationId) return;
        if (!this.messages[conversationId]) this.messages[conversationId] = [];
        this.messages[conversationId].push(msg);
        this.emit('messages:changed', { conversationId, messages: this.messages[conversationId] });
    },

    /**
     * Get messages for a conversation.
     * @param {string} conversationId - Conversation ID
     * @returns {Array} Messages array
     */
    getMessages(conversationId) {
        return this.messages[conversationId] || [];
    },

    /**
     * Check if history is loaded for a conversation.
     * @param {string} conversationId - Conversation ID
     * @returns {boolean} True if loaded
     */
    isHistoryLoaded(conversationId) {
        return !!this.historyLoaded[conversationId];
    },

    /**
     * Add a pending image.
     * @param {string} path - Image path
     */
    addPendingImage(path) {
        this.pendingImages.push(path);
        this.emit('pendingImages:changed', this.pendingImages);
    },

    /**
     * Remove a pending image by index.
     * @param {number} index - Image index
     */
    removePendingImage(index) {
        this.pendingImages.splice(index, 1);
        this.emit('pendingImages:changed', this.pendingImages);
    },

    /**
     * Clear all pending images.
     */
    clearPendingImages() {
        this.pendingImages = [];
        this.emit('pendingImages:changed', this.pendingImages);
    },

    /**
     * Set uploading count.
     * @param {number} count - Upload count
     */
    setUploadingCount(count) {
        this.uploadingCount = count;
        this.emit('uploading:changed', count);
    },

    /**
     * Check if conversation is in court mode.
     * @param {string} conversationId - Conversation ID
     * @returns {boolean} True if court mode
     */
    isCourtMode(conversationId) {
        const conv = this.getConversation(conversationId);
        return !!(conv && conv.kind === 'dm');
    },

    /**
     * Check if user can send in court.
     * @param {string} conversationId - Conversation ID
     * @returns {boolean} True if can send
     */
    canSendInCourt(conversationId) {
        const st = this.getCourtState(conversationId);
        if (!st || !st.awaiting || !st.my_side) return false;
        if (st.status && st.status !== 'open') return false;
        return st.awaiting === st.my_side;
    },

    /**
     * Toggle closed cases expanded state.
     */
    toggleClosedCases() {
        this.closedCasesExpanded = !this.closedCasesExpanded;
        this.emit('closedCases:toggled', this.closedCasesExpanded);
    }
};

export default State;
