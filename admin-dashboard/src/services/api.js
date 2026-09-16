/**
 * ResQ API Service
 * Centralised HTTP + WebSocket communication with the backend.
 */

const API_BASE = import.meta.env.VITE_API_URL || 'http://localhost:8000'
const WS_BASE  = import.meta.env.VITE_WS_URL  || 'ws://localhost:8000'

// ─── Token Store ─────────────────────────────────────────────────────────────
let _token = localStorage.getItem('resq_token') || ''

export function setToken(t) {
  _token = t
  localStorage.setItem('resq_token', t)
}

export function getToken() { return _token }

function authHeaders() {
  return _token ? { Authorization: `Bearer ${_token}` } : {}
}

// ─── HTTP helpers ─────────────────────────────────────────────────────────────
async function request(method, path, body = null) {
  const opts = {
    method,
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
  }
  if (body) opts.body = JSON.stringify(body)
  const res = await fetch(`${API_BASE}${path}`, opts)
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

const get  = (path)        => request('GET',    path)
const post = (path, body)  => request('POST',   path, body)
const put  = (path, body)  => request('PUT',    path, body)

// ─── Auth ─────────────────────────────────────────────────────────────────────
export const auth = {
  login: async (email, password) => {
    const fd = new URLSearchParams()
    fd.append('username', email)
    fd.append('password', password)
    const res = await fetch(`${API_BASE}/auth/login`, {
      method: 'POST',
      body: fd,
    })
    if (!res.ok) throw new Error('Invalid credentials')
    const data = await res.json()
    setToken(data.access_token)
    return data
  },
  register: (name, email, password) =>
    post('/auth/register', { name, email, password }),
  me: () => get('/auth/me'),
}

// ─── Buildings ────────────────────────────────────────────────────────────────
export const buildings = {
  list: () => get('/buildings/'),
  get: (id) => get(`/buildings/${id}`),
  graph: (id) => get(`/buildings/${id}/graph`),
  state: (id) => get(`/buildings/${id}/state`),
}

// ─── Incidents ────────────────────────────────────────────────────────────────
export const incidents = {
  list: (buildingId, state) => {
    const params = new URLSearchParams()
    if (buildingId) params.append('building_id', buildingId)
    if (state) params.append('state', state)
    return get(`/incidents/?${params}`)
  },
  get: (id) => get(`/incidents/${id}`),
  report: (data) => post('/incidents/report', data),
  verify: (id) => post(`/incidents/${id}/verify`, {}),
  confirm: (id) => post(`/incidents/${id}/confirm`, {}),
  reject: (id) => post(`/incidents/${id}/reject`, {}),
  resolve: (id) => post(`/incidents/${id}/resolve`, {}),
  blockPath: (id, nodeId, edgeId) => post(`/incidents/${id}/block-path`, {
    node_id: nodeId, edge_id: edgeId,
  }),
}

// ─── Sensors ─────────────────────────────────────────────────────────────────
export const sensors = {
  status: (buildingId) => get(`/sensors/${buildingId}`),
  history: (sensorId) => get(`/sensors/${sensorId}/history`),
  simulate: (data) => post('/sensors/simulate', data),
}

// ─── Routing ─────────────────────────────────────────────────────────────────
export const routing = {
  evacuate: (buildingId, startNode) =>
    get(`/routing/evacuate?building_id=${buildingId}&start_node=${startNode}`),
  exits: (buildingId) => get(`/routing/exits/${buildingId}`),
}

// ─── Audit Log ────────────────────────────────────────────────────────────────
export const audit = {
  // Not a dedicated endpoint yet — can query through admin
}

// ─── WebSocket ────────────────────────────────────────────────────────────────
export class ResQWebSocket {
  constructor(buildingId, onMessage, onStatus) {
    this.buildingId = buildingId
    this.onMessage = onMessage
    this.onStatus = onStatus
    this.ws = null
    this._reconnectTimer = null
    this._closed = false
  }

  connect() {
    this._closed = false
    const url = `${WS_BASE}/ws/${this.buildingId}?token=${_token}`
    this.ws = new WebSocket(url)

    this.ws.onopen = () => {
      this.onStatus?.('connected')
      // Request current state on connect
      this.send({ type: 'GET_STATE' })
    }

    this.ws.onmessage = (e) => {
      try {
        const msg = JSON.parse(e.data)
        this.onMessage?.(msg)
      } catch {}
    }

    this.ws.onerror = () => this.onStatus?.('error')

    this.ws.onclose = () => {
      this.onStatus?.('disconnected')
      if (!this._closed) {
        this._reconnectTimer = setTimeout(() => this.connect(), 3000)
      }
    }
  }

  send(msg) {
    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(msg))
    }
  }

  disconnect() {
    this._closed = true
    clearTimeout(this._reconnectTimer)
    this.ws?.close()
  }
}
