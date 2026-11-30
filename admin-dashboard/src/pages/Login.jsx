import { useState } from 'react'
import { auth } from '../services/api'

export default function LoginPage({ onLogin }) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [name, setName] = useState('')
  const [buildingId, setBuildingId] = useState('bldg_001')
  const [mode, setMode] = useState('login')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')

  const handleLogin = async (e) => {
    e.preventDefault()
    setLoading(true)
    setError('')
    setSuccess('')
    try {
      if (mode === 'login') {
        const data = await auth.login(email, password)
        onLogin(data)
      } else {
        await auth.register(name, email, password, buildingId)
        setPassword('')
        setMode('login')
        setSuccess('Account created. Sign in with your new email and password.')
      }
    } catch (err) {
      setError(err.message || 'Login failed')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="login-shell" style={{
      minHeight: '100vh',
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'center',
      background: 'var(--bg-primary)',
      padding: 20,
    }}>
      {/* Background glow */}
      <div className="login-glow" style={{
        position: 'fixed', top: '20%', left: '50%', transform: 'translateX(-50%)',
        width: 600, height: 600,
        background: 'radial-gradient(circle, rgba(239,68,68,0.08) 0%, transparent 70%)',
        pointerEvents: 'none',
      }} />

      <div className="login-panel" style={{
        width: '100%', maxWidth: 400,
        background: 'var(--bg-card)',
        border: '1px solid var(--border)',
        borderRadius: 'var(--radius-xl)',
        padding: 40,
        boxShadow: '0 24px 80px rgba(0,0,0,0.5)',
        position: 'relative',
      }}>
        {/* Logo */}
        <div style={{ textAlign: 'center', marginBottom: 32 }}>
          <div className="login-mark" style={{
            width: 56, height: 56,
            background: 'linear-gradient(135deg, var(--danger), #f97316)',
            borderRadius: 16,
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            fontSize: 28, margin: '0 auto 14px',
            boxShadow: '0 0 32px rgba(239,68,68,0.4)',
          }}>🆘</div>
          <div style={{ fontSize: '1.6rem', fontWeight: 800, letterSpacing: '-0.03em', color: 'var(--text-primary)' }}>ResQ</div>
          <div style={{ fontSize: '0.82rem', color: 'var(--text-muted)', marginTop: 4 }}>Emergency Management · {mode === 'login' ? 'Sign in' : 'Create occupant account'}</div>
        </div>

        <form onSubmit={handleLogin}>
          {mode === 'register' && <>
          <div className="form-group">
            <label className="form-label">Full name</label>
            <input className="form-input" value={name} onChange={e => setName(e.target.value)} required maxLength={128} />
          </div>
          <div className="form-group">
            <label className="form-label">Building ID</label>
            <input className="form-input" value={buildingId} onChange={e => setBuildingId(e.target.value)} required />
          </div>
          </>}
          <div className="form-group">
            <label className="form-label">Email</label>
            <input
              className="form-input"
              type="email"
              value={email}
              onChange={e => setEmail(e.target.value)}
              required
            />
          </div>
          <div className="form-group">
            <label className="form-label">Password</label>
            <input
              className="form-input"
              type="password"
              value={password}
              onChange={e => setPassword(e.target.value)}
              minLength={mode === 'register' ? 12 : undefined}
              required
            />
          </div>

          {error && (
            <div style={{
              background: 'var(--danger-dim)', border: '1px solid rgba(239,68,68,0.3)',
              borderRadius: 8, padding: '10px 14px', marginBottom: 16,
              fontSize: '0.82rem', color: 'var(--danger)',
            }}>{error}</div>
          )}
          {success && (
            <div role="status" style={{
              background: 'rgba(34,197,94,0.1)', border: '1px solid rgba(34,197,94,0.3)',
              borderRadius: 8, padding: '10px 14px', marginBottom: 16,
              fontSize: '0.82rem', color: 'var(--success, #22c55e)',
            }}>{success}</div>
          )}

          <button type="submit" className="btn btn-danger btn-lg" style={{ width: '100%', justifyContent: 'center' }} disabled={loading}>
            {loading ? <><span className="spinner" style={{ width: 16, height: 16 }} /> Please wait…</> : mode === 'login' ? '🔐 Sign In' : 'Create account'}
          </button>
        </form>

        <div style={{ marginTop: 16, textAlign: 'center', color: 'var(--text-muted)', fontSize: '.8rem' }}>
          {mode === 'login' ? 'Occupant joining this demo?' : 'Already registered?'}{' '}
          <button type="button" className="btn btn-ghost" onClick={() => { setMode(mode === 'login' ? 'register' : 'login'); setError(''); setSuccess('') }}>
            {mode === 'login' ? 'Create an account' : 'Sign in'}
          </button>
        </div>
      </div>
    </div>
  )
}
