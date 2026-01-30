/**
 * Court state handlers for WebSocket messages.
 */

import State from '../state.js';

/**
 * Handle court_state message.
 * @param {Object} data - Message data
 */
export function handleCourtState(data) {
    State.updateCourtState(data.conversation_id, {
        my_side: data.my_side,
        round_no: data.round_no,
        awaiting: data.awaiting,
        score_red: data.score_red,
        score_blue: data.score_blue,
        status: data.status,
        ended_reason: data.ended_reason,
        ended_at: data.ended_at
    });
}
