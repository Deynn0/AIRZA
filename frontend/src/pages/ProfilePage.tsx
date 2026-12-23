import React from 'react';
import { Lock, LogOut, ShieldCheck, User } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import type { AppRoute } from '../App';
import { LoadingSkeleton } from '../components/common/StateViews';

export const ProfilePage: React.FC<{ onNavigate: (route: AppRoute) => void }> = ({ onNavigate }) => {
  const { user, loading, logout } = useAuth();

  if (loading) {
    return (
      <div className="page-stack">
        <LoadingSkeleton rows={2} height={80} />
      </div>
    );
  }

  if (!user) {
    return (
      <div className="page-stack">
        <div className="surface-card protected-card">
          <Lock size={24} className="text-emerald" />
          <h2>Protected Route — Authentication Required</h2>
          <p>
            This profile view requires a valid JWT session from <code>GET /api/v1/auth/me</code>.
          </p>
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => onNavigate('/auth')}
          >
            Go to Sign In
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="page-stack">
      <div className="page-header">
        <div>
          <span className="page-eyebrow">Protected Account Profile · /api/v1/auth/me</span>
          <h1>{user.full_name}</h1>
          <p>{user.email}</p>
        </div>
        <button
          type="button"
          className="btn btn-secondary"
          onClick={() => {
            void logout();
            onNavigate('/dashboard');
          }}
        >
          <LogOut size={14} />
          <span>Sign Out</span>
        </button>
      </div>

      <div className="kpi-grid">
        <div className="surface-card">
          <div className="card-header-row">
            <h4>Account Details</h4>
            <User size={16} />
          </div>
          <dl className="detail-dl">
            <div>
              <dt>User ID</dt>
              <dd className="mono-cell">#{user.id}</dd>
            </div>
            <div>
              <dt>Full Name</dt>
              <dd>{user.full_name}</dd>
            </div>
            <div>
              <dt>Email</dt>
              <dd>{user.email}</dd>
            </div>
            <div>
              <dt>Status</dt>
              <dd>
                <span className="status-pill status-pill--live">
                  <ShieldCheck size={12} /> {user.is_active ? 'Active' : 'Inactive'}
                </span>
              </dd>
            </div>
          </dl>
        </div>
      </div>
    </div>
  );
};
