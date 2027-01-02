
import { CurrentUser, ConfigItem, Task, LogMessage, ChaoxingCourse, ChaoxingClass, ChaoxingAssignment, ChaoxingRefreshStatus, TaskResult, CrawlJob, CrawlJobRequest, CrawlItem, TaskProgress, DataStudentSummary, DataStudentDetail, PlagiarismPenalty, PlagiarismReviewDecision, PlagiarismReviewResponse, PlagiarismReviewListItem, PlagiarismReviewDetail } from '../types';

import type {
  RubricResponse, RubricNotes, RubricStatus, RubricUpdate,
  AssignmentScoresResponse, DashboardMetrics, ScoreOverride, StorageCleanupRequest,
  StorageCleanupResult, StorageStats, TrendDays,
} from '../types';

// Configuration
// 运行时注入优先，便于同一份前端产物部署到不同后端地址。
const runtimeApiBase = (window as typeof window & { __API_BASE__?: string }).__API_BASE__;
const API_BASE = runtimeApiBase || import.meta.env.VITE_API_BASE || ''; 

const TOKEN_KEY = 'autograde.access_token:' + API_BASE;
let unauthorizedHandler: (() => void) | undefined;
let sessionVersion = 0;
let memoryToken: string | null = null;
let storageAvailable = true;

const getToken = () => {
  if (!storageAvailable) return memoryToken;
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return memoryToken;
  }
};

const setToken = (token: string | null) => {
  sessionVersion++;
  memoryToken = token;
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    storageAvailable = false;
    // Storage may be blocked. Keep this tab usable with the in-memory token.
  }
};

export class UnauthorizedError extends Error {}

export class RubricValidationError extends Error {
  constructor(message: string, readonly questions: Record<string, string>) {
    super(message);
  }
}

const request = async (path: string, init: RequestInit = {}) => {
  const version = sessionVersion;
  const token = getToken();
  const headers = new Headers(init.headers);
  if (token) headers.set('Authorization', 'Bearer ' + token);
  if (typeof init.body === 'string') headers.set('Content-Type', 'application/json');
  const res = await fetch(API_BASE + path, { ...init, headers, credentials: 'include' });
  if (res.status === 401) {
    // A late failure from a previous session must not sign out a new login.
    if (version === sessionVersion && token === getToken()) {
      setToken(null);
      unauthorizedHandler?.();
    }
    throw new UnauthorizedError('登录已失效，请重新登录');
  }
  return res;
};

const handleResponse = async (res: Response) => {
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    if (res.status === 403) throw new Error('权限不足，请联系管理员。');
    const detail = Array.isArray(err.detail) ? err.detail.map((item: { msg: string }) => item.msg).join('、') : err.detail;
    if (res.status === 422 && Array.isArray(err.detail) && res.url.includes('/rubric')) {
      const questions: Record<string, string> = {};
      for (const { loc, msg } of err.detail) {
        const index = loc?.indexOf('questions') ?? -1;
        if (index >= 0 && loc[index + 1]) questions[loc[index + 1]] = msg;
      }
      throw new RubricValidationError(detail, questions);
    }
    throw new Error(detail || err.message || `API 错误: ${res.status}`);
  }
  return res.json();
};

const normalizeStudentNames = (value: unknown): string[] => {
  const rawItems = Array.isArray(value) ? value : [value];
  const names = rawItems.flatMap((item) => String(item ?? '').split(/[\n,，、\s]+/));
  return Array.from(new Set(names.map(name => name.trim()).filter(Boolean)));
};

const flattenConfigGroups = (data: unknown): ConfigItem[] => {
  const groups = data as Record<string, ConfigItem[]>;
  return Object.values(groups).flat();
};

const rubricPath = (id: string) => `/assignments/${encodeURIComponent(id)}/rubric`;

export const api = {
  async rubricStatuses(ids: string[], signal?: AbortSignal): Promise<Record<string, RubricStatus>> {
    const batches = [];
    for (let i = 0; i < ids.length; i += 100) {
      const query = new URLSearchParams();
      ids.slice(i, i + 100).forEach(id => query.append('assignment_ids', id));
      batches.push(request(`/assignments/rubric-statuses?${query}`, { signal, cache: 'no-store' }).then(handleResponse));
    }
    return Object.assign({}, ...await Promise.all(batches));
  },

  getRubric: (id: string, signal: AbortSignal): Promise<RubricResponse> =>
    request(rubricPath(id), { signal, cache: 'no-store' }).then(handleResponse),

  prepareRubric: (id: string, body: RubricNotes & { reuse_from?: string }): Promise<RubricResponse> =>
    request(rubricPath(id) + '/prepare', { method: 'POST', body: JSON.stringify(body) }).then(handleResponse),

  updateRubric: (id: string, body: RubricUpdate): Promise<RubricResponse> =>
    request(rubricPath(id), { method: 'PUT', body: JSON.stringify(body) }).then(handleResponse),

  transitionRubric: (id: string, action: 'lock' | 'unlock', expected_updated_at: string): Promise<RubricResponse> =>
    request(rubricPath(id) + '/' + action, { method: 'POST', body: JSON.stringify({ expected_updated_at }) }).then(handleResponse),

  // --- Auth ---
  setUnauthorizedHandler: (handler?: () => void) => {
    unauthorizedHandler = handler;
  },

  onTokenChange: (onChange: () => void) => {
    const handleStorage = (event: StorageEvent) => {
      if (event.key !== TOKEN_KEY && event.key !== null) return;
      sessionVersion++;
      onChange();
    };
    window.addEventListener('storage', handleStorage);
    return () => window.removeEventListener('storage', handleStorage);
  },

  login: async (username: string, password: string) => {
    const res = await request('/token', {
      method: 'POST',
      body: new URLSearchParams({ username, password }),
    });
    const data = await handleResponse(res);
    if (!data.access_token) throw new Error('登录响应缺少凭据');
    setToken(data.access_token);
    return data;
  },

  getMe: async (signal?: AbortSignal): Promise<CurrentUser> => {
    return request('/auth/me', { signal, cache: 'no-store' }).then(handleResponse);
  },

  logout: async () => {
    try {
      await request('/auth/logout', { method: 'POST' }).then(handleResponse);
    } finally {
      setToken(null);
    }
  },

  // --- Configs ---
  getConfigs: async (): Promise<ConfigItem[]> => {
    const data = await request('/configs/').then(handleResponse);
    return flattenConfigGroups(data);
  },

  updateConfigs: async (configs: ConfigItem[]) => {
    const payload = configs.map(({ key, value }) => ({ key, value }));
    return await request('/configs/', {
      method: 'PUT',
      body: JSON.stringify(payload)
    }).then(handleResponse);
  },

  getPlagiarismExemptStudents: async (): Promise<string[]> => {
    const data = await request('/configs/').then(handleResponse);
    const config = flattenConfigGroups(data).find(item => item.key === 'plagiarism_exempt_students');
    return normalizeStudentNames(config?.value ?? []);
  },

  updatePlagiarismExemptStudents: async (students: string[]) => {
    return await request('/configs/', {
      method: 'PUT',
      body: JSON.stringify([
        {
          key: 'plagiarism_exempt_students',
          value: normalizeStudentNames(students),
        },
      ]),
    }).then(handleResponse);
  },

  getDashboardMetrics: (days: TrendDays, signal?: AbortSignal): Promise<DashboardMetrics> =>
    request(`/dashboard/metrics?days=${days}`, { signal, cache: 'no-store' }).then(handleResponse),

  getAssignmentScores: (id: string, signal?: AbortSignal): Promise<AssignmentScoresResponse> =>
    request(`/assignments/${encodeURIComponent(id)}/scores`, { signal, cache: 'no-store' }).then(handleResponse),

  updateAssignmentScores: (id: string, overrides: ScoreOverride[]): Promise<AssignmentScoresResponse> =>
    request(`/assignments/${encodeURIComponent(id)}/scores`, {
      method: 'PUT', body: JSON.stringify({ overrides }),
    }).then(handleResponse),

  getStorageStats: (signal?: AbortSignal): Promise<StorageStats> =>
    request('/storage/stats', { signal, cache: 'no-store' }).then(handleResponse),

  cleanupStorage: (options: StorageCleanupRequest): Promise<StorageCleanupResult> =>
    request('/storage/cleanup', {
      method: 'POST', body: JSON.stringify(options),
    }).then(handleResponse),

  // --- Tasks ---
  getTasks: async (options?: { skip?: number; limit?: number }): Promise<Task[]> => {
    const params = new URLSearchParams();
    if (options?.skip !== undefined) params.set('skip', String(options.skip));
    if (options?.limit !== undefined) params.set('limit', String(options.limit));
    const suffix = params.toString() ? `?${params.toString()}` : '';
    return await request(`/tasks${suffix}`).then(handleResponse);
  },

  createTask: async (type: 'crawl' | 'grade', assignmentId?: string, options?: { auto_approve?: boolean; rubric_id?: string }) => {
    return await request('/tasks/', {
      method: 'POST',
      body: JSON.stringify({ type, assignment_id: assignmentId || undefined, ...options })
    }).then(handleResponse);
  },

  stopTask: async (id: string) => {
    return await request(`/tasks/${id}/cancel`, {
      method: 'POST',
    }).then(handleResponse);
  },

  resumeTask: async (id: string) => {
    return await request(`/tasks/${id}/resume`, {
      method: 'POST',
    }).then(handleResponse);
  },
  
  retryTask: async (id: string) => {
    return await request(`/tasks/${id}/retry`, {
      method: 'POST',
    }).then(handleResponse);
  },

  deleteTask: async (id: string) => {
    const res = await request(`/tasks/${id}`, {
      method: 'DELETE',
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || err.message || `API 错误: ${res.status}`);
    }
    return { ok: true };
  },

  getTaskResults: async (id: string): Promise<TaskResult> => {
    return await request(`/tasks/${id}/results`).then(handleResponse);
  },

  getTaskProgress: async (id: string): Promise<TaskProgress> => {
    return await request(`/tasks/${id}/progress`).then(handleResponse);
  },

  downloadTaskResults: async (id: string) => {
    const res = await request(`/tasks/${id}/results/download`);
    if (!res.ok) throw new Error('下载失败');
    const blob = await res.blob();
    const downloadUrl = window.URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = downloadUrl;
    a.download = `task-${id}-results.zip`;
    document.body.appendChild(a);
    a.click();
    a.remove();
  },
  
  clearTaskLogs: async (id: string) => {
     return await request(`/tasks/${id}/logs`, {
         method: 'DELETE',
     }).then(handleResponse);
  },
  
  downloadTaskLogs: async (id: string) => {
     const res = await request(`/tasks/${id}/logs/download`);
     if(!res.ok) throw new Error('下载日志失败');
     const blob = await res.blob();
     const url = window.URL.createObjectURL(blob);
     const a = document.createElement('a');
     a.href = url;
     a.download = `task-${id}.log`;
     a.click();
  },

  // --- Real SSE Log Streaming ---
  subscribeLogs: (taskId: string, callback: (log: LogMessage) => void) => {
    const controller = new AbortController();

    request(`/tasks/${taskId}/logs`, {
      headers: {
        'Accept': 'text/event-stream'
      },
      signal: controller.signal
    }).then(async (response) => {
      if (!response.ok) {
        throw new Error(`日志接口错误: ${response.status}`);
      }

      const reader = response.body?.getReader();
      const decoder = new TextDecoder();
      if (!reader) return;

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        
        const chunk = decoder.decode(value);
        const lines = chunk.split('\n');
        
        for (const line of lines) {
          if (line.startsWith('data: ')) {
            const data = line.slice(6).trim();
            if (!data) continue;
            
            let level: LogMessage['level'] = 'INFO';
            let message = data;
            const match = data.match(/^\d{4}-\d{2}-\d{2}.*? - (INFO|WARNING|ERROR|WARN) - (.*)$/);
            if (match) {
              const rawLevel = match[1];
              if (rawLevel === 'WARNING' || rawLevel === 'WARN') level = 'WARN';
              else if (rawLevel === 'ERROR') level = 'ERROR';
              else level = 'INFO';
              message = match[2] || '';
            }
            
            callback({
              timestamp: new Date().toISOString(),
              level,
              message,
            });
          }
        }
      }
    }).catch(err => {
      if (err.name !== 'AbortError' && !(err instanceof UnauthorizedError)) {
        console.error('SSE Error:', err);
        callback({ timestamp: new Date().toISOString(), level: 'ERROR', message: '日志连接中断' });
      }
    });

    return () => controller.abort();
  },

  // --- Chaoxing API ---
  cxLoginPassword: async (username: string, password: string) => {
    return await request('/chaoxing/session/password', {
      method: 'POST',
      body: JSON.stringify({ username, password })
    }).then(handleResponse);
  },
  
  cxGetQRCode: async () => {
    return await request('/chaoxing/session/qr').then(handleResponse);
  },
  
  cxCheckQRCode: async (qr_id: string) => {
     return await request('/chaoxing/session/qr/confirm', {
         method: 'POST',
         body: JSON.stringify({ qr_id })
     }).then(handleResponse);
  },

  cxLogout: async () => {
     return await request('/chaoxing/session', {
         method: 'DELETE',
     }).then(handleResponse);
  },

  cxGetCourses: async (): Promise<ChaoxingCourse[]> => {
     return await request('/courses').then(handleResponse);
  },

  cxRefreshChaoxing: async (): Promise<ChaoxingRefreshStatus> => {
     return await request('/chaoxing/refresh', {
         method: 'POST',
     }).then(handleResponse);
  },
  cxGetRefreshStatus: async (): Promise<ChaoxingRefreshStatus> => {
     return await request('/chaoxing/refresh').then(handleResponse);
  },

  cxGetClasses: async (courseId: string): Promise<ChaoxingClass[]> => {
     return await request(`/courses/${courseId}/classes`).then(handleResponse);
  },

  cxGetAssignments: async (classId: string): Promise<ChaoxingAssignment[]> => {
     const data = await request(`/classes/${classId}/assignments`).then(handleResponse);
     return data.map((d: any) => ({
         ...d,
         name: d.title || d.name,
         class_id: d.class_id,
         publish_time: d.publish_time || d.start_time
     }));
  },

  cxCreateCrawlJob: async (selection: CrawlJobRequest['selection']) => {
     return await request('/crawl/jobs', {
         method: 'POST',
         body: JSON.stringify({ selection })
     }).then(handleResponse);
  },
  
  cxGetCrawlJobs: async (): Promise<CrawlJob[]> => {
      return await request('/crawl/jobs').then(handleResponse);
  },

  cxGetCrawlJobProgress: async (jobId: string): Promise<{ percent: number }> => {
      return await request(`/crawl/jobs/${jobId}/progress`).then(handleResponse);
  },

  cxGetCrawlJobItems: async (jobId: string): Promise<CrawlItem[]> => {
      return await request(`/crawl/jobs/${jobId}/items`).then(handleResponse);
  },

  // --- Data Browser ---
  dataGetCourses: async (): Promise<ChaoxingCourse[]> => {
     return await request('/data/courses').then(handleResponse);
  },

  dataGetClasses: async (courseId: string): Promise<ChaoxingClass[]> => {
     return await request(`/data/courses/${courseId}/classes`).then(handleResponse);
  },

  dataGetAssignments: async (classId: string): Promise<ChaoxingAssignment[]> => {
     const data = await request(`/data/classes/${classId}/assignments`).then(handleResponse);
     return data.map((d: any) => ({
         ...d,
         name: d.title || d.name,
         class_id: d.class_id,
         publish_time: d.publish_time || d.start_time
     }));
  },

  uploadAssignmentTemplate: async (assignmentId: string) => {
     return await request(`/assignments/${assignmentId}/upload-template`, {
       method: 'POST',
     }).then(handleResponse);
  },
  uploadAssignmentTemplates: async (
    assignmentIds: string[],
    plagiarismPenalties?: Record<string, PlagiarismPenalty>,
    plagiarismReviewId?: string | null,
  ) => {
     return await request('/assignments/upload-templates', {
       method: 'POST',
       body: JSON.stringify({
         assignment_ids: assignmentIds,
         plagiarism_penalties: plagiarismPenalties || {},
         plagiarism_review_id: plagiarismReviewId || undefined,
       }),
     }).then(handleResponse);
  },

  reviewPlagiarismGroups: async (assignmentIds: string[], imageSimilarity = false): Promise<PlagiarismReviewResponse> => {
     return await request('/assignments/plagiarism-review', {
       method: 'POST',
       body: JSON.stringify({ assignment_ids: assignmentIds, image_similarity: imageSimilarity }),
     }).then(handleResponse);
  },

  savePlagiarismReviewDecision: async (
    reviewId: string,
    decision: PlagiarismReviewDecision,
  ) => {
     return await request(`/assignments/plagiarism-review/${reviewId}/decision`, {
       method: 'POST',
       body: JSON.stringify(decision),
     }).then(handleResponse);
  },

  listPlagiarismReviews: async (): Promise<PlagiarismReviewListItem[]> => {
     return await request('/assignments/plagiarism-reviews').then(handleResponse);
  },

  getPlagiarismReviewDetail: async (reviewId: string): Promise<PlagiarismReviewDetail> => {
     return await request(`/assignments/plagiarism-review/${reviewId}`).then(handleResponse);
  },

  getPlagiarismImage: async (url: string, signal: AbortSignal) => {
    const res = await request(`/assignments/plagiarism-image?url=${encodeURIComponent(url)}`, { signal });
    if (!res.ok) throw new Error('截图加载失败');
    return res.blob();
  },

  dataGetAssignmentPayload: async (assignmentId: string, signal?: AbortSignal): Promise<{ payload: Record<string, any> }> => {
     return await request(`/data/assignments/${encodeURIComponent(assignmentId)}/payload`, { signal }).then(handleResponse);
  },

  dataGetStudents: async (assignmentId: string): Promise<DataStudentSummary[]> => {
     return await request(`/data/assignments/${assignmentId}/students`).then(handleResponse);
  },

  dataGetStudentDetail: async (assignmentId: string, studentName: string): Promise<DataStudentDetail> => {
     return await request(`/data/assignments/${assignmentId}/students/${encodeURIComponent(studentName)}`).then(handleResponse);
  },

  dataUpdateCourse: async (courseId: string, payload: { name?: string; course_url?: string | null }) => {
     return await request(`/data/courses/${courseId}`, {
       method: 'PATCH',
       body: JSON.stringify(payload),
     }).then(handleResponse);
  },

  dataUpdateClass: async (classId: string, payload: { name?: string }) => {
     return await request(`/data/classes/${classId}`, {
       method: 'PATCH',
       body: JSON.stringify(payload),
     }).then(handleResponse);
  },

  dataUpdateAssignment: async (
    assignmentId: string,
    payload: { title?: string; status?: string; due_at?: string | null; review_url?: string | null; pending_count?: number | null }
  ) => {
     return await request(`/data/assignments/${assignmentId}`, {
       method: 'PATCH',
       body: JSON.stringify(payload),
     }).then(handleResponse);
  },

  dataUpdateAssignmentPayload: async (assignmentId: string, payload: { payload: Record<string, any> }) => {
     return await request(`/data/assignments/${assignmentId}/payload`, {
       method: 'PUT',
       body: JSON.stringify(payload),
     }).then(handleResponse);
  },

  dataUpdateStudent: async (
    assignmentId: string,
    studentName: string,
    payload: { name?: string | null; answers: Record<string, any> }
  ) => {
     return await request(`/data/assignments/${assignmentId}/students/${encodeURIComponent(studentName)}`, {
       method: 'PUT',
       body: JSON.stringify(payload),
     }).then(handleResponse);
  },

  dataDeleteCourse: async (courseId: string) => {
     return await request(`/data/courses/${courseId}`, {
       method: 'DELETE',
     }).then(handleResponse);
  },

  dataDeleteClass: async (classId: string) => {
     return await request(`/data/classes/${classId}`, {
       method: 'DELETE',
     }).then(handleResponse);
  },

  dataDeleteAssignment: async (assignmentId: string) => {
     return await request(`/data/assignments/${assignmentId}`, {
       method: 'DELETE',
     }).then(handleResponse);
  },

  dataDeleteStudent: async (assignmentId: string, studentName: string) => {
     return await request(`/data/assignments/${assignmentId}/students/${encodeURIComponent(studentName)}`, {
       method: 'DELETE',
     }).then(handleResponse);
  }
};
