
import { ConfigItem, Task, LogMessage, ChaoxingCourse, ChaoxingClass, ChaoxingAssignment, ChaoxingRefreshStatus, TaskResult, CrawlJob, CrawlJobRequest, CrawlItem, TaskProgress, DataStudentSummary, DataStudentDetail, PlagiarismPenalty, PlagiarismReviewDecision, PlagiarismReviewResponse, PlagiarismReviewListItem, PlagiarismReviewDetail } from '../types';

// Configuration
// 运行时注入优先，便于同一份前端产物部署到不同后端地址。
const runtimeApiBase = (window as typeof window & { __API_BASE__?: string }).__API_BASE__;
const API_BASE = runtimeApiBase || import.meta.env.VITE_API_BASE || ''; 

// Helper for requests
const getHeaders = () => {
  return {
    'Content-Type': 'application/json',
  };
};

const handleResponse = async (res: Response) => {
  if (res.status === 401) {
    throw new Error('接口未授权，请检查本机服务配置');
  }
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || err.message || `API 错误: ${res.status}`);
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

export const mockApi = {
  // --- Auth ---
  login: async (username: string, password: string) => {
    const formData = new URLSearchParams();
    formData.append('username', username);
    formData.append('password', password);
    
    const res = await fetch(`${API_BASE}/token`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: formData
    });
    
    if (!res.ok) throw new Error('登录失败，请检查账号密码');
    return res.json();
  },

  // --- Configs ---
  getConfigs: async (): Promise<ConfigItem[]> => {
    const data = await fetch(`${API_BASE}/configs`, { headers: getHeaders() }).then(handleResponse);
    return flattenConfigGroups(data);
  },

  updateConfigs: async (configs: ConfigItem[]) => {
    const payload = configs.map(({ key, value }) => ({ key, value }));
    return await fetch(`${API_BASE}/configs`, {
      method: 'PUT',
      headers: getHeaders(),
      body: JSON.stringify(payload)
    }).then(handleResponse);
  },

  getPlagiarismExemptStudents: async (): Promise<string[]> => {
    const data = await fetch(`${API_BASE}/configs`, { headers: getHeaders() }).then(handleResponse);
    const config = flattenConfigGroups(data).find(item => item.key === 'plagiarism_exempt_students');
    return normalizeStudentNames(config?.value ?? []);
  },

  updatePlagiarismExemptStudents: async (students: string[]) => {
    return await fetch(`${API_BASE}/configs`, {
      method: 'PUT',
      headers: getHeaders(),
      body: JSON.stringify([
        {
          key: 'plagiarism_exempt_students',
          value: normalizeStudentNames(students),
        },
      ]),
    }).then(handleResponse);
  },

  // --- Tasks ---
  getTasks: async (options?: { skip?: number; limit?: number }): Promise<Task[]> => {
    const params = new URLSearchParams();
    if (options?.skip !== undefined) params.set('skip', String(options.skip));
    if (options?.limit !== undefined) params.set('limit', String(options.limit));
    const suffix = params.toString() ? `?${params.toString()}` : '';
    return await fetch(`${API_BASE}/tasks${suffix}`, { headers: getHeaders() }).then(handleResponse);
  },

  createTask: async (type: 'crawl' | 'grade', assignmentId?: string) => {
    return await fetch(`${API_BASE}/tasks`, {
      method: 'POST',
      headers: getHeaders(),
      body: JSON.stringify({ type, assignment_id: assignmentId || undefined })
    }).then(handleResponse);
  },

  stopTask: async (id: string) => {
    return await fetch(`${API_BASE}/tasks/${id}/cancel`, {
      method: 'POST',
      headers: getHeaders()
    }).then(handleResponse);
  },

  resumeTask: async (id: string) => {
    return await fetch(`${API_BASE}/tasks/${id}/resume`, {
      method: 'POST',
      headers: getHeaders()
    }).then(handleResponse);
  },
  
  retryTask: async (id: string) => {
    return await fetch(`${API_BASE}/tasks/${id}/retry`, {
      method: 'POST',
      headers: getHeaders()
    }).then(handleResponse);
  },

  deleteTask: async (id: string) => {
    const res = await fetch(`${API_BASE}/tasks/${id}`, {
      method: 'DELETE',
      headers: getHeaders()
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || err.message || `API 错误: ${res.status}`);
    }
    return { ok: true };
  },

  getTaskResults: async (id: string): Promise<TaskResult> => {
    return await fetch(`${API_BASE}/tasks/${id}/results`, { headers: getHeaders() }).then(handleResponse);
  },

  getTaskProgress: async (id: string): Promise<TaskProgress> => {
    return await fetch(`${API_BASE}/tasks/${id}/progress`, { headers: getHeaders() }).then(handleResponse);
  },

  downloadTaskResults: async (id: string) => {
    const url = `${API_BASE}/tasks/${id}/results/download`;
    const res = await fetch(url, { headers: getHeaders() });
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
     return await fetch(`${API_BASE}/tasks/${id}/logs`, {
         method: 'DELETE',
         headers: getHeaders()
     }).then(handleResponse);
  },
  
  downloadTaskLogs: async (id: string) => {
     const res = await fetch(`${API_BASE}/tasks/${id}/logs/download`, { headers: getHeaders() });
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

    fetch(`${API_BASE}/tasks/${taskId}/logs`, {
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
      if (err.name !== 'AbortError') {
        console.error('SSE Error:', err);
        callback({ timestamp: new Date().toISOString(), level: 'ERROR', message: '日志连接中断' });
      }
    });

    return () => controller.abort();
  },

  // --- Chaoxing API ---
  cxLoginPassword: async (username: string, password: string) => {
    return await fetch(`${API_BASE}/chaoxing/session/password`, {
      method: 'POST',
      headers: getHeaders(),
      body: JSON.stringify({ username, password })
    }).then(handleResponse);
  },
  
  cxGetQRCode: async () => {
    return await fetch(`${API_BASE}/chaoxing/session/qr`, { headers: getHeaders() }).then(handleResponse);
  },
  
  cxCheckQRCode: async (qr_id: string) => {
     return await fetch(`${API_BASE}/chaoxing/session/qr/confirm`, {
         method: 'POST',
         headers: getHeaders(),
         body: JSON.stringify({ qr_id })
     }).then(handleResponse);
  },

  cxLogout: async () => {
     return await fetch(`${API_BASE}/chaoxing/session`, {
         method: 'DELETE',
         headers: getHeaders()
     }).then(handleResponse);
  },

  cxGetCourses: async (): Promise<ChaoxingCourse[]> => {
     return await fetch(`${API_BASE}/courses`, { headers: getHeaders() }).then(handleResponse);
  },

  cxRefreshChaoxing: async (): Promise<ChaoxingRefreshStatus> => {
     return await fetch(`${API_BASE}/chaoxing/refresh`, {
         method: 'POST',
         headers: getHeaders()
     }).then(handleResponse);
  },
  cxGetRefreshStatus: async (): Promise<ChaoxingRefreshStatus> => {
     return await fetch(`${API_BASE}/chaoxing/refresh`, { headers: getHeaders() }).then(handleResponse);
  },

  cxGetClasses: async (courseId: string): Promise<ChaoxingClass[]> => {
     return await fetch(`${API_BASE}/courses/${courseId}/classes`, { headers: getHeaders() }).then(handleResponse);
  },

  cxGetAssignments: async (classId: string): Promise<ChaoxingAssignment[]> => {
     const data = await fetch(`${API_BASE}/classes/${classId}/assignments`, { headers: getHeaders() }).then(handleResponse);
     return data.map((d: any) => ({
         ...d,
         name: d.title || d.name,
         class_id: d.class_id,
         publish_time: d.publish_time || d.start_time
     }));
  },

  cxCreateCrawlJob: async (selection: CrawlJobRequest['selection']) => {
     return await fetch(`${API_BASE}/crawl/jobs`, {
         method: 'POST',
         headers: getHeaders(),
         body: JSON.stringify({ selection })
     }).then(handleResponse);
  },
  
  cxGetCrawlJobs: async (): Promise<CrawlJob[]> => {
      return await fetch(`${API_BASE}/crawl/jobs`, { headers: getHeaders() }).then(handleResponse);
  },

  cxGetCrawlJobProgress: async (jobId: string): Promise<{ percent: number }> => {
      return await fetch(`${API_BASE}/crawl/jobs/${jobId}/progress`, { headers: getHeaders() }).then(handleResponse);
  },

  cxGetCrawlJobItems: async (jobId: string): Promise<CrawlItem[]> => {
      return await fetch(`${API_BASE}/crawl/jobs/${jobId}/items`, { headers: getHeaders() }).then(handleResponse);
  },

  // --- Data Browser ---
  dataGetCourses: async (): Promise<ChaoxingCourse[]> => {
     return await fetch(`${API_BASE}/data/courses`, { headers: getHeaders() }).then(handleResponse);
  },

  dataGetClasses: async (courseId: string): Promise<ChaoxingClass[]> => {
     return await fetch(`${API_BASE}/data/courses/${courseId}/classes`, { headers: getHeaders() }).then(handleResponse);
  },

  dataGetAssignments: async (classId: string): Promise<ChaoxingAssignment[]> => {
     const data = await fetch(`${API_BASE}/data/classes/${classId}/assignments`, { headers: getHeaders() }).then(handleResponse);
     return data.map((d: any) => ({
         ...d,
         name: d.title || d.name,
         class_id: d.class_id,
         publish_time: d.publish_time || d.start_time
     }));
  },

  uploadAssignmentTemplate: async (assignmentId: string) => {
     return await fetch(`${API_BASE}/assignments/${assignmentId}/upload-template`, {
       method: 'POST',
       headers: getHeaders(),
     }).then(handleResponse);
  },
  uploadAssignmentTemplates: async (
    assignmentIds: string[],
    plagiarismPenalties?: Record<string, PlagiarismPenalty>,
    plagiarismReviewId?: string | null,
  ) => {
     return await fetch(`${API_BASE}/assignments/upload-templates`, {
       method: 'POST',
       headers: getHeaders(),
       body: JSON.stringify({
         assignment_ids: assignmentIds,
         plagiarism_penalties: plagiarismPenalties || {},
         plagiarism_review_id: plagiarismReviewId || undefined,
       }),
     }).then(handleResponse);
  },

  reviewPlagiarismGroups: async (assignmentIds: string[], imageSimilarity = false): Promise<PlagiarismReviewResponse> => {
     return await fetch(`${API_BASE}/assignments/plagiarism-review`, {
       method: 'POST',
       headers: getHeaders(),
       body: JSON.stringify({ assignment_ids: assignmentIds, image_similarity: imageSimilarity }),
     }).then(handleResponse);
  },

  savePlagiarismReviewDecision: async (
    reviewId: string,
    decision: PlagiarismReviewDecision,
  ) => {
     return await fetch(`${API_BASE}/assignments/plagiarism-review/${reviewId}/decision`, {
       method: 'POST',
       headers: getHeaders(),
       body: JSON.stringify(decision),
     }).then(handleResponse);
  },

  listPlagiarismReviews: async (): Promise<PlagiarismReviewListItem[]> => {
     return await fetch(`${API_BASE}/assignments/plagiarism-reviews`, {
       headers: getHeaders(),
     }).then(handleResponse);
  },

  getPlagiarismReviewDetail: async (reviewId: string): Promise<PlagiarismReviewDetail> => {
     return await fetch(`${API_BASE}/assignments/plagiarism-review/${reviewId}`, {
       headers: getHeaders(),
     }).then(handleResponse);
  },

  plagiarismImageUrl: (url: string): string => {
     return `${API_BASE}/assignments/plagiarism-image?url=${encodeURIComponent(url)}`;
  },

  dataGetAssignmentPayload: async (assignmentId: string): Promise<{ payload: Record<string, any> }> => {
     return await fetch(`${API_BASE}/data/assignments/${assignmentId}/payload`, { headers: getHeaders() }).then(handleResponse);
  },

  dataGetStudents: async (assignmentId: string): Promise<DataStudentSummary[]> => {
     return await fetch(`${API_BASE}/data/assignments/${assignmentId}/students`, { headers: getHeaders() }).then(handleResponse);
  },

  dataGetStudentDetail: async (assignmentId: string, studentName: string): Promise<DataStudentDetail> => {
     return await fetch(`${API_BASE}/data/assignments/${assignmentId}/students/${encodeURIComponent(studentName)}`, { headers: getHeaders() }).then(handleResponse);
  },

  dataUpdateCourse: async (courseId: string, payload: { name?: string; course_url?: string | null }) => {
     return await fetch(`${API_BASE}/data/courses/${courseId}`, {
       method: 'PATCH',
       headers: getHeaders(),
       body: JSON.stringify(payload),
     }).then(handleResponse);
  },

  dataUpdateClass: async (classId: string, payload: { name?: string }) => {
     return await fetch(`${API_BASE}/data/classes/${classId}`, {
       method: 'PATCH',
       headers: getHeaders(),
       body: JSON.stringify(payload),
     }).then(handleResponse);
  },

  dataUpdateAssignment: async (
    assignmentId: string,
    payload: { title?: string; status?: string; due_at?: string | null; review_url?: string | null; pending_count?: number | null }
  ) => {
     return await fetch(`${API_BASE}/data/assignments/${assignmentId}`, {
       method: 'PATCH',
       headers: getHeaders(),
       body: JSON.stringify(payload),
     }).then(handleResponse);
  },

  dataUpdateAssignmentPayload: async (assignmentId: string, payload: { payload: Record<string, any> }) => {
     return await fetch(`${API_BASE}/data/assignments/${assignmentId}/payload`, {
       method: 'PUT',
       headers: getHeaders(),
       body: JSON.stringify(payload),
     }).then(handleResponse);
  },

  dataUpdateStudent: async (
    assignmentId: string,
    studentName: string,
    payload: { name?: string | null; answers: Record<string, any> }
  ) => {
     return await fetch(`${API_BASE}/data/assignments/${assignmentId}/students/${encodeURIComponent(studentName)}`, {
       method: 'PUT',
       headers: getHeaders(),
       body: JSON.stringify(payload),
     }).then(handleResponse);
  },

  dataDeleteCourse: async (courseId: string) => {
     return await fetch(`${API_BASE}/data/courses/${courseId}`, {
       method: 'DELETE',
       headers: getHeaders(),
     }).then(handleResponse);
  },

  dataDeleteClass: async (classId: string) => {
     return await fetch(`${API_BASE}/data/classes/${classId}`, {
       method: 'DELETE',
       headers: getHeaders(),
     }).then(handleResponse);
  },

  dataDeleteAssignment: async (assignmentId: string) => {
     return await fetch(`${API_BASE}/data/assignments/${assignmentId}`, {
       method: 'DELETE',
       headers: getHeaders(),
     }).then(handleResponse);
  },

  dataDeleteStudent: async (assignmentId: string, studentName: string) => {
     return await fetch(`${API_BASE}/data/assignments/${assignmentId}/students/${encodeURIComponent(studentName)}`, {
       method: 'DELETE',
       headers: getHeaders(),
     }).then(handleResponse);
  }
};
