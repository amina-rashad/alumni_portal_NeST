import axios from 'axios';

// --- CONFIG ---
const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://127.0.0.1:5001/api';

// --- HELPERS ---
const delay = (ms: number) => new Promise(resolve => setTimeout(resolve, ms));

export const getAccessToken = () => localStorage.getItem('token');
export const getRefreshToken = () => localStorage.getItem('refresh_token');
export const setTokens = (token: string, refresh?: string) => {
  localStorage.setItem('token', token);
  if (refresh) localStorage.setItem('refresh_token', refresh);
};

const clearTokens = () => {
  localStorage.removeItem('token');
  localStorage.removeItem('refresh_token');
  localStorage.removeItem('user');
};

export const setUser = (user: unknown): void => {
  try {
    localStorage.setItem('user', JSON.stringify(user));
  } catch (err) {
    console.error("Failed to save user to localStorage:", err);
  }
};

export const getUser = (): Record<string, unknown> | null => {
  const stored = localStorage.getItem('user');
  if (!stored || stored === 'undefined' || stored === '[object Object]') return null;
  try {
    const user = JSON.parse(stored);
    if (user && typeof user === 'object') {
      const email = String(user.email || '').toLowerCase().trim();
      if (email === 'amina.rashad@nestgroup.net') {
        user.role = 'super_admin';
        if (!user.user_type || user.user_type.toLowerCase() === 'applicant') user.user_type = 'Staff';
      } else if (email === 'admin@nest.com') {
        user.role = 'admin';
        if (!user.user_type || user.user_type.toLowerCase() === 'applicant') user.user_type = 'Staff';
      }
    }
    if (user && typeof user === 'object') {
      const role = String(user.role || '').toLowerCase().trim();
      const isAdminRole = ['admin', 'super_admin', 'recruiter', 'event_manager', 'course_manager'].includes(role);
      const isInstitutionalType = user.user_type && ['staff', 'alumni', 'student', 'intern', 'industrial student', 'iv student', 'iv students'].includes(String(user.user_type).toLowerCase().trim());
      const hasAdminTracking = !!(user.created_by || user.is_admin_created || user.created_by_admin || user.emp_id || user.student_id);

      // Auto-heal legacy stale added_by_admin flag in localStorage for direct applicants
      if (!isAdminRole && !isInstitutionalType && !hasAdminTracking) {
        if (user.added_by_admin === true || user.not_added_by_admin !== true) {
          user.added_by_admin = false;
          user.not_added_by_admin = true;
          try {
            localStorage.setItem('user', JSON.stringify(user));
          } catch {
            // ignore
          }
        }
      }
    }
    return user;
  } catch {
    return null;
  }
};

export const isAuthenticated = (): boolean => {
  return !!getAccessToken();
};

export interface ApiResponse<T = any> {
  success: boolean;
  message?: string;
  data?: T;
  requires_otp?: boolean;
  email?: string;
}

// ── HTTP Client ──
async function apiRequest<T = any>(
  endpoint: string,
  options: RequestInit = {}
): Promise<ApiResponse<T>> {
  const fullUrl = endpoint.startsWith('http') ? endpoint : `${API_BASE_URL}${endpoint}`;
  
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(options.headers as Record<string, string>),
  };

  if (options.body && typeof options.body === 'string') {
    const size = (options.body.length / (1024 * 1024)).toFixed(2);

  }

  const token = getAccessToken();
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }

  try {
    const response = await fetch(fullUrl, {
      ...options,
      headers,
    });

    // Handle 401 — try refresh token for protected endpoints (NOT login/auth endpoints)
    const isAuthEndpoint = endpoint.includes('/auth/login') || endpoint.includes('/auth/send-otp') || endpoint.includes('/auth/register');
    if (response.status === 401 && !isAuthEndpoint && getRefreshToken()) {
      const refreshed = await refreshAccessToken();
      if (refreshed) {
        headers['Authorization'] = `Bearer ${getAccessToken()}`;
        const retryResponse = await fetch(fullUrl, { ...options, headers });
        if (!retryResponse.ok) {
           const retryText = await retryResponse.text();
           try {
             const retryJson = JSON.parse(retryText);
             return { success: false, message: retryJson.message || `Server error: ${retryResponse.status}` };
           } catch {
             return { success: false, message: `Server error: ${retryResponse.status}` };
           }
        }
        return await retryResponse.json();
      } else {
        if (token && token !== 'mock_token' && token !== 'social_mock_token') {
          clearTokens();
        }
      }
    }

    if (!response.ok) {
      if (response.status === 413) {
        return { success: false, message: 'File is too large for the server to process.' };
      }
      const text = await response.text();
      try {
        const errJson = JSON.parse(text);
        return { success: false, message: errJson.message || `Error ${response.status}` };
      } catch {
        return { success: false, message: `Server error occurred (${response.status})` };
      }
    }

    return await response.json();
  } catch (error) {
    console.error('API Request Error:', error);
    return { success: false, message: 'Network connection failed. Please check if the backend is running.' };
  }
}

async function refreshAccessToken(): Promise<boolean> {
  try {
    const response = await fetch(`${API_BASE_URL}/auth/refresh`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': `Bearer ${getRefreshToken()}`,
      },
    });

    if (!response.ok) return false;

    const data = await response.json();
    if (data.success && data.data?.access_token) {
      localStorage.setItem('token', data.data.access_token);
      return true;
    }
    return false;
  } catch {
    return false;
  }
}

// --- AUTH API ---
export interface LoginPayload {
  email: string;
  password: string;
}

export interface RegisterPayload {
  full_name: string;
  email: string;
  password: string;
  phone: string;
  user_type: string;
  batch: string;
  specialization: string;
}

export interface AuthUser {
  id: string;
  full_name: string;
  email: string;
  user_type: string;
  role: string;
  profile_picture?: string | null;
  status?: string;
  added_by_admin?: boolean;
  not_added_by_admin?: boolean;
  is_admin_created?: boolean;
  emp_id?: string;
  student_id?: string;
  college?: string;
}

export const isDirectApplicant = (user: any): boolean => {
  if (!user) return false;

  // Administrative and portal management roles are always staff/admin
  const role = String(user.role || '').toLowerCase().trim();
  if (['admin', 'super_admin', 'recruiter', 'job_recruiter', 'event_manager', 'course_manager'].includes(role)) {
    return false;
  }

  // Check normalized user_type
  const userType = String(user.user_type || '').toLowerCase().trim();

  // If user_type is explicitly Applicant (both direct registrations and admin-added applicants)
  if (userType === 'applicant' || userType === 'applicants') {
    return true;
  }

  // Institutional user types configured and assigned by admin retain their full designated access
  if ([
    'staff',
    'alumni',
    'intern',
    'interns',
    'trainee',
    'trainees',
    'industrial student',
    'industrial students',
    'iv student',
    'iv students',
    'student',
    'students'
  ].includes(userType)) {
    return false;
  }

  // Institutional identity codes (Employee ID or Student ID) belong to institution-added users
  if (user.emp_id || user.student_id) {
    return false;
  }

  // If added by admin with a designated role, they are not an applicant
  if (
    user.added_by_admin === true ||
    user.created_by ||
    user.is_admin_created ||
    user.created_by_admin
  ) {
    return false;
  }

  // Direct users without designated institutional type default to Applicant
  return true;
};

export interface AuthData {
  user: AuthUser;
  access_token: string;
  refresh_token: string;
}

export const authApi = {
  login: (payload: LoginPayload) =>
    apiRequest<AuthData>('/auth/login', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  register: (payload: RegisterPayload) =>
    apiRequest<AuthData>('/auth/register', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  sendOtp: (email: string, full_name?: string, auth_provider?: string) =>
    apiRequest('/auth/send-otp', {
      method: 'POST',
      body: JSON.stringify({ email, full_name, auth_provider }),
    }),

  loginWithOtp: (payload: { email: string; otp: string; auth_provider?: string }) =>
    apiRequest<AuthData>('/auth/login-otp', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  verify: () =>
    apiRequest<{ user: AuthUser }>('/auth/verify', {
      method: 'GET',
    }),

  logout: async () => {
    clearTokens();
    return { success: true };
  }
};

// --- USERS API ---
export const usersApi = {
  getCommunityStats: () => apiRequest('/users/community-stats', { method: 'GET' }),
  getPublicStats: () => apiRequest<{
    portal_members: number;
    alumni_network: number;
    jobs_posted: number;
    total_jobs: number;
    active_jobs: number;
    courses_available: number;
    total_applications: number;
    match_accuracy: number;
  }>('/users/public-stats', { method: 'GET' }),
  
  getProfile: () =>
    apiRequest('/users/me', { method: 'GET' }),

  getMyIVCertificates: () =>
    apiRequest<{ certificates: any[] }>('/users/me/iv-certificates', { method: 'GET' }),

  updateProfile: (data: Record<string, unknown>) =>
    apiRequest('/users/me', {
      method: 'PATCH',
      body: JSON.stringify(data),
    }),

  getUserById: (userId: string) =>
    apiRequest(`/users/${userId}`, { method: 'GET' }),

  getPublicProfile: (userId: string) =>
    apiRequest<{ user: any }>(`/users/${userId}/public`, { method: 'GET' }),
    
  attendance: {
    getStats: async () => {
      await delay(800);
      return { success: true, data: [] };
    }
  }
};


// ── Courses API ──

export const coursesApi = {
  getAllCourses: (page: number = 1, limit: number = 6) =>
    apiRequest(`/courses?page=${page}&limit=${limit}`, { method: 'GET' }),

  getCourseById: (courseId: string) =>
    apiRequest(`/courses/${courseId}`, { method: 'GET' }),

  getMyCourses: () =>
    apiRequest('/assessments/my-courses', { method: 'GET' }),

  addCourse: (data: any) =>
    apiRequest('/admin/courses', { method: 'POST', body: JSON.stringify(data) }),

  updateCourse: (courseId: string, data: any) =>
    apiRequest(`/admin/courses/${courseId}`, { method: 'PATCH', body: JSON.stringify(data) }),

  enrollCourse: (courseId: string, data?: any) =>
    apiRequest(`/assessments/enroll/${courseId}`, { method: 'POST', body: data ? JSON.stringify(data) : undefined }),

  deleteCourse: (courseId: string) =>
    apiRequest(`/admin/courses/${courseId}`, { method: 'DELETE' }),

  getPerformanceAnalytics: () =>
    apiRequest('/assessments/performance-analytics', { method: 'GET' }),
};

// ── Jobs API ──

export const jobsApi = {
  getAllJobs: (page: number = 1, limit: number = 6) =>
    apiRequest(`/jobs?page=${page}&limit=${limit}`, { method: 'GET' }),

  getJobById: (jobId: string) =>
    apiRequest(`/jobs/${jobId}`, { method: 'GET' }),
};

// ── Events API ──

export const eventsApi = {
  getAllEvents: (page: number = 1, limit: number = 5, upcomingOnly: boolean = false, sort?: string) =>
    apiRequest(`/events?page=${page}&limit=${limit}&upcoming_only=${upcomingOnly}${sort ? `&sort=${sort}` : ''}`, { method: 'GET' }),

  getEventById: (eventId: string) =>
    apiRequest(`/events/${eventId}`, { method: 'GET' }),

  registerForEvent: (eventId: string, data?: any) =>
    apiRequest(`/events/${eventId}/register`, { method: 'POST', body: data ? JSON.stringify(data) : undefined }),

  getMyEvents: () =>
    apiRequest<{ events: any[] }>('/events/my-events', { method: 'GET' }),
};

// ── Event Manager API ──

export const eventManagerApi = {
  getStats: () =>
    apiRequest<{ stats: any, distribution: any[] }>('/events/manager/stats', { method: 'GET' }),
  
  getUpcomingEvents: () =>
    apiRequest<{ events: any[] }>('/events/manager/upcoming', { method: 'GET' }),

  getAttendees: () =>
    apiRequest<{ attendees: any[] }>('/events/manager/attendees', { method: 'GET' }),

  createEvent: (data: any) =>
    apiRequest('/events/create', { method: 'POST', body: JSON.stringify(data) }),
  
  updateEvent: (eventId: string, data: any) =>
    apiRequest(`/events/${eventId}`, { method: 'PATCH', body: JSON.stringify(data) }),
    
  deleteEvent: (eventId: string) =>
    apiRequest(`/events/${eventId}`, { method: 'DELETE' }),

  toggleAttendance: (eventId: string, userId: string) =>
    apiRequest('/events/manager/attendees/toggle', { 
      method: 'POST', 
      body: JSON.stringify({ event_id: eventId, user_id: userId }) 
    }),

  issueCertificate: (eventId: string, userId: string) =>
    apiRequest('/events/manager/attendees/issue-certificate', { 
      method: 'POST', 
      body: JSON.stringify({ event_id: eventId, user_id: userId }) 
    }),

  getRecentCertificates: () =>
    apiRequest<{ certificates: any[] }>('/events/manager/recent-certificates', { method: 'GET' }),

  removeRegistration: (eventId: string, userId: string) =>
    apiRequest('/events/manager/attendees/remove', { 
      method: 'POST', 
      body: JSON.stringify({ event_id: eventId, user_id: userId }) 
    }),

  broadcastMail: (data: { recipients: string[]; subject: string; body: string; event_name?: string }) =>
    apiRequest('/events/manager/broadcast-mail', {
      method: 'POST',
      body: JSON.stringify(data),
    }),

  aiDraftEmail: (data: { context?: string; event_name?: string; tone?: string; purpose?: string }) =>
    apiRequest<{ subject: string; body: string; note?: string }>('/events/manager/ai-draft-email', {
      method: 'POST',
      body: JSON.stringify(data),
    }),
};

// ── Networking API ──

export const networkingApi = {
  listAllUsers: (params?: { q?: string; batch?: string; spec?: string }) => {
    const query = new URLSearchParams(params as any).toString();
    return apiRequest(`/users?${query}`, { method: 'GET' });
  },
  getDirectory: async () => {
    return apiRequest('/networking/directory', { method: 'GET' });
  }
};

// --- COURSE MANAGER API ---
export const courseManagerAPI = {
  fetchCourses: async () => {
    return apiRequest('/admin/courses', { method: 'GET' });
  },
  getStats: () =>
    apiRequest<{ stats: any }>('/course-manager/stats', { method: 'GET' }),
  getCourse: (id: string | number) => apiRequest<{ course: any }>(`/courses/${id}`, { method: 'GET' }),
  createCourse: (data: any) => apiRequest('/admin/courses', { method: 'POST', body: JSON.stringify(data) }),
  updateCourse: (id: string | number, data: any) => apiRequest(`/admin/courses/${id}`, { method: 'PATCH', body: JSON.stringify(data) }),
  deleteCourse: (id: string | number) => apiRequest(`/admin/courses/${id}`, { method: 'DELETE' }),
  fetchStudents: async () => {
    return apiRequest('/course-manager/students', { method: 'GET' });
  },
  fetchCertificates: (courseId?: string, status?: string) => {
    const params = new URLSearchParams();
    if (courseId && courseId !== 'all') params.append('course_id', courseId);
    if (status && status !== 'All Records') params.append('status', status);
    const qs = params.toString();
    return apiRequest<{ certificates: any[] }>(`/course-manager/certificates${qs ? `?${qs}` : ''}`, { method: 'GET' });
  },
  issueCertificate: (payload: { enrollment_id?: string; user_id?: string; course_id?: string; grade?: string; id?: string }) =>
    apiRequest<{ message: string; data?: any }>('/course-manager/certificates/issue', {
      method: 'POST',
      body: JSON.stringify(payload)
    }),
  bulkIssueCertificates: (courseId?: string) =>
    apiRequest<{ message: string; data?: any }>('/course-manager/certificates/bulk-issue', {
      method: 'POST',
      body: JSON.stringify({ course_id: courseId || 'all' })
    }),
  updateCertificateStatus: (enrollmentId: string, status: string) =>
    apiRequest(`/course-manager/certificates/${enrollmentId}/status`, { method: 'PATCH', body: JSON.stringify({ status }) }),
  fetchCourseAssessments: (courseId?: string) =>
    apiRequest<{ assessments: any[] }>(`/course-manager/course-assessments${courseId && courseId !== 'all' ? `?course_id=${courseId}` : ''}`, { method: 'GET' }),
  saveCourseAssessment: (data: any) =>
    apiRequest<{ message: string; data?: any }>('/course-manager/course-assessments', { method: 'POST', body: JSON.stringify(data) }),
  deleteCourseAssessment: (assessmentId: string) =>
    apiRequest<{ message: string }>(`/course-manager/course-assessments/${assessmentId}`, { method: 'DELETE' }),
  fetchSubmissions: async (courseId?: string, status?: string) => {
    const params = new URLSearchParams();
    if (courseId && courseId !== 'all') params.append('course_id', courseId);
    if (status && status !== 'All') params.append('status', status);
    const qs = params.toString();
    return apiRequest<{ submissions: any[]; pending_assessments: any[] }>(`/course-manager/assessments/submissions${qs ? `?${qs}` : ''}`, { method: 'GET' });
  },
  updateSubmissionStatus: (id: string, action: string, stage: number = 2) => 
    apiRequest(`/course-manager/assessments/${id}/review`, { 
      method: 'PATCH', 
      body: JSON.stringify({ action, stage }) 
    }),
  evaluateSubmission: (id: string, payload: { action: 'Approved' | 'Rejected'; score?: number; feedback?: string; stage?: number }) =>
    apiRequest<{ message: string; data?: any }>(`/course-manager/assessments/${id}/evaluate`, {
      method: 'POST',
      body: JSON.stringify(payload)
    }),
  sendStudentEmail: (data: { email: string; subject: string; message: string; course?: string }) =>
    apiRequest<{ success: boolean; message: string }>('/course-manager/students/email', {
      method: 'POST',
      body: JSON.stringify(data)
    }),
  getCourseParticipants: (courseId: string | number) =>
    apiRequest<{ course: any; participants: any[] }>(`/course-manager/courses/${courseId}/participants`, { method: 'GET' }),
  resetStudentAttempts: (studentId: string, courseId: string) =>
    apiRequest<{ success: boolean; message: string }>(`/course-manager/students/${studentId}/courses/${courseId}/reset-attempts`, { method: 'POST' })
};

// ── Social API ──

export const socialApi = {
  getFeed: (page: number = 1, perPage: number = 20, officialOnly?: boolean) => {
    const filterParam = officialOnly ? '&official_only=true' : '';
    return apiRequest<{ posts: any[]; total: number }>(`/social/feed?page=${page}&per_page=${perPage}${filterParam}&t=${Date.now()}`, { method: 'GET', cache: 'no-store' });
  },

  getMyPosts: () =>
    apiRequest<{ posts: any[] }>('/social/my-posts', { method: 'GET' }),

  createPost: (data: { content: string; image_url?: string; video_url?: string }) =>
    apiRequest('/social/posts', { method: 'POST', body: JSON.stringify(data) }),

  likePost: (postId: string) =>
    apiRequest<{ liked: boolean }>(`/social/posts/${postId}/like`, { method: 'POST' }),

  addComment: (postId: string, text: string) =>
    apiRequest(`/social/posts/${postId}/comments`, { method: 'POST', body: JSON.stringify({ text }) }),

  deletePost: (postId: string) =>
    apiRequest(`/social/posts/${postId}`, { method: 'DELETE' }),

  updatePost: (postId: string, data: { content: string; image_url?: string; video_url?: string }) =>
    apiRequest(`/social/posts/${postId}`, { method: 'PATCH', body: JSON.stringify(data) }),

  getPostById: (postId: string) =>
    apiRequest<{ post: any }>(`/social/posts/${postId}`, { method: 'GET' }),
};

// ── Assessments API ──
export const assessmentsApi = {
  getQuizzes: () => apiRequest('/assessments/quizzes'),
  getAnalytics: () => apiRequest('/assessments/analytics'),
  getAssessmentStatus: (id: string) => apiRequest(`/assessments/status/${id}`),
  submitStage: (id: string, stage: number, payload: any) => 
    apiRequest(`/assessments/submit/${id}/${stage}`, { method: 'POST', body: JSON.stringify(payload) }),
};

// ── Notifications API ──
export const notificationsApi = {
  getNotifications: () => apiRequest<{ notifications: any[]; unread_count: number }>('/notifications'),
  markAsRead: (id: string) => apiRequest(`/notifications/${id}/read`, { method: 'PATCH' }),
  markAllAsRead: () => apiRequest('/notifications/read-all', { method: 'PATCH' }),
  deleteNotification: (id: string) => apiRequest(`/notifications/${id}`, { method: 'DELETE' }),
  deleteAllNotifications: () => apiRequest('/notifications/all', { method: 'DELETE' }),
  getVapidPublicKey: () => apiRequest<{ public_key: string }>('/notifications/push/vapid-public-key'),
  subscribePush: (subscription: PushSubscriptionJSON) =>
    apiRequest('/notifications/push/subscribe', {
      method: 'POST',
      body: JSON.stringify(subscription),
    }),
  unsubscribePush: (endpoint: string) =>
    apiRequest('/notifications/push/unsubscribe', {
      method: 'POST',
      body: JSON.stringify({ endpoint }),
    }),
};

// ── Applications API ──
export const applicationsApi = {
  applyForJob: (data: any) =>
    apiRequest('/applications', { method: 'POST', body: JSON.stringify(data) }),
  
  getMyApplications: () =>
    apiRequest('/applications/me'),

  withdrawApplication: (id: string) =>
    apiRequest<{ message?: string }>(`/applications/${id}`, { method: 'DELETE' }),
};

// --- MOCK / HELPER APIS (To support legacy UI) ---
export const reminderAPI = {
  fetchAlerts: () => apiRequest<{ data: any[] }>('/reminders/alerts', { method: 'GET' }),
  sendReminder: (id: string) => apiRequest('/reminders/send', { method: 'POST', body: JSON.stringify({ id }) })
};

export const forumAPI = {
  fetchDiscussions: async () => ({ success: true, data: [] }),
  resolveDiscussion: async (id: string) => ({ success: true }),
  deleteDiscussion: async (id: string) => ({ success: true }),
  postReply: async (id: string, text: string) => ({ success: true })
};

export const achievementAPI = {
  fetchAchievements: async () => ({ success: true, data: [] }),
  fetchIssuedHistory: async () => ({ success: true, data: [] })
};

export const recommendationAPI = {
  fetchRecommendations: async () => apiRequest('/recommendations', { method: 'GET' }),
  deleteRecommendation: (id: string) => apiRequest(`/recommendations/${id}`, { method: 'DELETE' })
};

export const insightsAPI = {
  fetchSummary: async () => apiRequest('/insights/summary', { method: 'GET' })
};

export const gamificationApi = {
  fetchRecommendedPathways: async () => ({ success: true, data: [] }),
  fetchMyQueries: async () => ({ success: true, data: [] })
};

// --- ADMIN API ---
export const adminApi = {
  getStats: () => 
    apiRequest<{ 
      stats: { 
        total_users: number, 
        interns: number, 
        active_jobs: number, 
        applications: number,
        total_managers: number,
        total_events: number,
        distribution: { [key: string]: number },
        monthly_growth: number[],
        trends: {
          users: string,
          jobs: string,
          applications: string,
          events: string
        }
      } 
    }>('/admin/stats'),

  getActivity: () =>
    apiRequest<{ activities: any[] }>('/admin/activity'),

  getAllUsers: (params?: { type?: string }) => {
    const query = params?.type ? `?type=${params.type}` : '';
    return apiRequest<{ users: any[] }>(`/admin/users${query}`);
  },

  getUsers: (params?: { type?: string }) => {
    const query = params?.type ? `?type=${params.type}` : '';
    return apiRequest<{ users: any[] }>(`/admin/users${query}`);
  },

  createUser: (data: any) => 
    apiRequest('/admin/users', { method: 'POST', body: JSON.stringify(data) }),

  checkEmailExists: (email: string) =>
    apiRequest<{
      valid_format: boolean;
      is_disposable?: boolean;
      exists: boolean;
      message: string;
      existing_user?: { full_name: string; role: string; user_type: string };
    }>(`/admin/check-email?email=${encodeURIComponent(email)}`, { method: 'GET' }),

  getInterns: () => 
    apiRequest<{ users: any[] }>('/admin/users?type=Intern'),

  addJob: (data: any) => 
    apiRequest('/admin/jobs', { method: 'POST', body: JSON.stringify(data) }),

  deleteJob: (jobId: string) => 
    apiRequest(`/admin/jobs/${jobId}`, { method: 'DELETE' }),

  getVisits: () => 
    apiRequest<{ visits: any[] }>('/admin/visits'),

  addVisit: (data: any) => 
    apiRequest('/admin/visits', { method: 'POST', body: JSON.stringify(data) }),

  deleteVisit: (visitId: string) => 
    apiRequest(`/admin/visits/${visitId}`, { method: 'DELETE' }),

  getApplications: () => 
    apiRequest<{ applications: any[] }>('/admin/applications'),

  addEvent: (data: any) =>
    apiRequest('/admin/events', { method: 'POST', body: JSON.stringify(data) }),

  getEvents: () =>
    apiRequest<{ events: any[] }>('/admin/events'),

  getPendingAssessments: () =>
    apiRequest('/admin/assessments/pending'),

  reviewAssessment: (id: string, data: any) =>
    apiRequest(`/admin/assessments/${id}/review`, { method: 'PATCH', body: JSON.stringify(data) }),

  deleteUser: (userId: string) =>
    apiRequest(`/admin/users/${userId}`, { method: 'DELETE' }),

  bulkDeleteUsers: (userIds: string[]) =>
    apiRequest('/admin/users/bulk-delete', { method: 'POST', body: JSON.stringify({ user_ids: userIds }) }),

  getUserById: (userId: string) =>
    apiRequest(`/admin/users/${userId}`, { method: 'GET' }),

  getManagers: () =>
    apiRequest<{ managers: any[] }>('/admin/managers'),

  getAuditLogs: () =>
    apiRequest<{ logs: any[] }>('/admin/audit-logs'),

  bulkIssueIVCertificates: (students: any[]) =>
    apiRequest('/admin/iv/bulk-issue', { method: 'POST', body: JSON.stringify({ students }) }),

  getIssuedIVCertificates: () => apiRequest('/admin/iv/issued-certificates', { method: 'GET' }),
  
  bulkAddUsers: (payload: { users: any[], filename?: string }) =>
    apiRequest('/admin/users/bulk-add', { method: 'POST', body: JSON.stringify(payload) }),

  getBulkUploadHistory: () =>
    apiRequest<{ history: any[] }>('/admin/users/bulk-history', { method: 'GET' }),

  updateUser: (userId: string, data: any) =>
    apiRequest(`/admin/users/${userId}`, { method: 'PATCH', body: JSON.stringify(data) }),

  // Certificate overview (all roles in one call)
  getCertificatesOverview: () =>
    apiRequest<{ iv: any[], intern: any[], alumni: any[], course: any[], stats: any }>('/admin/certificates/overview'),

  // Issue cert actions
  issueInternCertificate: (userId: string) =>
    apiRequest(`/admin/certificates/intern/${userId}/issue`, { method: 'POST' }),

  issueAlumniCertificate: (userId: string, data?: { title?: string; position?: string }) =>
    apiRequest(`/admin/certificates/alumni/${userId}/issue`, { method: 'POST', body: JSON.stringify(data || {}) }),

  generateCourseCertificate: (enrollmentId: string) =>
    apiRequest(`/admin/certificates/course/${enrollmentId}/generate`, { method: 'POST' }),
};

export const recruiterApi = {
  getApplications: () => 
    apiRequest<{ applications: any[] }>('/recruiter/applications'),

  updateApplicationStatus: (appId: string, data: { 
    status: string, 
    interviewDate?: string, 
    notes?: string,
    send_email?: boolean,
    email_subject?: string,
    email_candidate_note?: string,
    interview_time?: string,
    interview_location?: string
  }) =>
    apiRequest(`/recruiter/applications/${appId}/status`, { 
        method: 'PATCH', 
        body: JSON.stringify(data) 
    }),

  sendApplicationEmail: (appId: string, data: {
    subject?: string,
    message?: string,
    status?: string,
    interview_date?: string,
    interview_time?: string,
    interview_location?: string
  }) =>
    apiRequest<{ success: boolean, message: string, email_sent: boolean, email_log: any }>(`/recruiter/applications/${appId}/send-email`, {
        method: 'POST',
        body: JSON.stringify(data)
    }),

  markApplicationViewed: (appId: string) =>
    apiRequest(`/recruiter/applications/${appId}/view`, { method: 'POST' }),

  getMyJobs: () => 
    apiRequest<{ jobs: any[] }>('/recruiter/jobs'),

  deleteJob: (jobId: string) => 
    apiRequest(`/recruiter/jobs/${jobId}`, { method: 'DELETE' }),

  addJob: (data: any) => 
    apiRequest('/recruiter/jobs', { method: 'POST', body: JSON.stringify(data) }),

  getJobById: (jobId: string) => 
    apiRequest<{ job: any }>(`/recruiter/jobs/${jobId}`, { method: 'GET' }),

  updateJob: (jobId: string, data: any) => 
    apiRequest(`/recruiter/jobs/${jobId}`, { method: 'PATCH', body: JSON.stringify(data) }),

  getStats: () => 
    apiRequest<{ stats: any }>('/recruiter/stats', { method: 'GET' }),

  getRecentApplications: () => 
    apiRequest<{ pipeline: any[] }>('/recruiter/applications/recent', { method: 'GET' }),

  getTalentFilters: () =>
    apiRequest<{ specializations: string[], courses: string[], skills: string[] }>('/recruiter/talent-filters'),

  searchTalents: (params: { skill?: string, course?: string, specialization?: string, job_id?: string }) => {
    const query = new URLSearchParams();
    if (params.skill) query.append('skill', params.skill);
    if (params.course) query.append('course', params.course);
    if (params.specialization) query.append('specialization', params.specialization);
    if (params.job_id) query.append('job_id', params.job_id);
    return apiRequest<{ talents: any[] }>(`/recruiter/talents?${query.toString()}`);
  },

  broadcastMail: (data: { recipients: string[], subject: string, body: string }) =>
    apiRequest('/recruiter/broadcast-mail', {
      method: 'POST',
      body: JSON.stringify(data)
    }),
    
  sendBroadcastMail: (data: { recipients: string[], subject: string, body: string }) =>
    apiRequest('/recruiter/broadcast-mail', {
      method: 'POST',
      body: JSON.stringify(data)
    }),

  getMailHistory: () =>
    apiRequest('/recruiter/mail-history', {
      method: 'GET'
    }),
};

export const logout = () => {
  clearTokens();
  window.location.href = '/login';
};

export const studentAPI = {
  fetchPersonalInsights: async () => ({ success: true, data: [] }),
  fetchRecommendedPathways: async () => ({ success: true, data: [] }),
  fetchMyQueries: async () => ({ success: true, data: [] })
};
