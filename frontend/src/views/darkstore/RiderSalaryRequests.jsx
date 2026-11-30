import React, { useCallback, useEffect, useState } from 'react';
import {
  BadgeIndianRupee, CheckCircle2, Clock3, RefreshCw, Search, XCircle,
} from 'lucide-react';
import { fetchApi, postApi, describeError } from '../../api/client';
import '../../styles/vendors.css';

const money = (value) => `₹${Number(value || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

function Pill({ children, tone }) {
  return <span className={`vend-pill vend-pill--${tone}`}>{children}</span>;
}

/** DS approval queue for salary requests raised by riders in the app. */
export default function RiderSalaryRequests({ onGoPay }) {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busyId, setBusyId] = useState('');
  const [search, setSearch] = useState('');

  const reload = useCallback(async () => {
    setLoading(true); setError('');
    try {
      const data = await fetchApi('/money/rider-salary-requests/?page_size=500');
      setRows(Array.isArray(data) ? data : (data?.results || []));
    } catch (err) {
      setError(describeError(err) || 'Could not load salary requests.');
    } finally { setLoading(false); }
  }, []);
  useEffect(() => { reload(); }, [reload]);

  const act = async (row, action, payload = {}) => {
    setBusyId(`${action}-${row.request_id}`); setError('');
    try {
      const url = action === 'pay'
        ? `/money/salary-payments/${row.salary_payment}/pay/`
        : `/money/rider-salary-requests/${row.request_id}/${action}/`;
      const result = await postApi(url, payload);
      await reload();
      setNotice(action === 'approve' ? 'Request approved — payment created in Salary & payouts.'
        : action === 'pay' ? `Payment sent · ${result?.payout_status || result?.status || 'done'}.`
          : 'Request rejected.');
      window.setTimeout(() => setNotice(''), 4000);
    } catch (err) { setError(describeError(err) || `Could not ${action} this request.`); }
    finally { setBusyId(''); }
  };

  const filtered = rows.filter((r) => {
    const q = search.trim().toLowerCase();
    return !q || [r.rider_name, r.status, r.notes].some((v) => String(v || '').toLowerCase().includes(q));
  });
  const pending = rows.filter((r) => r.status === 'PENDING');
  const approved = rows.filter((r) => r.status === 'APPROVED');
  const pendingAmount = pending.reduce((s, r) => s + Number(r.amount || 0), 0);
  const paidAmount = rows.filter((r) => r.status === 'PAID').reduce((s, r) => s + Number(r.amount || 0), 0);

  return (
    <div className="vend-page">
      {error && <div className="vend-feedback vend-feedback--error">{error}</div>}
      {notice && <div className="vend-feedback vend-feedback--ok">{notice}</div>}
      {loading && <div className="vend-feedback">Loading salary requests…</div>}
      <div className="vend-kpis">
        <div className="vend-kpi vend-kpi--amber"><Clock3 size={20} /><span>Pending requests</span><strong>{pending.length}</strong></div>
        <div className="vend-kpi"><BadgeIndianRupee size={20} /><span>Pending amount</span><strong>{money(pendingAmount)}</strong></div>
        <div className="vend-kpi vend-kpi--green"><CheckCircle2 size={20} /><span>Paid amount</span><strong>{money(paidAmount)}</strong></div>
        <div className="vend-kpi"><CheckCircle2 size={20} /><span>Approved</span><strong>{approved.length}</strong></div>
      </div>
      <section className="vend-card">
        <div className="vend-card__head">
          <BadgeIndianRupee size={18} />
          <div><h2>Salary Requests</h2><p>Riders raise these in the app. No salary is paid without a request.</p></div>
          <div className="vend-card__tools">
            <div className="vend-search"><Search size={14} /><input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search riders…" /></div>
            <button type="button" className="vend-btn" onClick={() => reload()}><RefreshCw size={14} /> Sync</button>
          </div>
        </div>
        <div className="vend-table-wrap">
          <table className="vend-table">
            <thead><tr><th>#</th><th>Rider</th><th>Amount</th><th>Period</th><th>Requested</th><th>Status</th><th>Action</th></tr></thead>
            <tbody>
              {filtered.map((row, index) => (
                <tr key={row.request_id}>
                  <td>{index + 1}</td>
                  <td><b>{row.rider_name || '—'}</b>{row.notes && <div style={{ fontSize: 10, color: '#94a3b8' }}>{row.notes}</div>}</td>
                  <td className="vend-mono">{money(row.amount)}</td>
                  <td>{row.period_start || '—'} → {row.period_end || '—'}</td>
                  <td>{row.requested_at ? new Date(row.requested_at).toLocaleString() : '—'}</td>
                  <td><Pill tone={row.status === 'PAID' ? 'success' : row.status === 'REJECTED' ? 'danger' : row.status === 'APPROVED' ? 'accent' : 'warning'}>{row.status}</Pill></td>
                  <td className="vend-actions">
                    {row.status === 'PENDING' && (
                      <>
                        <button type="button" title="Approve" disabled={Boolean(busyId)} onClick={() => act(row, 'approve')}><CheckCircle2 size={13} /></button>
                        <button type="button" title="Reject" disabled={Boolean(busyId)} onClick={() => {
                          const reason = window.prompt('Reason for rejection', '');
                          if (reason !== null) act(row, 'reject', { reason });
                        }}><XCircle size={13} /></button>
                      </>
                    )}
                    {row.status === 'APPROVED' && (
                      <>
                        <button type="button" title="Pay via Cashfree" disabled={Boolean(busyId)} onClick={() => act(row, 'pay')}><BadgeIndianRupee size={13} /></button>
                        <button type="button" title="Open in payouts" onClick={() => onGoPay?.()}><RefreshCw size={13} /></button>
                      </>
                    )}
                    {row.status === 'REJECTED' && row.rejection_reason && <span style={{ fontSize: 10, color: '#b91c1c' }}>{row.rejection_reason}</span>}
                  </td>
                </tr>
              ))}
              {!filtered.length && <tr><td colSpan={7} className="vend-empty">No salary requests yet. Riders raise them from the app.</td></tr>}
            </tbody>
          </table>
        </div>
        <div className="vend-card__foot">Showing {filtered.length} of {rows.length} requests</div>
      </section>
    </div>
  );
}
