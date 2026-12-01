import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { CheckCircle2, RefreshCw, Search, Truck, XCircle } from 'lucide-react';
import { fetchApi, postApi, describeError } from '../../api/client';
import { useAuth } from '../../context/AuthContext';
import '../../styles/vendors.css';

/** DS approval queue. Replacements are raised by shoppers, not by the store. */
export default function ReplacementOrders() {
  const { user } = useAuth();
  const canEdit = Boolean(user?.is_admin || ['SUPER_ADMIN', 'OPS_MANAGER'].includes(user?.role));
  const [rows, setRows] = useState([]);
  const [search, setSearch] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);

  const reload = useCallback(async () => {
    setError('');
    try {
      const data = await fetchApi('/reverse/replacements/?page_size=500');
      setRows(Array.isArray(data) ? data : (data?.results || []));
    } catch (err) { setError(describeError(err) || 'Could not load replacements.'); }
  }, []);
  useEffect(() => { reload(); }, [reload]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return rows;
    return rows.filter((r) => [r.order_no, r.original_sku_name, r.sku_name, r.status]
      .some((v) => String(v || '').toLowerCase().includes(q)));
  }, [rows, search]);

  const act = async (row, action) => {
    setBusy(true); setError('');
    try {
      await postApi(`/reverse/replacements/${row.replacement_id}/${action}/`, {});
      await reload();
      setNotice(`Replacement ${action === 'issue' ? 'issued' : action === 'approve' ? 'approved' : 'cancelled'}.`);
      window.setTimeout(() => setNotice(''), 3500);
    } catch (err) { setError(describeError(err) || `Could not ${action} replacement.`); }
    finally { setBusy(false); }
  };

  return (
    <div className="vend-page">
      {error && <div className="vend-feedback vend-feedback--error">{error}</div>}
      {notice && <div className="vend-feedback vend-feedback--ok">{notice}</div>}
      {!canEdit && <div className="vend-feedback">Only an OPS_MANAGER or SUPER_ADMIN can decide replacements.</div>}
      <section className="vend-card">
        <div className="vend-card__head">
          <Truck size={18} />
          <div><h2>Replacement requests</h2><p>Shoppers raise these from My Orders; DS reviews and issues them.</p></div>
          <div className="vend-card__tools">
            <div className="vend-search"><Search size={14} /><input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search replacements…" /></div>
            <button type="button" className="vend-btn" onClick={() => reload()}><RefreshCw size={14} /> Sync</button>
          </div>
        </div>
        <div className="vend-table-wrap">
          <table className="vend-table">
            <thead><tr><th>#</th><th>Order</th><th>Original</th><th>Replacement</th><th>Qty</th><th>Reason</th><th>Status</th><th>Fulfilment</th><th>Action</th></tr></thead>
            <tbody>
              {filtered.map((row, index) => (
                <tr key={row.replacement_id}>
                  <td>{index + 1}</td>
                  <td>{row.order_no || '—'}</td>
                  <td>{row.original_sku_name || '—'}</td>
                  <td><b>{row.sku_name || '—'}</b><div className="vend-mono" style={{ fontSize: 10 }}>{row.sku_code}</div></td>
                  <td>{row.qty}</td>
                  <td>{row.reason || '—'}</td>
                  <td>{row.status}</td>
                  <td>{row.fulfilment_order ? (
                    <>
                      <b className="vend-mono">{row.fulfilment_order_no || 'Replacement order'}</b>
                      <div style={{ fontSize: 10, color: '#94a3b8' }}>Rider job #{row.delivery_task}</div>
                    </>
                  ) : '—'}</td>
                  <td className="vend-actions">
                    {canEdit && row.status === 'PENDING' && <button type="button" title="Approve" disabled={busy} onClick={() => act(row, 'approve')}><CheckCircle2 size={13} /></button>}
                    {canEdit && row.status === 'APPROVED' && <button type="button" title="Issue" disabled={busy} onClick={() => act(row, 'issue')}><Truck size={13} /></button>}
                    {canEdit && !['ISSUED', 'CANCELLED'].includes(row.status) && <button type="button" title="Cancel" disabled={busy} onClick={() => act(row, 'cancel')}><XCircle size={13} /></button>}
                  </td>
                </tr>
              ))}
              {!filtered.length && <tr><td colSpan={8} className="vend-empty">No replacement requests yet.</td></tr>}
            </tbody>
          </table>
        </div>
        <div className="vend-card__foot">Showing {filtered.length} of {rows.length} requests</div>
      </section>
    </div>
  );
}
