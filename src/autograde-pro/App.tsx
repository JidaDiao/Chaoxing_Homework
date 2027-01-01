import React, { useEffect, useState } from 'react';
import { Dashboard } from './components/Dashboard';
import { DynamicBackground } from './components/DynamicBackground';
import { LoginForm } from './components/LoginForm';
import { Button } from './components/ui/Button';
import { mockApi, UnauthorizedError } from './services/mockApi';
import { CurrentUser } from './types';

type Session =
  | { status: 'checking' | 'loggingOut' | 'checkFailed' | 'logoutFailed' }
  | { status: 'login'; notice?: string }
  | { status: 'ready'; user: CurrentUser };

const App: React.FC = () => {
  const [session, setSession] = useState<Session>({ status: 'checking' });

  useEffect(() => {
    mockApi.setUnauthorizedHandler(() => {
      setSession(previous => previous.status === 'login' ? previous : {
        status: 'login',
        notice: previous.status === 'ready' ? '登录已失效，请重新登录' : undefined,
      });
    });
    const unsubscribe = mockApi.onTokenChange(() => setSession({ status: 'checking' }));
    return () => {
      unsubscribe();
      mockApi.setUnauthorizedHandler();
    };
  }, []);

  useEffect(() => {
    if (session.status !== 'checking') return;
    const controller = new AbortController();
    mockApi.getMe(controller.signal).then(user => {
      if (!controller.signal.aborted) setSession({ status: 'ready', user });
    }).catch(error => {
      if (!controller.signal.aborted && !(error instanceof UnauthorizedError)) {
        setSession({ status: 'checkFailed' });
      }
    });
    return () => controller.abort();
  }, [session]);

  const logout = async () => {
    setSession({ status: 'loggingOut' });
    try {
      await mockApi.logout();
      setSession({
        status: 'login',
        notice: session.status === 'ready' && session.user.auth_disabled
          ? '当前为本机免登模式，刷新页面可重新进入。'
          : undefined,
      });
    } catch (error) {
      if (!(error instanceof UnauthorizedError)) setSession({ status: 'logoutFailed' });
    }
  };

  return (
    <div className="min-h-screen text-slate-900 font-sans selection:bg-amber-200/70 bg-background relative antialiased">
      <DynamicBackground />
      <div className="relative z-10 h-screen flex flex-col">
        {session.status === 'ready' ? (
          <Dashboard user={session.user} onLogout={logout} />
        ) : session.status === 'login' ? (
          <LoginForm notice={session.notice} onLoginSuccess={() => setSession({ status: 'checking' })} />
        ) : session.status === 'checkFailed' || session.status === 'logoutFailed' ? (
          <div className="m-auto dv-card p-6 text-sm text-center space-y-4">
            <p role="alert">{session.status === 'logoutFailed'
              ? '本地令牌已清除，服务器会话可能仍然有效。请重试退出。'
              : '无法确认登录状态，请检查网络或服务是否可用。'}</p>
            <Button onClick={session.status === 'logoutFailed' ? logout : () => setSession({ status: 'checking' })}>
              重试
            </Button>
          </div>
        ) : (
          <p role="status" className="m-auto text-sm text-slate-600">
            {session.status === 'loggingOut' ? '正在退出登录…' : '正在检查登录状态…'}
          </p>
        )}
      </div>
    </div>
  );
};

export default App;
