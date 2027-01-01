
import React, { useState, useEffect } from 'react';
import { Task, TaskProgress, TaskResult } from '../types';
import { TaskList } from './TaskList';
import { Button } from './ui/Button';
import { mockApi } from '../services/mockApi';
import { formatLocalTime } from '../utils/time';
import { ProgressBar } from './ui/ProgressBar';

interface TaskManagementViewProps {
  tasks: Task[];
  activeTaskId: string | null;
  onSelectTask: (id: string) => void;
  onStopTask: (id: string) => void;
  onDeleteTask: (id: string) => void;
  progressMap?: Record<string, TaskProgress>;
  onLoadMore?: () => void;
  onRefresh?: () => void;
  hasMore?: boolean;
  isLoading?: boolean;
}

export const TaskManagementView: React.FC<TaskManagementViewProps> = ({ 
  tasks,
  activeTaskId,
  onSelectTask,
  onStopTask,
  onDeleteTask,
  progressMap = {},
  onLoadMore,
  onRefresh,
  hasMore = false,
  isLoading = false,
}) => {
  const [filter, setFilter] = useState<'all' | 'running' | 'pending' | 'success' | 'failed'>('all');
  const [query, setQuery] = useState('');
  const [typeFilter, setTypeFilter] = useState<'all' | 'crawl' | 'grade' | 'upload'>('all');
  const [taskResult, setTaskResult] = useState<TaskResult | null>(null);

  const normalizedQuery = query.trim().toLowerCase();
  const matchesQuery = (task: Task) => {
    if (!normalizedQuery) return true;
    return task.id.toLowerCase().includes(normalizedQuery) || task.type.toLowerCase().includes(normalizedQuery);
  };
  const matchesType = (task: Task) => (typeFilter === 'all' ? true : task.type === typeFilter);
  const filtered = tasks.filter(t => (filter === 'all' ? true : t.status === filter))
    .filter(matchesQuery)
    .filter(matchesType);
  const selectedTask = tasks.find(t => t.id === activeTaskId);
  const selectedProgress = selectedTask ? progressMap[selectedTask.id] : undefined;

  const statusCounts = tasks.reduce((acc, task) => {
    acc.all += 1;
    acc[task.status] = (acc[task.status] || 0) + 1;
    return acc;
  }, { all: 0, running: 0, pending: 0, success: 0, failed: 0, stopped: 0 } as Record<string, number>);

  const flowSteps = [
    { title: '连接学习通', detail: '登录并校验会话' },
    { title: '选择作业', detail: '锁定课程/班级' },
    { title: '发起任务', detail: '爬取或批改' },
    { title: '复核结果', detail: '查看日志/输出' },
  ];

  const clearFilters = () => {
    setFilter('all');
    setQuery('');
    setTypeFilter('all');
  };

  useEffect(() => {
    if (!selectedTask) {
      return;
    }
    setTaskResult(null);
    if (selectedTask.type !== 'grade' || selectedTask.status !== 'success') {
      return;
    }
    mockApi.getTaskResults(selectedTask.id).then(setTaskResult).catch(() => {});
  }, [selectedTask?.id, selectedTask?.status, selectedTask?.type]);

  const handleResume = async (id: string) => {
      try {
          await mockApi.resumeTask(id);
          alert('任务已恢复');
      } catch (e: any) {
          alert('恢复失败: ' + e.message);
      }
  };
  
  const handleRetry = async (id: string) => {
      try {
          await mockApi.retryTask(id);
          alert('重试任务已创建');
      } catch (e: any) {
          alert('重试失败: ' + e.message);
      }
  };

  const handleDownloadResults = (id: string) => {
      mockApi.downloadTaskResults(id).catch(e => alert(e.message));
  };
  
  const handleDownloadLogs = (id: string) => {
      mockApi.downloadTaskLogs(id).catch(e => alert(e.message));
  };
  
  const filterLabels = {
      all: '全部',
      running: '运行中',
      pending: '等待中',
      success: '已完成',
      failed: '失败'
  };

  return (
    <div className="h-full flex flex-col gap-6 max-w-[1600px] mx-auto">
       {/* Header & Controls */}
       <div className="gb-card p-6 rounded-2xl border border-slate-200 shadow-sm">
          <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
            <div>
              <h1 className="text-xl font-bold text-slate-900 tracking-tight">任务管理指挥台</h1>
              <p className="text-slate-500 text-xs mt-1">围绕任务队列、状态分区与执行日志的统一调度视图</p>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="secondary" onClick={onRefresh} disabled={!onRefresh}>
                刷新列表
              </Button>
              <Button size="sm" variant="ghost" onClick={clearFilters}>
                清空过滤
              </Button>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 mt-5">
            <div className="lg:col-span-6">
              <label className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">全局过滤</label>
              <input
                className="mt-2 w-full dv-input rounded-md px-3 py-2 text-sm text-slate-700 focus-ring"
                placeholder="输入任务 ID 或类型关键词"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </div>
            <div className="lg:col-span-3">
              <label className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">任务类型</label>
              <select
                className="mt-2 w-full dv-input rounded-md px-3 py-2 text-sm text-slate-700 focus-ring"
                value={typeFilter}
                onChange={(e) => setTypeFilter(e.target.value as any)}
              >
                <option value="all">全部类型</option>
                <option value="crawl">数据采集</option>
                <option value="grade">作业批改</option>
                <option value="upload">模板上传</option>
              </select>
            </div>
            <div className="lg:col-span-3">
              <label className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">状态筛选</label>
              <select
                className="mt-2 w-full dv-input rounded-md px-3 py-2 text-sm text-slate-700 focus-ring"
                value={filter}
                onChange={(e) => setFilter(e.target.value as any)}
              >
                {(['all', 'running', 'pending', 'success', 'failed'] as const).map((f) => (
                  <option key={f} value={f}>
                    {filterLabels[f]} ({f === 'all' ? statusCounts.all : statusCounts[f] || 0})
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-5 gap-3 mt-5">
            <StatusCard title="全部任务" count={statusCounts.all} active={filter === 'all'} tone="slate" onClick={() => setFilter('all')} />
            <StatusCard title="运行中" count={statusCounts.running} active={filter === 'running'} tone="blue" onClick={() => setFilter('running')} />
            <StatusCard title="等待中" count={statusCounts.pending} active={filter === 'pending'} tone="amber" onClick={() => setFilter('pending')} />
            <StatusCard title="已完成" count={statusCounts.success} active={filter === 'success'} tone="emerald" onClick={() => setFilter('success')} />
            <StatusCard title="失败" count={statusCounts.failed} active={filter === 'failed'} tone="rose" onClick={() => setFilter('failed')} />
          </div>
       </div>

       <div className="gb-card p-4 bg-slate-50 border border-slate-200">
          <div className="text-xs text-slate-500 font-semibold uppercase tracking-wider">任务流引导</div>
          <div className="grid grid-cols-1 md:grid-cols-4 gap-3 mt-3">
            {flowSteps.map((step, index) => (
              <div key={step.title} className="rounded-lg border border-slate-200 bg-white p-3">
                <div className="text-[10px] text-slate-400 font-mono">Step {index + 1}</div>
                <div className="text-sm font-semibold text-slate-900">{step.title}</div>
                <div className="text-xs text-slate-500 mt-1">{step.detail}</div>
              </div>
            ))}
          </div>
       </div>

       {/* Main Content: List + Details */}
       <div className="flex-1 grid grid-cols-1 xl:grid-cols-12 gap-4 md:gap-6 min-h-0">
          <div className={`${selectedTask ? 'col-span-12 xl:col-span-8' : 'col-span-12'} gb-card flex flex-col overflow-hidden transition-all duration-300`}>
             <div className="flex-1 min-h-0">
               <TaskList 
                  tasks={filtered} 
                  activeTaskId={activeTaskId} 
                  onSelectTask={onSelectTask} 
                  onStopTask={onStopTask} 
                  onDeleteTask={onDeleteTask}
                  progressMap={progressMap}
               />
             </div>
             <div className="px-4 py-3 border-t border-slate-200 bg-slate-50 flex items-center justify-between text-xs text-slate-500">
               <div>显示 {filtered.length} / {tasks.length} 条任务</div>
               <Button
                 size="sm"
                 variant="secondary"
                 onClick={onLoadMore}
                 disabled={!hasMore || isLoading || !onLoadMore}
               >
                 {isLoading ? '加载中...' : hasMore ? '加载更多' : '没有更多'}
               </Button>
             </div>
          </div>
          
          {selectedTask && (
             <div className="col-span-12 xl:col-span-4 gb-card flex flex-col border-l-4 border-l-blue-500/30 bg-white overflow-hidden">
                <div className="p-6 pb-4 border-b border-slate-200 flex justify-between items-start">
                   <div>
                      <h3 className="text-lg font-bold text-slate-900">任务详情</h3>
                      <div className="text-xs text-slate-500 font-mono mt-1">{selectedTask.id}</div>
                   </div>
                   <button onClick={() => onSelectTask('')} className="text-slate-400 hover:text-slate-900">
                      <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" /></svg>
                   </button>
                </div>

                <div className="flex-1 overflow-y-auto p-6 space-y-6 text-sm">
                   {/* Actions Bar */}
                   <div className="grid grid-cols-2 gap-3">
                       <Button size="sm" variant="secondary" onClick={() => handleDownloadResults(selectedTask.id)}>
                          <svg className="w-4 h-4 mr-2" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4" /></svg>
                          结果包 (ZIP)
                       </Button>
                       <Button size="sm" variant="secondary" onClick={() => handleDownloadLogs(selectedTask.id)}>
                          <svg className="w-4 h-4 mr-2" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" /></svg>
                          日志文件
                       </Button>
                   </div>

                   {selectedTask.status === 'running' && selectedProgress && (
                     <div className="mt-2">
                       <ProgressBar value={selectedProgress.percent} status={selectedProgress.status} />
                     </div>
                   )}

                   <div className="grid grid-cols-2 gap-4">
                      <DetailItem label="类型" value={selectedTask.type === 'crawl' ? '数据采集' : '作业批改'} />
                      <DetailItem label="状态" value={
                        <span className={`inline-flex items-center gap-1.5 font-bold ${
                            selectedTask.status === 'success' ? 'text-emerald-600' :
                            selectedTask.status === 'failed' ? 'text-rose-600' :
                            selectedTask.status === 'running' ? 'text-blue-600' : 'text-slate-500'
                        }`}>
                            <span className={`w-2 h-2 rounded-full ${
                                selectedTask.status === 'success' ? 'bg-emerald-500' :
                                selectedTask.status === 'failed' ? 'bg-rose-500' :
                                selectedTask.status === 'running' ? 'bg-blue-500 animate-pulse' : 'bg-slate-400'
                            }`}></span>
                            {selectedTask.status.toUpperCase()}
                        </span>
                      } />
                   </div>

                   <div className="grid grid-cols-1 gap-4">
                      <DetailItem label="开始时间" value={formatLocalTime(selectedTask.start_time)} />
                      <DetailItem label="结束时间" value={formatLocalTime(selectedTask.end_time)} />
                   </div>
                   
                   {selectedTask.error_message && (
                     <div className="p-3 bg-rose-50 border border-rose-200 rounded text-rose-700 text-xs">
                        <div className="font-bold mb-1 flex items-center gap-1">
                           <svg className="w-3 h-3" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" /></svg>
                           错误信息
                        </div>
                        {selectedTask.error_message}
                     </div>
                   )}
                   
                   {/* Results File List */}
                   <div>
                        <div className="text-[10px] text-slate-500 uppercase font-bold mb-2 tracking-wider">输出文件清单</div>
                        <div className="bg-slate-50 rounded border border-slate-200 p-2 max-h-40 overflow-y-auto custom-scrollbar">
                            {taskResult ? (
                                <ul className="space-y-1">
                                    {taskResult.files.map((f, i) => (
                                        <li key={i} className="flex items-center gap-2 text-xs text-slate-600 hover:text-slate-900 cursor-pointer">
                                            <svg className="w-3 h-3 text-slate-400" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M7 21h10a2 2 0 002-2V9.414a1 1 0 00-.293-.707l-5.414-5.414A1 1 0 0012.586 3H7a2 2 0 00-2 2v14a2 2 0 002 2z" /></svg>
                                            {f}
                                        </li>
                                    ))}
                                </ul>
                            ) : (
                                <div className="text-slate-500 text-xs italic text-center py-2">Loading files...</div>
                            )}
                        </div>
                   </div>

                   {selectedTask.result_path && (
                     <div className="p-3 bg-emerald-50 border border-emerald-200 rounded text-emerald-700 text-xs">
                        <div className="font-bold mb-1 flex items-center gap-1">
                           <svg className="w-3 h-3" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" /></svg>
                           Result Path
                        </div>
                        <code className="break-all font-mono opacity-80">{selectedTask.result_path}</code>
                     </div>
                   )}
                   
                   {selectedTask.retry_of && (
                     <DetailItem label="重试来源" value={selectedTask.retry_of} />
                   )}
                </div>
                
                {/* Resume / Retry Actions */}
                {(selectedTask.status === 'failed' || selectedTask.status === 'stopped') && (
                    <div className="p-4 border-t border-slate-200 bg-slate-50 grid grid-cols-2 gap-3">
                         <Button variant="danger" className="w-full text-xs" onClick={() => handleResume(selectedTask.id)}>
                            <svg className="w-3 h-3 mr-1.5" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M14.752 11.168l-3.197-2.132A1 1 0 0010 9.87v4.263a1 1 0 001.555.832l3.197-2.132a1 1 0 000-1.664z" /><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 12a9 9 0 11-18 0 9 9 0 0118 0z" /></svg>
                            从失败点恢复
                         </Button>
                        <Button variant="secondary" className="w-full text-xs" onClick={() => handleRetry(selectedTask.id)}>
                            <svg className="w-3 h-3 mr-1.5" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" /></svg>
                            创建重试任务
                        </Button>
                    </div>
                )}
             </div>
          )}
       </div>
    </div>
  );
};

const DetailItem = ({label, value}: {label: string, value: React.ReactNode}) => (
  <div>
    <div className="text-[10px] text-slate-500 uppercase font-bold mb-1 tracking-wider">{label}</div>
    <div className="text-slate-700 font-mono break-all text-sm">{value}</div>
  </div>
);

const StatusCard = ({ title, count, active, tone, onClick }: { title: string; count: number; active: boolean; tone: 'slate' | 'blue' | 'amber' | 'emerald' | 'rose'; onClick: () => void }) => {
  const toneMap: Record<string, string> = {
    slate: 'border-slate-200 bg-slate-50 text-slate-600',
    blue: 'border-blue-200 bg-blue-50 text-blue-700',
    amber: 'border-amber-200 bg-amber-50 text-amber-700',
    emerald: 'border-emerald-200 bg-emerald-50 text-emerald-700',
    rose: 'border-rose-200 bg-rose-50 text-rose-700',
  };
  return (
    <button
      onClick={onClick}
      className={`rounded-xl border px-4 py-3 text-left transition-all focus-ring ${
        active ? 'shadow-sm' : 'hover:shadow-sm'
      } ${toneMap[tone]}`}
    >
      <div className="text-[10px] uppercase tracking-wider font-semibold">{title}</div>
      <div className="text-2xl font-bold font-mono mt-1">{count}</div>
    </button>
  );
};
