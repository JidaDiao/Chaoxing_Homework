
import React, { useEffect, useState, useRef } from 'react';
import { LogMessage } from '../types';
import { mockApi } from '../services/mockApi';

interface LogViewerProps {
  taskId: string | null;
}

export const LogViewer: React.FC<LogViewerProps> = ({ taskId }) => {
  const [logs, setLogs] = useState<LogMessage[]>([]);
  const [filterText, setFilterText] = useState('');
  const [filterLevel, setFilterLevel] = useState<'ALL' | 'INFO' | 'WARN' | 'ERROR'>('ALL');
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!taskId) {
      setLogs([]);
      return;
    }
    setLogs([]);
    const unsubscribe = mockApi.subscribeLogs(taskId, (log) => {
      setLogs(prev => [...prev, log].slice(-2000));
    });
    return () => unsubscribe();
  }, [taskId]);

  useEffect(() => {
    if (filterText === '' && filterLevel === 'ALL') {
       bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
    }
  }, [logs, filterText, filterLevel]);

  const filteredLogs = logs.filter(log => {
     if (filterLevel !== 'ALL' && log.level !== filterLevel) return false;
     if (filterText && !log.message.toLowerCase().includes(filterText.toLowerCase())) return false;
     return true;
  });

  const handleDownload = () => {
      if(taskId) {
          mockApi.downloadTaskLogs(taskId).catch(err => alert('下载失败: ' + err.message));
      }
  };

  const handleClear = async () => {
      if(taskId && confirm('确定要清空该任务的远端日志吗？此操作不可恢复。')) {
          try {
              await mockApi.clearTaskLogs(taskId);
              setLogs([]); // Clear local
          } catch(e: any) {
              alert('清空失败: ' + e.message);
          }
      } else if (!taskId) {
          setLogs([]); // Just clear view
      }
  };

  return (
    <div className="h-full flex flex-col bg-white font-mono text-xs">
      {/* Toolbar */}
      <div className="px-4 py-2 border-b border-slate-200 bg-slate-50 flex justify-between items-center gap-4">
        <div className="flex items-center gap-3 flex-1">
            <span className="text-slate-500 uppercase font-bold tracking-wider text-[10px] shrink-0">控制台 (Console)</span>
            {taskId && <span className="text-blue-700 text-[10px] shrink-0 bg-blue-50 px-1.5 py-0.5 rounded">{taskId}</span>}
            
            {/* Filter Input */}
            <div className="relative flex-1 max-w-[200px]">
               <input 
                 className="w-full bg-white border border-slate-200 rounded px-2 py-1 text-[10px] text-slate-700 focus-ring"
                 placeholder="过滤日志..."
                 value={filterText}
                 onChange={e => setFilterText(e.target.value)}
               />
            </div>
            
            {/* Level Select */}
            <select 
              className="bg-white border border-slate-200 rounded px-2 py-1 text-[10px] text-slate-700 focus-ring"
              value={filterLevel}
              onChange={e => setFilterLevel(e.target.value as any)}
            >
               <option value="ALL">所有级别</option>
               <option value="INFO">INFO</option>
               <option value="WARN">WARN</option>
               <option value="ERROR">ERROR</option>
            </select>
        </div>

        <div className="flex items-center gap-2">
            <button onClick={handleClear} className="p-1 hover:text-slate-900 text-slate-400 transition-colors" title="清空日志 (Remote)">
                <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" /></svg>
            </button>
            <button onClick={handleDownload} className="p-1 hover:text-slate-900 text-slate-400 transition-colors" title="下载日志">
                <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4" /></svg>
            </button>
        </div>
      </div>
      
      {/* Log Content */}
      <div className="flex-1 overflow-y-auto p-3 custom-scrollbar space-y-0.5">
        {!taskId ? (
           <div className="text-slate-500 text-center mt-10 italic">无活动上下文</div>
        ) : filteredLogs.length === 0 ? (
           <div className="text-slate-500 text-center mt-4 text-[10px]">无匹配日志</div>
        ) : filteredLogs.map((log, index) => (
          <div key={index} className="flex gap-2 break-all hover:bg-slate-50 px-1 py-0.5 rounded leading-relaxed">
            <span className="text-slate-500 shrink-0 select-none w-16 text-right">
              {log.timestamp.split('T')[1].substring(0, 8)}
            </span>
            <span className={`shrink-0 w-10 font-bold text-center select-none ${
               log.level === 'ERROR' ? 'text-rose-700 bg-rose-50' : 
               log.level === 'WARN' ? 'text-amber-700 bg-amber-50' : 'text-slate-500 bg-slate-100'
            }`}>
               {log.level}
            </span>
            <span className={
              log.level === 'ERROR' ? 'text-rose-700' : 
              log.level === 'WARN' ? 'text-amber-700' : 
              'text-slate-700'
            }>
              {log.message}
            </span>
          </div>
        ))}
        <div ref={bottomRef} />
      </div>
    </div>
  );
};
