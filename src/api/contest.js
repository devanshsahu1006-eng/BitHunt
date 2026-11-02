/**
 * =========================================================================
 * CONTEST API
 * =========================================================================
 * Connects directly to Flask /api/contest/* and /api/admin/* endpoints.
 * Respects backend activation state, real-time sync, and anti-cheat policies.
 * =========================================================================
 */

import { apiRequest } from './client';

export const contestApi = {
  /**
   * GET /api/contest/overview
   * Returns live Tech Team activation status, current round, timer, score, and attempt state.
   */
  async getContestOverview() {
    try {
      return await apiRequest('/api/contest/overview');
    } catch {
      // Default to inactive/locked state if backend is unreachable
      return {
        title: 'BitHunt: The Doomsday Arena',
        round1Active: false,
        round2Active: false,
        isContestActive: false,
        currentRound: 1,
        isPresent: false,
        roundStartTime: null,
        remainingSeconds: null,
        roundDurationSeconds: 1800,
        attemptStatus: 'NOT_STARTED',
        isRestricted: false,
        isDisqualified: false,
        isTimeExpired: false,
        switchCount: 0,
        switchReason: null,
        teamScore: 0,
      };
    }
  },

  /**
   * POST /api/contest/start
   * Starts team round session and timer on the backend.
   */
  async startContestRound() {
    return await apiRequest('/api/contest/start', {
      method: 'POST',
    });
  },

  /**
   * POST /api/contest/switch_event
   * Notifies backend of focus loss, tab switch, or navigation away from active quiz.
   */
  async reportSwitchEvent(eventType = 'visibilitychange', details = '') {
    return await apiRequest('/api/contest/switch_event', {
      method: 'POST',
      body: JSON.stringify({ eventType, details }),
    });
  },

  /**
   * GET /api/contest/problems
   * Fetches real problems from the backend.
   * If round is inactive, attempt is restricted, or time expired, handles gracefully.
   */
  async getProblems() {
    try {
      const data = await apiRequest('/api/contest/problems');
      return Array.isArray(data) ? data : [];
    } catch {
      return [];
    }
  },

  /**
   * GET /api/contest/problems/:id
   * Fetches single problem detail.
   */
  async getProblemById(id) {
    try {
      return await apiRequest(`/api/contest/problems/${id}`);
    } catch {
      return null;
    }
  },

  /**
   * POST /api/contest/submit
   * Submits team answer to backend.
   */
  async submitSolution({ questionId, problemId, chosenOption, language, code }) {
    return await apiRequest('/api/contest/submit', {
      method: 'POST',
      body: JSON.stringify({
        questionId: questionId || problemId,
        chosenOption,
        language,
        code,
      }),
    });
  },

  /**
   * GET /api/contest/leaderboard
   * Fetches standings from backend.
   */
  async getLeaderboard() {
    try {
      const data = await apiRequest('/api/contest/leaderboard');
      return Array.isArray(data) ? data : [];
    } catch {
      return [];
    }
  },

  /**
   * POST /api/team/leave_event
   * Removes current user from team and permanently leaves event.
   */
  async leaveEvent() {
    return await apiRequest('/api/team/leave_event', {
      method: 'POST',
    });
  },

  // -------------------------------------------------------------
  // Organizer & Developer Control Endpoints
  // -------------------------------------------------------------
  async allowContinuation(userId) {
    return await apiRequest(`/api/admin/allow_continuation/${userId}`, {
      method: 'POST',
    });
  },

  async denyContinuation(userId) {
    return await apiRequest(`/api/admin/deny_continuation/${userId}`, {
      method: 'POST',
    });
  },

  async toggleRound(roundNum) {
    return await apiRequest(`/api/admin/toggle_round/${roundNum}`, {
      method: 'POST',
    });
  },

  async toggleVenueCheck() {
    return await apiRequest('/api/admin/toggle_venue_check', {
      method: 'POST',
    });
  },

  async toggleQuestionSelection(qId) {
    return await apiRequest(`/api/admin/toggle_question_selection/${qId}`, {
      method: 'POST',
    });
  },

  async selectTeam(teamId) {
    return await apiRequest(`/api/admin/select_team/${teamId}`, {
      method: 'POST',
    });
  },

  async eliminateTeam(teamId, reason = 'Eliminated by event administrators') {
    return await apiRequest(`/api/admin/eliminate_team/${teamId}`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    });
  },

  async resetTeamStatus(teamId) {
    return await apiRequest(`/api/admin/reset_team_status/${teamId}`, {
      method: 'POST',
    });
  },

  async getRestrictedParticipants() {
    try {
      const data = await apiRequest('/api/admin/restricted_participants');
      return Array.isArray(data) ? data : [];
    } catch {
      return [];
    }
  },
};
