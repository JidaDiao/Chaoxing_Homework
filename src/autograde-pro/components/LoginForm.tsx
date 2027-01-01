
import React, { useState } from 'react';
import { mockApi, UnauthorizedError } from '../services/mockApi';
import { Button } from './ui/Button';
import { MascotLogo } from './ui/MascotLogo';

interface LoginFormProps {
  notice?: string;
  onLoginSuccess: () => void;
}

export const LoginForm: React.FC<LoginFormProps> = ({ notice, onLoginSuccess }) => {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState('');

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isLoading) return;
    if (!username.trim() || !password) {
      setError('请输入账号和密码');
      return;
    }
    setIsLoading(true);
    setError('');
    try {
      await mockApi.login(username.trim(), password);
      onLoginSuccess();
    } catch (err) {
      setError(err instanceof UnauthorizedError
        ? '账号或密码错误，请重新输入'
        : '登录失败，请检查网络或稍后重试');
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="h-full overflow-y-auto flex relative px-4 py-10">
      <div className="m-auto w-full max-w-[420px] p-9 dv-card relative z-20 anim-fade-up">
        
        <div className="mb-8 flex flex-col items-center text-center">
          <div className="w-14 h-14 mb-4 rounded-2xl flex items-center justify-center border border-blue-200 bg-blue-50 text-blue-700 shadow-sm">
             <MascotLogo className="w-7 h-7" />
          </div>
          <h1 className="text-2xl font-bold text-slate-900 mb-1 tracking-tight">AutoGrade Pro</h1>
          <p className="text-slate-500 text-xs uppercase tracking-widest font-semibold">System Access</p>
        </div>

        <form onSubmit={handleSubmit} className="space-y-5">
          <div>
            <label htmlFor="username" className="block text-[10px] font-bold text-slate-500 uppercase mb-2">账号 (Account)</label>
            <input 
              type="text"
              id="username"
              name="username"
              autoComplete="username"
              required
              disabled={isLoading}
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="w-full dv-input rounded-xl px-4 py-3 text-sm focus-ring"
              placeholder="请输入账号"
            />
          </div>
          
          <div>
            <label htmlFor="password" className="block text-[10px] font-bold text-slate-500 uppercase mb-2">密码 (Password)</label>
            <input 
              type="password"
              id="password"
              name="password"
              autoComplete="current-password"
              required
              disabled={isLoading}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full dv-input rounded-xl px-4 py-3 text-sm focus-ring"
              placeholder="请输入密码"
            />
          </div>

          {notice && !error && <p role="status" className="text-sm text-slate-600">{notice}</p>}
          {error && (
            <div role="alert" className="text-rose-700 text-xs bg-rose-50 p-3 border border-rose-200 rounded-lg flex items-center gap-2">
               <span className="block w-1.5 h-1.5 bg-rose-500 rounded-full"></span>
               {error}
            </div>
          )}

          <Button 
            type="submit" 
            className="w-full py-3 mt-4" 
            isLoading={isLoading} 
          >
            立即登录
          </Button>
        </form>

      </div>
    </div>
  );
};
