
import React, { useState } from 'react';
import { Task } from '../types';
import { LogViewer } from './LogViewer';
import { parseServerTime } from '../utils/time';

interface FullLogViewProps {
  tasks: Task[];
  onLoadMore?: () => void;
  hasMore?: boolean;
  isLoading?: boolean;
}

export const FullLogView: React.FC<FullLogViewProps> = ({
  tasks,
  onLoadMore,
  hasMore = false,
  isLoading = false,
}) => {
  // Sort tasks by time desc
  const sortedTasks = [...tasks].sort((a,b) => {
    const bTime = parseServerTime(b.start_time)?.getTime() || 0;
    const aTime = parseServerTime(a.start_time)?.getTime() || 0;
    return bTime - aTime;
  });
  const [taskQuery, setTaskQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState<'all' | 'running' | 'success' | 'failed' | 'pending' | 'stopped'>('all');
  const normalizedQuery = taskQuery.trim().toLowerCase();
  const visibleTasks = sortedTasks.filter(task => {
    const statusMatch = statusFilter === 'all' ? true : task.status === statusFilter;
    const queryMatch = !normalizedQuery || task.id.toLowerCase().includes(normalizedQuery);
    return statusMatch && queryMatch;
  });
  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(visibleTasks[0]?.id || null);

  React.useEffect(() => {
    if (selectedTaskId && visibleTasks.find(task => task.id === selectedTaskId)) {
      return;
    }
    setSelectedTaskId(visibleTasks[0]?.id || null);
  }, [visibleTasks.length, selectedTaskId]);

  return (
    <div className="h-full grid grid-cols-1 xl:grid-cols-12 gap-4 md:gap-6 max-w-[1600px] mx-auto">
       {/* Sidebar Task List */}
       <div className="col-span-12 xl:col-span-3 gb-card flex flex-col overflow-hidden bg-white">
          <div className="px-4 py-3 border-b border-slate-200 bg-slate-50 flex justify-between items-center">
             <h3 className="font-bold text-slate-900 text-sm">任务日志源</h3>
             <span className="text-[10px] bg-slate-100 text-slate-500 px-1.5 py-0.5 rounded">{visibleTasks.length}</span>
          </div>
          <div className="px-4 py-3 border-b border-slate-200 bg-white space-y-2">
            <input
              className="w-full dv-input rounded-md px-3 py-2 text-xs text-slate-700 focus-ring"
              placeholder="搜索任务 ID"
              value={taskQuery}
              onChange={(e) => setTaskQuery(e.target.value)}
            />
            <select
              className="w-full dv-input rounded-md px-3 py-2 text-xs text-slate-700 focus-ring"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as any)}
            >
              <option value="all">全部状态</option>
              <option value="running">运行中</option>
              <option value="pending">等待中</option>
              <option value="success">已完成</option>
              <option value="failed">失败</option>
              <option value="stopped">已停止</option>
            </select>
          </div>
          <div className="flex-1 overflow-y-auto custom-scrollbar p-2 space-y-1">
             {visibleTasks.map(task => (
                <button
                   key={task.id}
                   onClick={() => setSelectedTaskId(task.id)}
                   className={`w-full text-left px-3 py-2.5 rounded group transition-all flex justify-between items-center border ${
                      selectedTaskId === task.id 
                        ? 'bg-blue-50 border-blue-200 shadow-[inset_0_0_10px_rgba(59,130,246,0.08)]' 
                        : 'bg-transparent border-transparent hover:bg-slate-100 hover:border-slate-200'
                   }`}
                >
                   <div className="truncate min-w-0 pr-2">
                      <div className={`font-mono text-xs font-bold truncate ${selectedTaskId === task.id ? 'text-blue-700' : 'text-slate-600 group-hover:text-slate-900'}`}>
                        {task.id}
                      </div>
                      <div className="text-[10px] text-slate-500 uppercase tracking-wider mt-0.5">{task.type === 'crawl' ? '采集' : '批改'}</div>
                   </div>
                   <div className="flex flex-col items-end gap-1">
                      <div className={`w-1.5 h-1.5 rounded-full ${
                        task.status === 'running' ? 'bg-blue-500 animate-pulse shadow-[0_0_5px_rgba(59,130,246,0.35)]' :
                        task.status === 'success' ? 'bg-emerald-500 shadow-[0_0_5px_rgba(16,185,129,0.35)]' :
                        task.status === 'failed' ? 'bg-rose-500 shadow-[0_0_5px_rgba(244,63,94,0.35)]' : 'bg-slate-400'
                      }`} />
                      <span className="text-[9px] text-slate-500 font-mono">
                        {(parseServerTime(task.start_time) || new Date()).toTimeString().substring(0,5)}
                      </span>
                   </div>
                </button>
             ))}
             {visibleTasks.length === 0 && (
                <div className="text-xs text-slate-500 text-center py-6">暂无任务日志</div>
             )}
          </div>
          <div className="px-4 py-3 border-t border-slate-200 bg-slate-50 flex items-center justify-between text-xs text-slate-500">
            <div>已加载 {tasks.length} 条任务</div>
            <button
              onClick={onLoadMore}
              disabled={!hasMore || isLoading || !onLoadMore}
              className={`px-2 py-1 rounded border text-[10px] uppercase tracking-wider ${
                !hasMore || isLoading || !onLoadMore
                  ? 'bg-slate-100 border-slate-200 text-slate-400'
                  : 'bg-white border-slate-200 text-slate-600 hover:bg-slate-50'
              }`}
            >
              {isLoading ? '加载中...' : hasMore ? '加载更多' : '没有更多'}
            </button>
          </div>
       </div>

       {/* Main Log Viewer */}
       <div className="col-span-12 xl:col-span-9 gb-card flex flex-col overflow-hidden border border-slate-200 shadow-xl relative">
           {/* Decorative header line */}
           <div className="absolute top-0 left-0 right-0 h-[1px] bg-gradient-to-r from-transparent via-blue-500/40 to-transparent"></div>
           <LogViewer taskId={selectedTaskId} />
       </div>
    </div>
  );
};
