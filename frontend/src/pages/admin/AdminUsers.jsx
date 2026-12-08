import { useEffect, useState } from 'react'
import { Users, RefreshCw, Search, Trash2, AlertTriangle, LoaderCircle } from 'lucide-react'

import api from '../../services/api'
import './AdminUsers.css'

const requestUsers = (search, role) =>
  api
    .get('/users/admin/list', {
      params: { search: search || undefined, role: role || undefined, limit: 100, offset: 0 },
    })
    .then((response) => response.data)

const usersError = (err) => err.response?.data?.detail || 'Unable to load users. Please try again.'

function AdminUsers() {
  const [users, setUsers] = useState([])
  const [total, setTotal] = useState(0)
  const [search, setSearch] = useState('')
  const [role, setRole] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const [currentUserId, setCurrentUserId] = useState(null)

  // Permanently remove a user
  const [removeTarget, setRemoveTarget] = useState(null)
  const [confirmText, setConfirmText] = useState('')
  const [removing, setRemoving] = useState(false)
  const [removeError, setRemoveError] = useState('')

  useEffect(() => {
    api.get('/users/me').then((r) => setCurrentUserId(r.data?.id)).catch(() => {})
  }, [])

  const openRemove = (user) => {
    setRemoveTarget(user)
    setConfirmText('')
    setRemoveError('')
    setSuccess('')
  }

  const closeRemove = () => {
    if (removing) return
    setRemoveTarget(null)
  }

  const confirmRemove = async () => {
    if (!removeTarget) return
    setRemoving(true)
    setRemoveError('')
    try {
      const { data } = await api.delete(`/users/admin/${removeTarget.id}`)
      const d = data.deleted || {}
      setUsers((previous) => previous.filter((u) => u.id !== removeTarget.id))
      setTotal((t) => Math.max(t - 1, 0))
      setSuccess(
        `${removeTarget.display_name} (${removeTarget.email}) was permanently removed, ` +
          `with ${d.conversations || 0} chat(s), ${d.matters || 0} matter(s) and ${d.drafts || 0} draft(s).`
      )
      setRemoveTarget(null)
    } catch (err) {
      setRemoveError(err.response?.data?.detail || 'Could not remove this user. Please try again.')
    } finally {
      setRemoving(false)
    }
  }

  const emailMatches =
    removeTarget && confirmText.trim().toLowerCase() === (removeTarget.email || '').toLowerCase()

  const fetchUsers = async () => {
    setLoading(true)
    setError('')
    try {
      const data = await requestUsers(search, role)
      setUsers(data.users)
      setTotal(data.total)
    } catch (err) {
      setError(usersError(err))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    let active = true
    requestUsers(search, role)
      .then((data) => {
        if (!active) return
        setUsers(data.users)
        setTotal(data.total)
        setError('')
      })
      .catch((err) => active && setError(usersError(err)))
      .finally(() => active && setLoading(false))
    return () => {
      active = false
    }
  }, [search, role])

  return (
    <div className="admin-users-page">
      <div className="admin-users-heading">
        <div>
          <h1>User Management</h1>
          <p>View and manage registered LawPilot AI users.</p>
        </div>

        <button
          className="users-refresh-button"
          onClick={fetchUsers}
          disabled={loading}
        >
          <RefreshCw size={16} />
          {loading ? 'Loading...' : 'Refresh'}
        </button>
      </div>

      <div className="users-summary-card">
        <div className="users-summary-icon">
          <Users size={22} />
        </div>

        <div>
          <span className="users-summary-label">Total Users</span>
          <h2>{loading ? '...' : total}</h2>
        </div>
      </div>

      <div className="users-toolbar">
        <div className="users-search">
          <Search size={18} />

          <input
            type="text"
            placeholder="Search by name or email..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>

        <select
          value={role}
          onChange={(e) => setRole(e.target.value)}
        >
          <option value="">All Roles</option>
          <option value="CLIENT">Client</option>
          <option value="LAWYER">Lawyer</option>
          <option value="JUDGE">Judge</option>
          <option value="ADMIN">Admin</option>
        </select>
      </div>

      {error && (
        <div className="users-error">
          {error}
        </div>
      )}

      {success && <div className="users-success">{success}</div>}

      <div className="users-table-container">
        <table className="users-table">
          <thead>
            <tr>
              <th>User</th>
              <th>Role</th>
              <th>Professional ID</th>
              <th>Email Verification</th>
              <th>Account Status</th>
              <th>Registered</th>
              <th aria-label="Actions"></th>
            </tr>
          </thead>

          <tbody>
            {loading ? (
              <tr>
                <td colSpan="7" className="users-message">
                  Loading users...
                </td>
              </tr>
            ) : users.length === 0 ? (
              <tr>
                <td colSpan="7" className="users-message">
                  No users found.
                </td>
              </tr>
            ) : (
              users.map((user) => (
                <tr key={user.id}>
                  <td>
                    <div className="user-info">
                      <div className="user-avatar">
                        {user.display_name?.charAt(0).toUpperCase() || 'U'}
                      </div>

                      <div className="user-details">
                        <span className="user-name">
                          {user.display_name}
                        </span>

                        <span className="user-email">
                          {user.email}
                        </span>
                      </div>
                    </div>
                  </td>

                  <td>
                    <span className={`role-badge role-${user.role?.toLowerCase()}`}>
                      {user.role}
                    </span>

                    {user.roles?.length > 1 && (
                      <div className="additional-roles">
                        {user.roles
                          .filter((r) => r !== user.role)
                          .join(', ')}
                      </div>
                    )}
                  </td>

                  <td>
                    {user.professional_id || '—'}
                  </td>

                  <td>
                    <span
                      className={`verification-badge ${
                        user.email_verified ? 'verified' : 'unverified'
                      }`}
                    >
                      {user.email_verified ? 'Verified' : 'Not verified'}
                    </span>
                  </td>

                  <td>
                    <span
                      className={`account-status ${
                        user.is_active ? 'active' : 'inactive'
                      }`}
                    >
                      {user.is_active ? 'Active' : 'Inactive'}
                    </span>
                  </td>

                  <td>
                    {user.created_at
                      ? new Date(user.created_at).toLocaleDateString()
                      : '—'}
                  </td>

                  <td>
                    {user.id !== currentUserId && (
                      <button
                        type="button"
                        className="user-remove-button"
                        onClick={() => openRemove(user)}
                        title="Permanently remove this user"
                      >
                        <Trash2 size={15} />
                        Remove
                      </button>
                    )}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {removeTarget && (
        <div className="user-remove-backdrop" role="presentation" onClick={closeRemove}>
          <div
            className="user-remove-dialog"
            role="dialog"
            aria-modal="true"
            aria-labelledby="user-remove-title"
            onClick={(event) => event.stopPropagation()}
          >
            <div className="user-remove-icon">
              <AlertTriangle size={22} />
            </div>
            <h2 id="user-remove-title">Permanently remove {removeTarget.display_name}?</h2>
            <p>This deletes, and cannot be undone:</p>
            <ul>
              <li>the account ({removeTarget.email}) and its role</li>
              <li>all of their chats and feedback</li>
              <li>matters they own, with every draft in them (also for colleagues on those matters)</li>
              <li>their access to other people's matters</li>
            </ul>
            <p className="user-remove-note">
              Records others rely on are kept: drafts in other people's matters stay, and the
              audit log keeps the actions without their name. The removal is recorded in the audit log.
            </p>

            <label className="user-remove-label" htmlFor="user-remove-confirm">
              Type <strong>{removeTarget.email}</strong> to confirm
            </label>
            <input
              id="user-remove-confirm"
              className="user-remove-input"
              type="text"
              autoComplete="off"
              value={confirmText}
              onChange={(e) => setConfirmText(e.target.value)}
              disabled={removing}
            />

            {removeError && <div className="users-error">{removeError}</div>}

            <div className="user-remove-actions">
              <button type="button" className="user-remove-cancel" onClick={closeRemove} disabled={removing}>
                Cancel
              </button>
              <button
                type="button"
                className="user-remove-confirm"
                onClick={confirmRemove}
                disabled={!emailMatches || removing}
              >
                {removing ? <LoaderCircle size={16} className="assistant-spinner" /> : <Trash2 size={16} />}
                {removing ? 'Removing...' : 'Remove permanently'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

export default AdminUsers