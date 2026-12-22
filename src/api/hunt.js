import { apiRequest } from './client';

/** QR Clue Hunt: connects to Flask /api/hunt/* */
export const huntApi = {
  getState() {
    return apiRequest('/api/hunt/state');
  },

  scan(code) {
    return apiRequest('/api/hunt/scan', { method: 'POST', body: JSON.stringify({ code }) });
  },

  drop(clueId) {
    return apiRequest('/api/hunt/drop', { method: 'POST', body: JSON.stringify({ clueId }) });
  },

  submit(questionId, chosenOption) {
    return apiRequest('/api/hunt/submit', {
      method: 'POST',
      body: JSON.stringify({ questionId, chosenOption }),
    });
  },
};
