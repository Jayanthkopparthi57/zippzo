import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  MessageSquare, RefreshCw, Search, Star, Users2, Wallet, ShoppingBag,
} from 'lucide-react';
import { fetchApi, postApi, describeError } from '../../api/client';
import { useAuth } from '../../context/AuthContext';
import '../../styles/vendors.css';

const money = (value) => `₹${Number(value || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const when = (value) => (value ? new Date(value).toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' }) : '—');

/** Customer relationship view: contacts, recent purchases and recorded feedback. */
export default function CustomerCrmView({ siteId, storeCode }) {
  const { user } = useAuth();
  const canEdit = Boolean(user?.is_admin || ['SUPER_ADMIN', 'OPS_MANAGER'].includes(user?.role));
  const [rows, setRows] = useState([]);
  const [feedback, setFeedback] = useState([]);
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const [selected, setSelected] = useState(null);
  const [detailCustomer, setDetailCustomer] = useState(null);
  const [detailOrders, setDetailOrders] = useState([]);
  const [detailLoading, setDetailLoading] = useState(false);
  const [form, setForm] = useState({ rating: 5, channel: 'CALL', notes: '' });

  const reload = useCallback(async () => {
    setLoading(true); setError('');
    try {
      const [customerData, feedbackData] = await Promise.all([
        fetchApi(`/orders/ds/crm-customers?site_code=${encodeURIComponent(storeCode || '')}`),
        fetchApi('/orders/customer-feedback/?page_size=500'),
      ]);
      setRows(Array.isArray(customerData) ? customerData : (customerData?.results || []));
      setFeedback(Array.isArray(feedbackData) ? feedbackData : (feedbackData?.results || []));
    } catch (err) { setError(describeError(err) || 'Could not load CRM records.'); }
    finally { setLoading(false); }
  }, [storeCode]);
  useEffect(() => { reload(); }, [reload]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return rows;
    return rows.filter((r) => [r.name, r.email, r.phone, r.last_order_no]
      .some((v) => String(v || '').toLowerCase().includes(q)));
  }, [rows, search]);

  const feedbackByCustomer = useMemo(() => {
    const map = new Map();
    feedback.forEach((f) => {
      const list = map.get(String(f.customer)) || [];
      list.push(f);
      map.set(String(f.customer), list);
    });
    return map;
  }, [feedback]);

  const openCustomer = async (row) => {
    setDetailCustomer(row);
    setDetailOrders([]);
    setDetailLoading(true);
    setError('');
    try {
      const data = await fetchApi(
        `/orders/ds/customer-orders?customer=${encodeURIComponent(row.customer_id)}&site_code=${encodeURIComponent(storeCode || '')}`);
      setDetailOrders(Array.isArray(data) ? data : (data?.results || []));
    } catch (err) { setError(describeError(err) || 'Could not load purchase details.'); }
    finally { setDetailLoading(false); }
  };

  const openFeedback = (row) => {
    setSelected(row);
    setForm({ rating: 5, channel: 'CALL', notes: '' });
    setError('');
  };

  const saveFeedback = async (event) => {
    event.preventDefault();
    if (!selected) return;
    setBusy(true); setError('');
    try {
      await postApi('/orders/customer-feedback/', {
        customer: selected.customer_id,
        order: null,
        site: siteId || null,
        rating: Number(form.rating),
        channel: form.channel,
        notes: form.notes.trim(),
        status: 'OPEN',
      });
      setSelected(null);
      setNotice('Feedback saved.');
      window.setTimeout(() => setNotice(''), 3500);
      await reload();
    } catch (err) { setError(describeError(err) || 'Could not save feedback.'); }
    finally { setBusy(false); }
  };

  const totalSpend = rows.reduce((sum, r) => sum + Number(r.total_spend || 0), 0);
  const totalOrders = rows.reduce((sum, r) => sum + Number(r.order_count || 0), 0);

  return (
    <div className="vend-page">
      {error && <div className="vend-feedback vend-feedback--error">{error}</div>}
      {notice && <div className="vend-feedback vend-feedback--ok">{notice}</div>}
      {loading && <div className="vend-feedback">Loading customers…</div>}
      <div className="vend-kpis">
        <div className="vend-kpi"><Users2 size={20} /><span>Customers</span><strong>{rows.length}</strong></div>
        <div className="vend-kpi vend-kpi--green"><ShoppingBag size={20} /><span>Orders</span><strong>{totalOrders}</strong></div>
        <div className="vend-kpi"><Wallet size={20} /><span>Purchase value</span><strong>{money(totalSpend)}</strong></div>
        <div className="vend-kpi vend-kpi--amber"><MessageSquare size={20} /><span>Feedback entries</span><strong>{feedback.length}</strong></div>
      </div>

      <section className="vend-card">
        <div className="vend-card__head">
          <Users2 size={18} />
          <div><h2>Customers</h2><p>Contacts and recent purchases at {storeCode}.</p></div>
          <div className="vend-card__tools">
            <div className="vend-search"><Search size={14} /><input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search name, email, phone or order…" /></div>
            <button type="button" className="vend-btn" onClick={() => reload()}><RefreshCw size={14} /> Sync</button>
          </div>
        </div>
        <div className="vend-table-wrap">
          <table className="vend-table">
            <thead><tr><th>#</th><th>Customer</th><th>Email</th><th>Phone</th><th>Recent purchase</th><th>Orders</th><th>Total spend</th><th>Feedback</th><th>Action</th></tr></thead>
            <tbody>
              {filtered.map((row, index) => {
                const notes = feedbackByCustomer.get(String(row.customer_id)) || [];
                return (
                  <tr key={row.customer_id} onClick={() => openCustomer(row)} style={{ cursor: 'pointer' }} title="Open customer purchase details">
                    <td>{index + 1}</td>
                    <td><b>{row.name}</b><div style={{ fontSize: 10, color: '#94a3b8' }}>{row.trust_tier}</div></td>
                    <td>{row.email || '—'}</td>
                    <td>{row.phone || '—'}</td>
                    <td>
                      {row.last_order_no ? (
                        <>
                          <b className="vend-mono">{row.last_order_no}</b>
                          <div style={{ fontSize: 10, color: '#94a3b8' }}>{when(row.last_order_at)} · {money(row.last_order_total)} · {row.last_order_status}</div>
                        </>
                      ) : '—'}
                    </td>
                    <td>{row.order_count}</td>
                    <td className="vend-mono">{money(row.total_spend)}</td>
                    <td>
                      {notes.length ? (
                        <span title={notes[0].notes}>{notes.length} · {'★'.repeat(Number(notes[0].rating) || 0)}</span>
                      ) : '—'}
                    </td>
                    <td className="vend-actions">
                      <button type="button" title="Record feedback" disabled={!canEdit} onClick={(e) => { e.stopPropagation(); openFeedback(row); }}><MessageSquare size={13} /></button>
                    </td>
                  </tr>
                );
              })}
              {!filtered.length && <tr><td colSpan={9} className="vend-empty">No customers with orders at this store yet.</td></tr>}
            </tbody>
          </table>
        </div>
        <div className="vend-card__foot">Showing {filtered.length} of {rows.length} customers</div>
      </section>

      {detailCustomer && (
        <div className="modal-backdrop" onClick={() => setDetailCustomer(null)}>
          <div className="modal-box" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 860 }}>
            <div className="modal-header">
              <div className="modal-title">{detailCustomer.name} · purchase details</div>
              <button type="button" className="btn-ui neutral" onClick={() => setDetailCustomer(null)}>Close</button>
            </div>
            <div style={{ padding: 16 }}>
              <div className="vend-kpis" style={{ marginBottom: 14 }}>
                <div className="vend-kpi"><Users2 size={18} /><span>Phone</span><strong style={{ fontSize: 14 }}>{detailCustomer.phone || '—'}</strong></div>
                <div className="vend-kpi"><MessageSquare size={18} /><span>Email</span><strong style={{ fontSize: 14 }}>{detailCustomer.email || '—'}</strong></div>
                <div className="vend-kpi vend-kpi--green"><ShoppingBag size={18} /><span>Orders</span><strong>{detailCustomer.order_count}</strong></div>
                <div className="vend-kpi"><Wallet size={18} /><span>Total spend</span><strong>{money(detailCustomer.total_spend)}</strong></div>
              </div>
              {detailLoading && <div className="vend-feedback">Loading orders…</div>}
              {detailOrders.map((order) => (
                <div key={order.order_id} className="vend-card" style={{ marginBottom: 12 }}>
                  <div className="vend-card__head">
                    <ShoppingBag size={16} />
                    <div>
                      <h2>{order.order_no}</h2>
                      <p>{when(order.placed_at)} · {order.status} · {order.payment_method} · {money(order.grand_total)}</p>
                    </div>
                  </div>
                  <div className="vend-table-wrap">
                    <table className="vend-table" style={{ minWidth: 520 }}>
                      <thead><tr><th>Product</th><th>SKU</th><th>Qty</th><th>Unit price</th><th>Total</th><th>Status</th></tr></thead>
                      <tbody>
                        {order.lines.map((line, i) => (
                          <tr key={i}><td>{line.name}</td><td className="vend-mono">{line.sku_code}</td><td>{line.qty}</td><td>{money(line.unit_price)}</td><td>{money(line.line_total)}</td><td>{line.status}</td></tr>
                        ))}
                        {!order.lines.length && <tr><td colSpan={6} className="vend-empty">No line items.</td></tr>}
                      </tbody>
                    </table>
                  </div>
                  {order.address && <div className="vend-card__foot">Delivered to: {order.address}</div>}
                </div>
              ))}
              {!detailLoading && !detailOrders.length && <div className="vend-feedback">No orders for this customer at this store.</div>}
            </div>
          </div>
        </div>
      )}

      {selected && (
        <div className="modal-backdrop" onClick={() => setSelected(null)}>
          <div className="modal-box" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 520 }}>
            <div className="modal-header">
              <div className="modal-title">Feedback · {selected.name}</div>
              <button type="button" className="btn-ui neutral" onClick={() => setSelected(null)}>Close</button>
            </div>
            <form className="vend-form" onSubmit={saveFeedback}>
              <fieldset disabled={busy}>
                <div className="vend-grid vend-grid--two">
                  <label>Rating
                    <select value={form.rating} onChange={(e) => setForm({ ...form, rating: e.target.value })}>
                      {[5, 4, 3, 2, 1].map((n) => <option key={n} value={n}>{n} star{n > 1 ? 's' : ''}</option>)}
                    </select>
                  </label>
                  <label>Channel
                    <select value={form.channel} onChange={(e) => setForm({ ...form, channel: e.target.value })}>
                      <option value="CALL">Call</option><option value="WHATSAPP">WhatsApp</option>
                      <option value="EMAIL">Email</option><option value="IN_PERSON">In person</option>
                      <option value="OTHER">Other</option>
                    </select>
                  </label>
                  <label className="vend-span">Notes<textarea rows={4} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} placeholder="What did the customer say?" /></label>
                </div>
                <div className="vend-form__actions">
                  <button type="submit" className="vend-btn vend-btn--primary"><Star size={14} /> Save feedback</button>
                </div>
              </fieldset>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
