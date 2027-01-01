
import React, { useState, useEffect } from 'react';
import { ConfigItem, CurrentUser, Task, TaskProgress } from '../types';
import { api } from '../services/api';
import { ConfigPanel } from './ConfigPanel';
import { TaskList } from './TaskList';
import { LogViewer } from './LogViewer';
import { CourseCrawlView } from './CourseCrawlView';
import { GradeHomeworkView } from './GradeHomeworkView';
import { TaskManagementView } from './TaskManagementView';
import { FullLogView } from './FullLogView';
import { DataBrowserView } from './DataBrowserView';
import { PlagiarismReviewAuditView } from './PlagiarismReviewAuditView';
import { Button } from './ui/Button';
import { MascotLogo } from './ui/MascotLogo';
import { parseServerTime } from '../utils/time';

import { DashboardTrendChart } from './DashboardTrendChart';

interface DashboardProps {
  user: CurrentUser;
  onLogout: () => void;
}

export const Dashboard: React.FC<DashboardProps> = ({ user, onLogout }) => {
  const [configs, setConfigs] = useState<ConfigItem[]>([]);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [taskHistory, setTaskHistory] = useState<Task[]>([]);
  const [taskHistorySkip, setTaskHistorySkip] = useState(0);
  const [taskHistoryHasMore, setTaskHistoryHasMore] = useState(true);
  const [taskHistoryLoading, setTaskHistoryLoading] = useState(false);
  const [progressMap, setProgressMap] = useState<Record<string, TaskProgress>>({});
  const [activeView, changeView] = useState<'monitor' | 'crawl' | 'grade' | 'appeals' | 'tasks' | 'config' | 'logs' | 'data'>('monitor');
  const [editState, setEditState] = useState<'clean' | 'dirty' | 'saving'>('clean');
  const canLeave = () => editState === 'clean' || (editState === 'dirty' && window.confirm('放弃未保存的成绩调整？'));
  const setActiveView = (next: typeof activeView) => {
    if (next !== activeView && canLeave()) {
      setEditState('clean');
      changeView(next);
    }
  };
  const [activeTaskId, setActiveTaskId] = useState<string | null>(null);
  const [commandQuery, setCommandQuery] = useState('');
  const [commandStatus, setCommandStatus] = useState<'all' | 'running' | 'pending' | 'success' | 'failed'>('all');
  const [commandType, setCommandType] = useState<'all' | 'crawl' | 'grade' | 'upload'>('all');
  const [dashboardError, setDashboardError] = useState<string | null>(null);
  const taskHistoryPageSize = 30;
  
  // Data Fetching
  const fetchData = async () => {
    try {
      const [c, t] = await Promise.all([api.getConfigs(), api.getTasks()]);
      setDashboardError(null);
      setConfigs(c);
      setTasks(t);
      // Auto select running task if none selected
      const running = t.find(task => task.status === 'running');
      if (running && !activeTaskId) setActiveTaskId(running.id);
      await fetchProgress(t);
    } catch (e: any) {
      setDashboardError(e.message || '无法连接后端服务');
    }
  };

  const mergeTaskHistory = (base: Task[], incoming: Task[]) => {
    const map = new Map<string, Task>();
    base.forEach(task => map.set(task.id, task));
    incoming.forEach(task => map.set(task.id, task));
    return Array.from(map.values()).sort((a, b) => {
      const bTime = parseServerTime(b.start_time)?.getTime() || 0;
      const aTime = parseServerTime(a.start_time)?.getTime() || 0;
      return bTime - aTime;
    });
  };

  const pickDefaultTaskId = (list: Task[]) => {
    return list.find(task => task.status === 'running')?.id || list[0]?.id || null;
  };

  const loadTaskHistory = async (reset = false) => {
    if (taskHistoryLoading) return;
    setTaskHistoryLoading(true);
    const skip = reset ? 0 : taskHistorySkip;
    try {
      const page = await api.getTasks({ skip, limit: taskHistoryPageSize });
      if (reset) {
        setTaskHistory(page);
        setTaskHistorySkip(page.length);
        setTaskHistoryHasMore(page.length === taskHistoryPageSize);
        if (!activeTaskId) {
          setActiveTaskId(pickDefaultTaskId(page));
        }
      } else {
        setTaskHistory(prev => mergeTaskHistory(prev, page));
        setTaskHistorySkip(skip + page.length);
        if (page.length < taskHistoryPageSize) {
          setTaskHistoryHasMore(false);
        }
      }
    } catch (e) {
      console.error(e);
    } finally {
      setTaskHistoryLoading(false);
    }
  };

  const refreshTaskHistory = async () => {
    try {
      const page = await api.getTasks({ skip: 0, limit: taskHistoryPageSize });
      setTaskHistory(prev => mergeTaskHistory(prev, page));
      if (taskHistorySkip === 0 && taskHistory.length === 0) {
        setTaskHistorySkip(page.length);
        setTaskHistoryHasMore(page.length === taskHistoryPageSize);
      }
      if (!activeTaskId || !page.find(task => task.id === activeTaskId)) {
        setActiveTaskId(pickDefaultTaskId(page));
      }
      await fetchProgress(page);
    } catch (e) {
      console.error(e);
    }
  };

  const fetchProgress = async (taskList: Task[]) => {
    const runningTasks = taskList.filter(task => task.status === 'running');
    if (runningTasks.length === 0) {
      setProgressMap({});
      return;
    }
    const progressEntries = await Promise.all(
      runningTasks.map(async (task) => {
        try {
          const progress = await api.getTaskProgress(task.id);
          return [task.id, progress] as const;
        } catch {
          return [task.id, undefined] as const;
        }
      })
    );
    const next: Record<string, TaskProgress> = {};
    for (const [taskId, progress] of progressEntries) {
      if (progress) {
        next[taskId] = progress;
      }
    }
    setProgressMap(next);
  };

  useEffect(() => {
    if (activeView !== 'monitor' && activeView !== 'tasks') {
      return;
    }
    if (activeView === 'monitor') {
      fetchData();
      const interval = setInterval(async () => {
        try {
          const t = await api.getTasks();
          setDashboardError(null);
          setTasks(t);
          await fetchProgress(t);
        } catch (e: any) {
          setDashboardError(e.message || '无法刷新任务列表');
        }
      }, 3000);
      return () => clearInterval(interval);
    }
    refreshTaskHistory();
    const interval = setInterval(refreshTaskHistory, 3000);
    return () => clearInterval(interval);
  }, [activeView]);

  useEffect(() => {
    if (activeView === 'tasks' || activeView === 'logs') {
      if (taskHistory.length === 0) {
        loadTaskHistory(true);
      }
    }
  }, [activeView]);

  useEffect(() => {
    if (activeView !== 'monitor') return;
    if (commandFilteredTasks.length === 0) return;
    if (!commandFilteredTasks.find(task => task.id === activeTaskId)) {
      setActiveTaskId(commandFilteredTasks[0].id);
    }
  }, [activeView, commandQuery, commandStatus, commandType, tasks]);

  const handleStopTask = async (id: string) => {
    await api.stopTask(id);
    fetchData();
    refreshTaskHistory();
  };

  const handleDeleteTask = async (id: string) => {
    if (!confirm('确定要删除该任务记录吗？')) return;
    try {
      await api.deleteTask(id);
      if (activeTaskId === id) {
        setActiveTaskId(null);
      }
      setTaskHistory(prev => prev.filter(task => task.id !== id));
      fetchData();
    } catch (e: any) {
      alert(e.message || '删除失败');
    }
  };

  const normalizedCommandQuery = commandQuery.trim().toLowerCase();
  const matchesCommandQuery = (task: Task) => {
    if (!normalizedCommandQuery) return true;
    return task.id.toLowerCase().includes(normalizedCommandQuery) || task.type.toLowerCase().includes(normalizedCommandQuery);
  };
  const matchesCommandType = (task: Task) => commandType === 'all' || task.type === commandType;
  const commandBaseTasks = tasks.filter(matchesCommandQuery).filter(matchesCommandType);
  const commandFilteredTasks = commandBaseTasks.filter(task => commandStatus === 'all' ? true : task.status === commandStatus);
  const commandLaneTasks = {
    running: commandBaseTasks.filter(task => task.status === 'running'),
    pending: commandBaseTasks.filter(task => task.status === 'pending'),
    success: commandBaseTasks.filter(task => task.status === 'success'),
    failed: commandBaseTasks.filter(task => task.status === 'failed'),
  };

  const monitorFocusTask = commandFilteredTasks.find(task => task.id === activeTaskId)
    || commandFilteredTasks.find(task => task.status === 'running')
    || commandFilteredTasks[0]
    || null;
  const monitorLogTaskId = monitorFocusTask?.status === 'running'
    ? monitorFocusTask.id
    : commandFilteredTasks.find(task => task.status === 'running')?.id || null;

  const viewLabels: Record<typeof activeView, string> = {
      monitor: '仪表盘',
      crawl: '课程爬取',
      grade: '作业批改',
      appeals: '申诉复核',
      tasks: '任务管理',
      config: '系统配置',
      logs: '运行日志',
      data: '数据管理'
  };

  return (
    <div className="flex h-screen w-full bg-background text-slate-900 font-sans overflow-hidden">
      
      {/* Sidebar */}
      <aside className="hidden lg:flex w-[260px] bg-white border-r border-slate-200 flex-col z-20">
        <div className="h-16 flex items-center gap-3 px-5 border-b border-slate-200">
          <div className="w-9 h-9 rounded-lg border border-blue-100 bg-blue-50 flex items-center justify-center">
            <MascotLogo className="w-5 h-5 text-blue-700" />
          </div>
          <div>
            <span className="block font-bold text-sm text-slate-900">AutoGrade Pro</span>
            <span className="block text-[11px] text-slate-500">教学自动化控制台</span>
          </div>
        </div>

        <div className="px-4 py-4">
          <div className="text-xs text-slate-500 font-semibold mb-3">控制面板</div>
          <nav className="space-y-1">
            <NavItem 
              active={activeView === 'monitor'} 
              icon={<path d="M3 3h7v7H3zM14 3h7v7h-7zM14 14h7v7h-7zM3 14h7v7H3z"/>} 
              label="仪表盘" 
              onClick={() => setActiveView('monitor')}
            />
            <NavItem 
              active={activeView === 'crawl'} 
              icon={<path d="M7 16a4 4 0 01-.88-7.903A5 5 0 1115.9 6L16 6a5 5 0 011 9.9M15 13l-3-3m0 0l-3 3m3-3v12" />} 
              label="课程爬取" 
              onClick={() => setActiveView('crawl')}
            />
            <NavItem 
              active={activeView === 'grade'} 
              icon={<path d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />} 
              label="作业批改" 
              onClick={() => setActiveView('grade')}
            />
            <NavItem
              active={activeView === 'appeals'}
              icon={<path d="M9 3h6a2 2 0 012 2v2h1a2 2 0 012 2v9a3 3 0 01-3 3H7a3 3 0 01-3-3V9a2 2 0 012-2h1V5a2 2 0 012-2zm0 4h6V5H9v2zm-1 5h8m-8 4h5" />}
              label="申诉复核"
              onClick={() => setActiveView('appeals')}
            />
             <NavItem 
              active={activeView === 'tasks'} 
              icon={<path d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2m-3 7h3m-3 4h3m-6-4h.01M9 16h.01"/>} 
              label="任务管理" 
              onClick={() => setActiveView('tasks')} 
            />
            <NavItem 
              active={activeView === 'config'} 
              icon={<path d="M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.065 2.572c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.572 1.065c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-1.065-2.572c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z M15 12a3 3 0 11-6 0 3 3 0 016 0z" />} 
              label="系统配置" 
              onClick={() => setActiveView('config')}
            />
            <NavItem 
              active={activeView === 'data'} 
              icon={<path d="M4 7v10c0 2.21 3.582 4 8 4s8-1.79 8-4V7M4 7c0 2.21 3.582 4 8 4s8-1.79 8-4M4 7c0-2.21 3.582-4 8-4s8 1.79 8 4m0 5c0 2.21-3.582 4-8 4s-8-1.79-8-4" />} 
              label="数据管理" 
              onClick={() => setActiveView('data')}
            />
            <NavItem 
              active={activeView === 'logs'} 
              icon={<path d="M19 11H5m14 0a2 2 0 012 2v6a2 2 0 01-2 2H5a2 2 0 01-2-2v-6a2 2 0 012-2m14 0V9a2 2 0 00-2-2M5 11V9a2 2 0 012-2m0 0V5a2 2 0 012-2h6a2 2 0 012 2v2M7 7h10"/>} 
              label="运行日志" 
              onClick={() => setActiveView('logs')} 
            />
          </nav>
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 flex flex-col min-w-0 bg-background relative z-10">
        
        {/* Top Header */}
        <header className="h-16 flex items-center justify-between px-4 md:px-6 border-b border-slate-200 bg-white">
           <div className="flex items-center gap-3 min-w-0">
              <select aria-label="页面导航" className="lg:hidden dv-input rounded px-2 h-11 text-sm min-w-0" value={activeView}
                onChange={e => setActiveView(e.target.value as typeof activeView)}>
                {Object.entries(viewLabels).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
              </select>
              <div className="hidden lg:flex items-center gap-2 text-sm min-w-0">
              <span className="text-slate-500">AutoGrade</span>
              <span className="text-slate-400">/</span>
              <span className="text-slate-900 font-semibold truncate">{viewLabels[activeView]}</span>
              </div>
           </div>
           
           <div className="flex items-center gap-3 shrink-0 ml-2">
             <span className="max-w-[28vw] truncate text-sm text-slate-700" title={user.username}>
               {user.auth_disabled ? '本机免登' : user.username}
             </span>
             <Button size="sm" variant="secondary" disabled={editState === 'saving'} onClick={() => canLeave() && onLogout()}>退出登录</Button>
           </div>
        </header>

        {/* Scrollable Content */}
        <div className="flex-1 overflow-y-auto p-4 md:p-6 custom-scrollbar">
           {activeView === 'monitor' ? (
             <div className="max-w-[1600px] mx-auto space-y-6">
                <div className="gb-card p-5 md:p-6">
                  {dashboardError && (
                    <div className="mb-4 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800">
                      {dashboardError}
                    </div>
                  )}
                  <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
                    <div>
                      <div className="text-xs text-slate-500 font-semibold">Command Center</div>
                      <h1 className="text-2xl font-bold text-slate-900 mt-1">教学任务指挥中心</h1>
                      <p className="text-slate-500 text-sm mt-1">集中编排爬取、批改与日志，保持任务链路清晰可控</p>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      <Button size="sm" onClick={() => setActiveView('crawl')}>发起爬取</Button>
                      <Button size="sm" onClick={() => setActiveView('grade')}>批改作业</Button>
                      <Button size="sm" variant="secondary" onClick={() => setActiveView('config')}>系统配置</Button>
                      <Button size="sm" variant="ghost" onClick={() => setActiveView('logs')}>运行日志</Button>
                    </div>
                  </div>

                  <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 mt-5">
                    <div className="lg:col-span-6">
                      <label className="text-xs text-slate-500 font-semibold">全局过滤</label>
                      <input
                        className="mt-2 w-full dv-input rounded-md px-3 py-2 text-sm text-slate-700 focus-ring"
                        placeholder="搜索任务 ID / 类型"
                        value={commandQuery}
                        onChange={(e) => setCommandQuery(e.target.value)}
                      />
                    </div>
                    <div className="lg:col-span-3">
                      <label className="text-xs text-slate-500 font-semibold">状态</label>
                      <select
                        className="mt-2 w-full dv-input rounded-md px-3 py-2 text-sm text-slate-700 focus-ring"
                        value={commandStatus}
                        onChange={(e) => setCommandStatus(e.target.value as any)}
                      >
                        <option value="all">全部</option>
                        <option value="running">运行中</option>
                        <option value="pending">等待中</option>
                        <option value="success">已完成</option>
                        <option value="failed">失败</option>
                      </select>
                    </div>
                    <div className="lg:col-span-3">
                      <label className="text-xs text-slate-500 font-semibold">任务类型</label>
                      <select
                        className="mt-2 w-full dv-input rounded-md px-3 py-2 text-sm text-slate-700 focus-ring"
                        value={commandType}
                        onChange={(e) => setCommandType(e.target.value as any)}
                      >
                        <option value="all">全部类型</option>
                        <option value="crawl">数据采集</option>
                        <option value="grade">作业批改</option>
                        <option value="upload">模板上传</option>
                      </select>
                    </div>
                  </div>
                  <div className="mt-4 text-xs text-slate-500">
                    当前筛选显示 <span className="font-mono text-slate-700">{commandFilteredTasks.length}</span> / {tasks.length} 条任务
                  </div>
                </div>

                <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 md:gap-6">
                   <DashboardTrendChart />
                   <div className="xl:col-span-3">
                      <div className="gb-card p-5">
                        <div className="text-xs text-slate-500 font-semibold">任务流引导</div>
                        <div className="mt-4 space-y-3 text-sm">
                          <FlowRow step="1" title="登录学习通" detail="建立会话与课程列表" />
                          <FlowRow step="2" title="选择作业" detail="锁定课程/班级/作业" />
                          <FlowRow step="3" title="发起爬取" detail="生成任务并追踪进度" />
                          <FlowRow step="4" title="批改复核" detail="查看日志与结果包" />
                        </div>
                      </div>
                   </div>
                </div>

                {/* Bottom: Task Lanes & Logs */}
                <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 md:gap-6 xl:min-h-[520px]">
                  <div className="xl:col-span-8 gb-card flex flex-col overflow-hidden">
                     <div className="px-6 py-4 border-b border-slate-200 bg-slate-50 flex justify-between items-center">
                        <div>
                          <h3 className="font-bold text-slate-900 text-sm">任务分区</h3>
                          <div className="text-xs text-slate-500 mt-1">按状态分区，快速锁定风险与瓶颈</div>
                        </div>
                        <Button size="sm" variant="secondary" onClick={() => setActiveView('tasks')}>进入任务管理</Button>
                     </div>
                     <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4 p-4 border-b border-slate-200 bg-white">
                        <TaskLane title="运行中" tone="blue" tasks={commandLaneTasks.running} onSelect={setActiveTaskId} />
                        <TaskLane title="等待中" tone="amber" tasks={commandLaneTasks.pending} onSelect={setActiveTaskId} />
                        <TaskLane title="已完成" tone="emerald" tasks={commandLaneTasks.success} onSelect={setActiveTaskId} />
                        <TaskLane title="失败" tone="rose" tasks={commandLaneTasks.failed} onSelect={setActiveTaskId} />
                     </div>
                     <div className="flex-1 min-h-0">
                       <TaskList
                          tasks={commandFilteredTasks}
                          activeTaskId={activeTaskId}
                          onSelectTask={setActiveTaskId}
                          onStopTask={handleStopTask}
                          onDeleteTask={handleDeleteTask}
                          progressMap={progressMap}
                       />
                     </div>
                  </div>
                  
                  <div className="xl:col-span-4 gb-card flex flex-col overflow-hidden">
                     <div className="px-4 py-3 border-b border-slate-200 bg-slate-50">
                        <div className="text-xs text-slate-500 font-semibold">实时日志</div>
                        <div className="text-xs text-slate-500 mt-1">聚焦当前执行任务的流水输出</div>
                     </div>
                     <LogViewer taskId={monitorLogTaskId} />
                  </div>
                </div>

             </div>
           ) : activeView === 'crawl' ? (
              <CourseCrawlView />
           ) : activeView === 'grade' ? (
              <GradeHomeworkView onEditState={setEditState} />
           ) : activeView === 'appeals' ? (
              <PlagiarismReviewAuditView />
           ) : activeView === 'tasks' ? (
              <TaskManagementView 
                 tasks={taskHistory} 
                 activeTaskId={activeTaskId} 
                 onSelectTask={setActiveTaskId} 
                 onStopTask={handleStopTask}
                 onDeleteTask={handleDeleteTask}
                 progressMap={progressMap}
                 onLoadMore={() => loadTaskHistory(false)}
                 onRefresh={() => loadTaskHistory(true)}
                 hasMore={taskHistoryHasMore}
                 isLoading={taskHistoryLoading}
              />
           ) : activeView === 'config' ? (
             <div className="gb-card max-w-6xl mx-auto h-full overflow-hidden">
               <ConfigPanel configs={configs} onUpdate={setConfigs} />
             </div>
           ) : activeView === 'data' ? (
              <DataBrowserView />
           ) : activeView === 'logs' ? (
              <FullLogView
                tasks={taskHistory}
                onLoadMore={() => loadTaskHistory(false)}
                hasMore={taskHistoryHasMore}
                isLoading={taskHistoryLoading}
              />
           ) : (
             <div className="text-center py-20">
               <div className="text-slate-500 mb-4">页面加载错误</div>
               <Button onClick={() => setActiveView('monitor')}>返回仪表盘</Button>
             </div>
           )}
        </div>
      </main>
    </div>
  );
};

// --- Sub Components ---

const NavItem = ({active, icon, label, onClick}: {active: boolean, icon: React.ReactNode, label: string, onClick?: () => void}) => (
  <button 
    onClick={onClick}
    className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-md text-sm font-medium transition-all duration-200 group ${
      active 
        ? 'bg-blue-50 text-blue-700 border border-blue-200 shadow-sm' 
        : 'text-slate-600 hover:text-slate-900 hover:bg-slate-100 border border-transparent'
    }`}
  >
    <div className={`w-5 h-5 transition-colors ${active ? 'text-blue-600' : 'text-slate-500 group-hover:text-slate-700'}`}>
       <svg viewBox="0 0 24 24" fill="currentColor">{icon}</svg>
    </div>
    {label}
  </button>
);

const FlowRow = ({ step, title, detail }: { step: string; title: string; detail: string }) => (
  <div className="flex items-start gap-3">
    <div className="w-6 h-6 rounded-full bg-slate-100 border border-slate-200 text-[10px] font-mono flex items-center justify-center text-slate-600">
      {step}
    </div>
    <div>
      <div className="text-sm font-semibold text-slate-900">{title}</div>
      <div className="text-xs text-slate-500 mt-0.5">{detail}</div>
    </div>
  </div>
);

const TaskLane = ({ title, tone, tasks, onSelect }: { title: string; tone: 'blue' | 'amber' | 'emerald' | 'rose'; tasks: Task[]; onSelect: (id: string) => void }) => {
  const toneMap: Record<string, string> = {
    blue: 'border-blue-200 bg-blue-50 text-blue-700',
    amber: 'border-amber-200 bg-amber-50 text-amber-700',
    emerald: 'border-emerald-200 bg-emerald-50 text-emerald-700',
    rose: 'border-rose-200 bg-rose-50 text-rose-700',
  };
  return (
    <div className={`rounded-xl border p-3 ${toneMap[tone]}`}>
      <div className="flex items-center justify-between">
        <span className="text-xs uppercase tracking-wider font-semibold">{title}</span>
        <span className="text-xs font-mono">{tasks.length}</span>
      </div>
      <div className="mt-3 space-y-2">
        {tasks.length === 0 ? (
          <div className="text-[10px] text-slate-500">暂无任务</div>
        ) : (
          tasks.slice(0, 3).map(task => (
            <button
              key={task.id}
              onClick={() => onSelect(task.id)}
              className="w-full text-left px-2 py-1 rounded bg-white/70 border border-white/70 hover:bg-white transition-colors"
            >
              <div className="text-[11px] font-mono text-slate-700 truncate">{task.id}</div>
              <div className="text-[10px] text-slate-500 uppercase">{task.type}</div>
            </button>
          ))
        )}
      </div>
    </div>
  );
};
