import { apiRequest } from './client';

const post = (path, body = {}) => apiRequest(path, { method: 'POST', body: JSON.stringify(body) });

/** Team membership: connects to Flask /api/team/* */
export const teamApi = {
  getState: () => apiRequest('/api/team'),
  create: (name) => post('/api/team/create', { name }),
  requestJoin: (name) => post('/api/team/request', { name }),
  invite: (email) => post('/api/team/invite', { email }),
  accept: (id) => post(`/api/team/requests/${id}/accept`),
  decline: (id) => post(`/api/team/requests/${id}/decline`),
  kick: (userId) => post(`/api/team/kick/${userId}`),
  leave: () => post('/api/team/leave'),
};
