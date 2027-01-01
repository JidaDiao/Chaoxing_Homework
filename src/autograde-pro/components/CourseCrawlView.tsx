
import React, { useState, useEffect, useRef } from 'react';
import { mockApi } from '../services/mockApi';
import { ChaoxingCourse, ChaoxingClass, ChaoxingAssignment, ChaoxingRefreshStatus, CrawlJob, CrawlItem } from '../types';
import { Button } from './ui/Button';
import { ProgressBar } from './ui/ProgressBar';
import { formatLocalTime } from '../utils/time';

// 类型定义
type LoginMode = 'password' | 'qrcode';
type LoginState = 'logged_out' | 'logging_in' | 'logged_in';
type ViewMode = 'selector' | 'jobs';

export const CourseCrawlView: React.FC = () => {
  const [loginState, setLoginState] = useState<LoginState>('logged_out');
  const [activeCourseId, setActiveCourseId] = useState<string | null>(null);
  const [activeClassId, setActiveClassId] = useState<string | null>(null);
  const [viewMode, setViewMode] = useState<ViewMode>('selector');

  const checkSession = async () => {
      try {
          await mockApi.cxGetCourses();
          setLoginState('logged_in');
      } catch (e) {
          setLoginState('logged_out');
      }
  };

  useEffect(() => {
      checkSession();
  }, []);

  const handleLogout = async () => {
      try {
          await mockApi.cxLogout();
      } finally {
          setLoginState('logged_out');
      }
  };

  return (
    <div className="h-full flex flex-col max-w-[1600px] mx-auto p-4 gap-6">
      
      {/* 顶部：登录状态卡片 */}
      <div className="gb-card p-6 flex flex-col md:flex-row justify-between items-start md:items-center gap-4 bg-gradient-to-r from-white to-slate-50">
        <div>
          <h2 className="text-xl font-bold text-slate-900 flex items-center gap-2">
            <svg className="w-6 h-6 text-blue-600" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 11H5m14 0a2 2 0 012 2v6a2 2 0 01-2 2H5a2 2 0 01-2-2v-6a2 2 0 012-2m14 0V9a2 2 0 00-2-2M5 11V9a2 2 0 012-2m0 0V5a2 2 0 012-2h6a2 2 0 012 2v2M7 7h10" /></svg>
            学习通数据采集
          </h2>
          <p className="text-slate-500 text-sm mt-1">连接超星账号以获取课程、班级与作业列表，支持批量爬取。</p>
        </div>
        
        {loginState === 'logged_in' ? (
          <div className="flex items-center gap-6">
             <div className="flex bg-white p-1 rounded-md border border-slate-200 shadow-sm">
                <button 
                    onClick={() => setViewMode('selector')}
                    className={`px-3 py-1 text-xs rounded transition-colors ${viewMode === 'selector' ? 'bg-blue-600 text-white shadow' : 'text-slate-500 hover:text-slate-900'}`}
                >
                    数据选择
                </button>
                <button 
                    onClick={() => setViewMode('jobs')}
                    className={`px-3 py-1 text-xs rounded transition-colors ${viewMode === 'jobs' ? 'bg-blue-600 text-white shadow' : 'text-slate-500 hover:text-slate-900'}`}
                >
                    爬取任务
                </button>
             </div>
            <div className="h-8 w-[1px] bg-slate-200"></div>
            <div className="text-right">
              <div className="text-sm font-bold text-slate-900">已连接</div>
              <div className="text-xs text-emerald-600">Session Active</div>
            </div>
            <Button variant="secondary" size="sm" onClick={handleLogout}>断开连接</Button>
          </div>
        ) : null}
      </div>

      {/* 主体内容 */}
      <div className="flex-1 min-h-0">
        {loginState !== 'logged_in' ? (
          <div className="h-full flex items-center justify-center">
            <LoginForm onLogin={() => setLoginState('logged_in')} />
          </div>
        ) : viewMode === 'selector' ? (
          <DataSelector 
            activeCourseId={activeCourseId} 
            setActiveCourseId={setActiveCourseId}
            activeClassId={activeClassId}
            setActiveClassId={setActiveClassId}
          />
        ) : (
          <CrawlJobList />
        )}
      </div>
    </div>
  );
};

// --- 子组件：登录表单 ---

const LoginForm: React.FC<{onLogin: () => void}> = ({ onLogin }) => {
  const [mode, setMode] = useState<LoginMode>('password');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  
  const [qrImage, setQrImage] = useState<string | null>(null);
  const [qrStatus, setQrStatus] = useState<'pending' | 'scanned' | 'confirmed' | 'expired'>('pending');
  const timerRef = useRef<any>(null);

  const handlePassLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError('');
    try {
      await mockApi.cxLoginPassword(username, password);
      onLogin();
    } catch (err: any) {
      setError(err.message || '登录失败');
    } finally {
      setLoading(false);
    }
  };

  const loadQr = async () => {
    setLoading(true);
    try {
      const res = await mockApi.cxGetQRCode();
      const src = res.image_base64.startsWith('data:') ? res.image_base64 : `data:image/png;base64,${res.image_base64}`;
      setQrImage(src);
      setQrStatus('pending');
      startPolling(res.qr_id);
    } catch (e) {
      setError('无法获取二维码');
    } finally {
      setLoading(false);
    }
  };

  const startPolling = (qid: string) => {
    if (timerRef.current) clearInterval(timerRef.current);
    timerRef.current = setInterval(async () => {
      try {
        const res = await mockApi.cxCheckQRCode(qid);
        setQrStatus(res.status as any); 
        if (res.status === 'confirmed' || res.status === 'active') { 
          clearInterval(timerRef.current);
          onLogin();
        } else if (res.status === 'expired') {
          clearInterval(timerRef.current);
        }
      } catch (e) {}
    }, 2000);
  };

  useEffect(() => {
    if (mode === 'qrcode') loadQr();
    return () => { if (timerRef.current) clearInterval(timerRef.current); };
  }, [mode]);

  return (
    <div className="w-full max-w-[420px] gb-card p-8 shadow-xl bg-white border border-slate-200">
      <div className="flex border-b border-slate-200 mb-6">
        <button 
          className={`flex-1 pb-3 text-sm font-bold transition-colors ${mode === 'password' ? 'text-blue-600 border-b-2 border-blue-600' : 'text-slate-500 hover:text-slate-900'}`}
          onClick={() => setMode('password')}
        >
          账号密码
        </button>
        <button 
          className={`flex-1 pb-3 text-sm font-bold transition-colors ${mode === 'qrcode' ? 'text-blue-600 border-b-2 border-blue-600' : 'text-slate-500 hover:text-slate-900'}`}
          onClick={() => setMode('qrcode')}
        >
          安全扫码
        </button>
      </div>

      {mode === 'password' ? (
        <form onSubmit={handlePassLogin} className="space-y-4">
          <div>
             <label className="block text-[10px] text-slate-500 uppercase font-bold mb-1">手机号 / 账号</label>
             <input className="w-full gb-input px-3 py-2 rounded text-sm focus-ring" value={username} onChange={e=>setUsername(e.target.value)} placeholder="请输入手机号" />
          </div>
          <div>
             <label className="block text-[10px] text-slate-500 uppercase font-bold mb-1">密码</label>
             <input type="password" className="w-full gb-input px-3 py-2 rounded text-sm focus-ring" value={password} onChange={e=>setPassword(e.target.value)} placeholder="请输入密码" />
          </div>
          {error && <div className="text-rose-600 text-xs">{error}</div>}
          <Button type="submit" className="w-full" isLoading={loading}>登 录</Button>
        </form>
      ) : (
        <div className="flex flex-col items-center py-4">
           <div className="w-40 h-40 bg-white rounded flex items-center justify-center overflow-hidden mb-4 relative">
              {loading ? <div className="animate-spin w-6 h-6 border-2 border-slate-900 border-t-transparent rounded-full"></div> : 
               qrImage && <img src={qrImage} alt="QR Code" className="w-full h-full object-contain" />
              }
              {qrStatus === 'scanned' && (
                <div className="absolute inset-0 bg-white/80 flex items-center justify-center">
                   <div className="text-emerald-600 font-bold text-sm">已扫描，请确认</div>
                </div>
              )}
              {qrStatus === 'expired' && (
                <div className="absolute inset-0 bg-white/90 flex flex-col items-center justify-center">
                   <div className="text-slate-600 text-xs mb-2">二维码已过期</div>
                   <Button size="xs" onClick={loadQr}>刷新</Button>
                </div>
              )}
           </div>
           <div className="text-center text-xs text-slate-500">
              {qrStatus === 'pending' && '请使用学习通APP扫码'}
              {qrStatus === 'scanned' && '请在手机上确认登录'}
           </div>
        </div>
      )}
    </div>
  );
};

// --- 子组件：爬取任务列表与详情 ---

const CrawlJobItem: React.FC<{ job: CrawlJob; isSelected: boolean; onClick: () => void }> = ({ job, isSelected, onClick }) => {
    const [progress, setProgress] = useState(0);

    // 独立获取进度，仅当任务运行中或刚结束时
    useEffect(() => {
        let timer: any = null;
        const fetchProgress = async () => {
            if (job.status === 'completed' || job.status === 'success') {
                setProgress(100);
                return;
            }
            if (job.status !== 'running') return;
            try {
                const res = await mockApi.cxGetCrawlJobProgress(job.id);
                setProgress(res.percent);
            } catch (e) {
                // ignore
            }
        };

        fetchProgress();
        if (job.status === 'running') {
            timer = setInterval(fetchProgress, 3000);
        }
        return () => clearInterval(timer);
    }, [job.id, job.status]);

    return (
        <div 
            onClick={onClick}
            className={`
                gb-card p-4 border cursor-pointer transition-all
                ${isSelected 
                    ? 'bg-blue-50 border-blue-200 shadow-[0_0_12px_rgba(59,130,246,0.08)]' 
                    : 'border-slate-200 hover:bg-slate-50 hover:border-slate-300'}
            `}
        >
            <div className="flex justify-between items-start mb-2">
                <div className="text-sm font-bold text-slate-900 font-mono">{job.id}</div>
                <span className={`px-2 py-0.5 rounded text-[10px] font-bold uppercase ${
                    job.status === 'completed' || job.status === 'success' ? 'bg-emerald-50 text-emerald-700' :
                    job.status === 'running' ? 'bg-blue-50 text-blue-700 animate-pulse' :
                    'bg-rose-50 text-rose-700'
                }`}>
                    {job.status}
                </span>
            </div>
            <div className="text-xs text-slate-500 mb-2">{formatLocalTime(job.start_time)}</div>
            <div className="mb-2">
                <ProgressBar value={progress} status={job.status} compact />
            </div>
            {job.error_message && (
                <div className="text-[10px] text-rose-600 mt-2 truncate" title={job.error_message}>
                    Error: {job.error_message}
                </div>
            )}
        </div>
    );
};

const CrawlJobList: React.FC = () => {
    const [jobs, setJobs] = useState<CrawlJob[]>([]);
    const [selectedJobId, setSelectedJobId] = useState<string | null>(null);
    const [jobItems, setJobItems] = useState<CrawlItem[]>([]);
    
    useEffect(() => {
        const fetchJobs = () => mockApi.cxGetCrawlJobs().then(setJobs).catch(() => {});
        fetchJobs();
        const interval = setInterval(fetchJobs, 5000);
        return () => clearInterval(interval);
    }, []);

    useEffect(() => {
        if (selectedJobId) {
            setJobItems([]);
            mockApi.cxGetCrawlJobItems(selectedJobId).then(setJobItems).catch(() => {});
        }
    }, [selectedJobId]);

    return (
        <div className="h-full grid grid-cols-1 xl:grid-cols-12 gap-4 md:gap-6 min-h-0">
            {/* 左侧：任务列表 */}
            <div className={`gb-card bg-white flex flex-col transition-all duration-300 ${selectedJobId ? 'col-span-12 xl:col-span-4' : 'col-span-12'}`}>
                <div className="px-6 py-4 border-b border-slate-200 flex justify-between items-center bg-slate-50">
                    <h3 className="text-sm font-bold text-slate-900 uppercase tracking-wider">最近爬取任务</h3>
                </div>
                <div className="flex-1 overflow-y-auto p-4 space-y-3 custom-scrollbar">
                    {jobs.length === 0 ? (
                        <div className="text-center text-slate-500 text-sm mt-10">暂无爬取任务</div>
                    ) : (
                        jobs.map(job => (
                            <CrawlJobItem 
                                key={job.id} 
                                job={job} 
                                isSelected={selectedJobId === job.id} 
                                onClick={() => setSelectedJobId(job.id)} 
                            />
                        ))
                    )}
                </div>
            </div>

            {/* 右侧：详情明细 */}
            {selectedJobId && (
                <div className="col-span-12 xl:col-span-8 gb-card bg-white flex flex-col border-l-4 border-l-blue-500/30 animate-in slide-in-from-right-4 duration-300">
                    <div className="px-6 py-4 border-b border-slate-200 flex justify-between items-center bg-slate-50">
                        <div>
                             <h3 className="text-sm font-bold text-slate-900">任务明细</h3>
                             <div className="text-xs text-slate-500 font-mono">{selectedJobId}</div>
                        </div>
                        <button onClick={() => setSelectedJobId(null)} className="text-slate-400 hover:text-slate-900">
                            <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" /></svg>
                        </button>
                    </div>
                    
                    <div className="flex-1 overflow-y-auto p-0 custom-scrollbar">
                         {jobItems.length === 0 ? (
                             <div className="text-center py-10 text-slate-500 text-xs">Loading items...</div>
                         ) : (
                             <table className="w-full text-left text-xs table-fixed">
                                 <thead className="bg-slate-50 text-slate-500 font-medium sticky top-0 z-10 border-b border-slate-200">
                                     <tr>
                                         <th className="px-4 py-3 w-24">Status</th>
                                         <th className="px-4 py-3 w-40">Assignment ID</th>
                                         <th className="px-4 py-3 w-20">Attempts</th>
                                         <th className="px-4 py-3">Last Error</th>
                                         <th className="px-4 py-3 w-32">Updated At</th>
                                     </tr>
                                 </thead>
                                 <tbody className="divide-y divide-slate-100">
                                     {jobItems.map(item => (
                                         <tr key={item.id} className="hover:bg-slate-50 transition-colors group">
                                             <td className="px-4 py-3">
                                                 <span className={`inline-block w-2 h-2 rounded-full mr-2 ${
                                                     item.status === 'success' ? 'bg-emerald-500' : 
                                                     item.status === 'failed' ? 'bg-rose-500' :
                                                     item.status === 'skipped' ? 'bg-slate-400' : 'bg-blue-500'
                                                 }`}></span>
                                                 <span className={
                                                     item.status === 'success' ? 'text-emerald-600' : 
                                                     item.status === 'failed' ? 'text-rose-600' : 'text-slate-500'
                                                 }>{item.status}</span>
                                             </td>
                                             <td className="px-4 py-3 text-slate-700 font-mono truncate" title={item.assignment_id}>
                                                 {item.assignment_id}
                                             </td>
                                             <td className="px-4 py-3 text-slate-500 font-mono">
                                                 {item.attempt_count}
                                             </td>
                                             <td className="px-4 py-3 text-slate-500 truncate" title={item.last_error}>
                                                 {item.last_error || '-'}
                                             </td>
                                             <td className="px-4 py-3 text-slate-500 font-mono">
                                                 {item.updated_at ? new Date(item.updated_at).toLocaleTimeString() : '-'}
                                             </td>
                                         </tr>
                                     ))}
                                 </tbody>
                             </table>
                         )}
                    </div>
                </div>
            )}
        </div>
    );
};

// --- 子组件：数据选择器 (级联) ---

const DataSelector: React.FC<{
  activeCourseId: string | null;
  setActiveCourseId: (id: string) => void;
  activeClassId: string | null;
  setActiveClassId: (id: string) => void;
}> = ({ activeCourseId, setActiveCourseId, activeClassId, setActiveClassId }) => {
  
  const [courses, setCourses] = useState<ChaoxingCourse[]>([]);
  const [classes, setClasses] = useState<ChaoxingClass[]>([]);
  const [assignments, setAssignments] = useState<ChaoxingAssignment[]>([]);
  const [refreshing, setRefreshing] = useState(false);
  const refreshTimerRef = useRef<number | null>(null);
  
  const [selectedAssignmentIds, setSelectedAssignmentIds] = useState<Set<string>>(new Set());
  const selectedAssignmentsInView = assignments.filter(a => selectedAssignmentIds.has(a.id));
  const isAllAssignmentsSelected = assignments.length > 0 && selectedAssignmentsInView.length === assignments.length;

  useEffect(() => {
    mockApi.cxGetCourses().then(setCourses).catch(console.error);
  }, []);

  useEffect(() => {
    return () => {
      if (refreshTimerRef.current) {
        window.clearInterval(refreshTimerRef.current);
        refreshTimerRef.current = null;
      }
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    if (activeCourseId) {
       const requestedCourseId = activeCourseId;
       setClasses([]);
       setActiveClassId('');
       mockApi.cxGetClasses(requestedCourseId).then((data) => {
         if (!cancelled && requestedCourseId === activeCourseId) {
           setClasses(data);
         }
       }).catch(console.error);
    } else {
       setClasses([]);
    }
    return () => {
      cancelled = true;
    };
  }, [activeCourseId]);

  useEffect(() => {
    let cancelled = false;
    if (activeClassId) {
      const requestedClassId = activeClassId;
      setAssignments([]);
      mockApi.cxGetAssignments(requestedClassId).then((data) => {
        if (!cancelled && requestedClassId === activeClassId) {
          setAssignments(data);
        }
      }).catch(console.error);
    } else {
      setAssignments([]);
    }
    return () => {
      cancelled = true;
    };
  }, [activeClassId]);

  const handleStartCrawl = async () => {
    try {
       await mockApi.cxCreateCrawlJob({
         course_ids: [],
         class_ids: [],
         assignment_ids: Array.from(selectedAssignmentIds)
       });
       alert('爬取任务已创建，请切换至【爬取任务】Tab 查看进度');
    } catch(e: any) {
      alert(e.message || '创建失败');
    }
  };

  const handleStartGrade = async () => {
    if (selectedAssignmentIds.size !== 1) {
      alert('请选择 1 份作业进行自动批改');
      return;
    }
    const [assignmentId] = Array.from(selectedAssignmentIds) as string[];
    try {
      await mockApi.createTask('grade', assignmentId);
      alert('批改任务已创建，请切换至【任务管理】查看进度');
    } catch (e: any) {
      alert(e.message || '创建失败');
    }
  };

  const handleRefresh = async () => {
    if (refreshing) {
      return;
    }
    setRefreshing(true);
    try {
      const started = await mockApi.cxRefreshChaoxing();
      if (started.status !== 'running') {
        await finishRefresh(started);
        return;
      }
      if (!refreshTimerRef.current) {
        refreshTimerRef.current = window.setInterval(async () => {
          try {
            const state = await mockApi.cxGetRefreshStatus();
            if (state.status !== 'running') {
              await finishRefresh(state);
            }
          } catch (e) {
            if (refreshTimerRef.current) {
              window.clearInterval(refreshTimerRef.current);
              refreshTimerRef.current = null;
            }
            setRefreshing(false);
            alert((e as any).message || '刷新失败');
          }
        }, 3000);
      }
    } catch (e: any) {
      setRefreshing(false);
      alert(e.message || '刷新失败');
    }
  };

  const finishRefresh = async (result: ChaoxingRefreshStatus) => {
    if (refreshTimerRef.current) {
      window.clearInterval(refreshTimerRef.current);
      refreshTimerRef.current = null;
    }
    setRefreshing(false);
    setActiveCourseId('');
    setActiveClassId('');
    setSelectedAssignmentIds(new Set<string>());
    setClasses([]);
    setAssignments([]);
    const latestCourses = await mockApi.cxGetCourses();
    setCourses(latestCourses);
    const errorHint = result.errors && result.errors.length
      ? `\n${result.errors.join('\n')}`
      : '';
    alert(`刷新完成（${result.status}）。课程 ${result.courses}，班级 ${result.classes}，作业 ${result.assignments}。${errorHint}`);
  };

  const toggleAssignmentSelection = (id: string) => {
    const newSet = new Set<string>(selectedAssignmentIds);
    if (newSet.has(id)) newSet.delete(id);
    else newSet.add(id);
    setSelectedAssignmentIds(newSet);
  };

  const toggleAllAssignments = () => {
    const newSet = new Set<string>(selectedAssignmentIds);
    if (isAllAssignmentsSelected) {
      assignments.forEach(a => newSet.delete(a.id));
    } else {
      assignments.forEach(a => newSet.add(a.id));
    }
    setSelectedAssignmentIds(newSet);
  };

  return (
    <div className="h-full flex flex-col gap-4">
      <div className="flex-1 grid grid-cols-1 md:grid-cols-3 gap-4 min-h-0">
        <SelectionColumn 
           title="课程列表" 
           count={courses.length}
           showSelectAll={false}
        >
           {courses.map(c => (
             <SelectionItem 
                key={c.id} 
                title={c.name} 
                subtitle={c.course_url ? 'Link Available' : c.teacher}
                isActive={activeCourseId === c.id}
                onClick={() => setActiveCourseId(c.id)}
                showCheckbox={false}
             />
           ))}
        </SelectionColumn>

        <SelectionColumn 
           title="班级列表" 
           count={classes.length}
           emptyText={activeCourseId ? "该课程暂无班级" : "请先选择左侧课程"}
           showSelectAll={false}
        >
           {classes.map(c => (
             <SelectionItem 
                key={c.id} 
                title={c.name} 
                isActive={activeClassId === c.id}
                onClick={() => setActiveClassId(c.id)}
                showCheckbox={false}
             />
           ))}
        </SelectionColumn>

        <SelectionColumn 
           title="作业列表" 
           count={assignments.length}
           selectedCount={selectedAssignmentsInView.length}
           emptyText={activeClassId ? "该班级暂无作业" : "请先选择中间班级"}
           onSelectAll={toggleAllAssignments}
           isAllSelected={isAllAssignmentsSelected}
           showSelectAll
        >
           {assignments.map(a => (
             <SelectionItem 
                key={a.id} 
                title={a.name} 
                subtitle={a.status}
                // 处理未知状态颜色
                statusColor={
                    a.status === 'graded' ? 'text-emerald-600' : 
                    a.status === 'ungraded' ? 'text-amber-600' :
                    a.status === 'pending' ? 'text-blue-600' : 'text-slate-500'
                }
                isSelected={selectedAssignmentIds.has(a.id)}
                onCheck={() => toggleAssignmentSelection(a.id)}
                showCheckbox
                onClick={() => {}} 
             />
           ))}
        </SelectionColumn>
      </div>

      <div className="h-16 gb-card flex items-center justify-between px-6 bg-white border-t border-slate-200 shadow-sm">
         <div className="text-sm text-slate-600">
            已选择 <span className="text-slate-900 font-bold">{selectedAssignmentIds.size}</span> 份作业
         </div>
         <div className="flex items-center gap-3">
           <Button
             variant="secondary"
             onClick={handleRefresh}
             isLoading={refreshing}
             className="px-5"
           >
             刷新数据
           </Button>
          <Button 
             disabled={selectedAssignmentIds.size === 0} 
             onClick={handleStartCrawl}
              className="px-8"
          >
             开始爬取任务
          </Button>
          <Button
             variant="primary"
             disabled={selectedAssignmentIds.size !== 1}
             onClick={handleStartGrade}
             className="px-8"
          >
             开始批改
          </Button>
        </div>
      </div>
    </div>
  );
};

// Helper Components
const SelectionColumn: React.FC<{
  title: string; 
  count: number; 
  children: React.ReactNode; 
  emptyText?: string;
  selectedCount?: number;
  onSelectAll?: () => void;
  isAllSelected?: boolean;
  showSelectAll?: boolean;
}> = ({ title, count, children, emptyText, selectedCount = 0, onSelectAll, isAllSelected, showSelectAll = false }) => (
  <div className="flex flex-col gb-card h-full overflow-hidden bg-white">
    <div className="px-4 py-3 border-b border-slate-200 flex justify-between items-center bg-slate-50">
      <div className="flex items-center gap-2">
         {showSelectAll ? (
           <input
             type="checkbox"
             className="rounded bg-white border-slate-300 accent-blue-600"
             checked={!!isAllSelected}
             onChange={onSelectAll}
           />
         ) : null}
         <span className="text-xs font-bold text-slate-600 uppercase tracking-wide">{title}</span>
      </div>
      <span className="text-[10px] bg-slate-100 text-slate-600 px-1.5 py-0.5 rounded">
        {showSelectAll ? `${selectedCount}/${count}` : count}
      </span>
    </div>
    <div className="flex-1 overflow-y-auto p-2 space-y-1 custom-scrollbar relative">
      {count === 0 ? (
        <div className="absolute inset-0 flex items-center justify-center text-slate-400 text-xs italic">
           {emptyText || "无数据"}
        </div>
      ) : children}
    </div>
  </div>
);

const SelectionItem: React.FC<{
  title: string;
  subtitle?: string;
  isActive?: boolean;
  isSelected?: boolean;
  statusColor?: string;
  onClick: () => void;
  onCheck?: () => void;
  showCheckbox?: boolean;
}> = ({ title, subtitle, isActive, isSelected = false, statusColor, onClick, onCheck, showCheckbox = false }) => (
  <div 
    className={`
      flex items-center gap-3 p-3 rounded cursor-pointer transition-all border
      ${isActive ? 'bg-blue-50 border-blue-200' : 'bg-white border-transparent hover:bg-slate-50 hover:border-slate-200'}
    `}
    onClick={onClick}
  >
    {showCheckbox ? (
      <input 
        type="checkbox" 
        checked={isSelected} 
        onChange={(e) => { e.stopPropagation(); onCheck?.(); }}
        className="w-4 h-4 rounded bg-white border-slate-300 accent-blue-600 shrink-0"
      />
    ) : null}
    <div className="flex-1 min-w-0">
       <div className={`text-sm font-medium truncate ${isActive ? 'text-blue-700' : 'text-slate-700'}`}>{title}</div>
       {subtitle && <div className={`text-xs truncate mt-0.5 ${statusColor || 'text-slate-500'}`}>{subtitle}</div>}
    </div>
    {isActive && <div className="w-1.5 h-1.5 rounded-full bg-blue-500 shadow-[0_0_8px_rgba(59,130,246,0.35)]"></div>}
  </div>
);
