/**
 * =========================================================================
 * BACKEND INTEGRATION POINT: USER PROFILE & REGISTRATION API
 * =========================================================================
 * Expected Flask Endpoints:
 * - GET  /api/user/profile          -> Current user profile details
 * - PUT  /api/user/profile          -> Update user details / team
 * - GET  /api/user/submissions      -> User submission records
 * - POST /api/user/register-event   -> Register for BitHunt Parsec 7.0
 * =========================================================================
 */

import { apiRequest } from './client';

export const userApi = {
  /**
   * Get dashboard data including team status and event config
   * GET /api/dashboard
   */
  async getDashboard() {
    try {
      return await apiRequest('/api/dashboard');
    } catch {
      return null;
    }
  },

  /**
   * Get hunter profile
   */
  async getProfile() {
    try {
      return await apiRequest('/api/dashboard');
    } catch {
      return null;
    }
  },

  /**
   * Update profile
   */
  async updateProfile(profileData) {
    try {
      // =========================================================================
      // BACKEND INTEGRATION POINT:
      // Replace with Flask call: PUT /api/user/profile
      // =========================================================================
      return await apiRequest('/api/user/profile', {
        method: 'PUT',
        body: JSON.stringify(profileData),
      });
    } catch {
      const current = await this.getProfile();
      const updated = { ...current, ...profileData };
      localStorage.setItem('bithunt_mock_user', JSON.stringify(updated));
      return updated;
    }
  }
};
