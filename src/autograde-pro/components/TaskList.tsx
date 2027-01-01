
import React from 'react';
import { Task, TaskProgress } from '../types';
import { diffSeconds } from '../utils/time';
import { ProgressBar } from './ui/ProgressBar';

interface TaskListProps {
  tasks: Task[];
  activeTaskId: string | null;
  onSelectTask: (id: string) => void;
  onStopTask: (id: string) => void;
  onDeleteTask: (id: string) => void;
  progressMap?: Record<string, TaskProgress>;
}

export const TaskList: React.FC<TaskListProps> = ({ tasks, activeTaskId, onSelectTask, onStopTask, onDeleteTask, progressMap = {} }) => {
  return (
    <div className="flex flex-col h-full bg-white">
      {/* Table Header */}
      <div className="grid grid-cols-12 gap-4 px-6 py-3 border-b border-slate-200 text-[10px] font-bold text-slate-500 uppercase tracking-widest bg-slate-50">
        <div className="col-span-3">状态 (Status)</div>
        <div className="col-span-4">任务 ID / 类型</div>
        <div className="col-span-3">耗时 (Duration)</div>
        <div className="col-span-2 text-right">操作</div>
      </div>

      <div className="overflow-y-auto flex-1 custom-scrollbar">
        {tasks.map((task) => {
          const progress = progressMap[task.id];
          return (
          <div 
            key={task.id} 
            onClick={() => onSelectTask(task.id)}
            className={`
              grid grid-cols-12 gap-4 px-6 py-3 items-center cursor-pointer border-b border-slate-100 transition-colors
              ${activeTaskId === task.id ? 'bg-blue-50' : 'hover:bg-slate-50'}
            `}
          >
            {/* Status */}
            <div className="col-span-3">
               <StatusDot status={task.status} />
            </div>

            {/* ID */}
            <div className="col-span-4 flex flex-col">
               <span className="text-slate-900 text-xs font-medium">{task.id}</span>
               <span className="text-[10px] text-slate-500">
                 {task.type === 'crawl'
                   ? '数据采集 (Crawl)'
                   : task.type === 'upload'
                   ? '模板上传 (Upload)'
                   : '自动批改 (Grade)'}
               </span>
            </div>

            {/* Time */}
            <div className="col-span-3 text-slate-500 font-mono text-xs">
              {task.end_time 
                 ? (diffSeconds(task.start_time, task.end_time)?.replace(' 秒', 's') || '0.0s')
                 : '进行中...'
              }
            </div>

            {/* Action */}
            <div className="col-span-2 flex justify-end">
               {task.status === 'running' ? (
                 <button 
                   onClick={(e) => { e.stopPropagation(); onStopTask(task.id); }}
                   className="text-slate-400 hover:text-amber-600 p-1"
                   title="暂停任务"
                 >
                   <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                     <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10 9v6m4-6v6M6 4h12a2 2 0 012 2v12a2 2 0 01-2 2H6a2 2 0 01-2-2V6a2 2 0 012-2z" />
                   </svg>
                 </button>
               ) : (
                 <button 
                   onClick={(e) => { e.stopPropagation(); onDeleteTask(task.id); }}
                   className="text-slate-400 hover:text-rose-600 p-1"
                   title="删除任务"
                 >
                   <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                     <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6M9 7h6m2 0H7m2-3h6a1 1 0 011 1v2H8V5a1 1 0 011-1z" />
                   </svg>
                 </button>
               )}
            </div>
            {task.status === 'running' && progress && (
              <div className="col-span-12 pt-2">
                <ProgressBar value={progress.percent} status={progress.status} compact />
              </div>
            )}
          </div>
        )})}
      </div>
    </div>
  );
};

const StatusDot = ({status}: {status: string}) => {
  const map: Record<string, {color: string, label: string}> = {
    running: { color: 'bg-blue-500', label: '运行中' },
    success: { color: 'bg-emerald-500', label: '已完成' },
    failed: { color: 'bg-rose-500', label: '失败' },
    stopped: { color: 'bg-slate-400', label: '已停止' },
  };
  const s = map[status] || { color: 'bg-amber-500', label: '等待中' };
  return (
    <div className="flex items-center gap-2">
      <div className={`w-2 h-2 rounded-full ${s.color} ${status === 'running' ? 'animate-pulse' : ''}`}></div>
      <span className="text-xs text-slate-600 font-medium">{s.label}</span>
    </div>
  );
}
