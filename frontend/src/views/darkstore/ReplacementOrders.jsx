import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { CheckCircle2, RefreshCw, Search, Truck, XCircle } from 'lucide-react';
import { fetchApi, postApi, describeError } from '../../api/client';
import { useAuth } from '../../context/AuthContext';
import '../../styles/vendors.css';

const emptyForm = () => ({ order: '', original_sku: '', sku: '', qty: 1, reason: '' });

/** Manager queue for product replacements, gated by per-product eligibility. */
export default function ReplacementOrders({ siteId }) {
  const { user } = useAuth();
  const canEdit = Boolean(user?.is_admin || ['SUPER_ADMIN', 'OPS_MANAGER'].includes(user?.role));
  const [rows, setRows] = useState([]);
  const [orders, setOrders] = useState([]);
  const [skus, setSkus] = useState([]);
  const [form, setForm] = useState(emptyForm());
  const [search, setSearch] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const [options, setOptions] = useState([]);

  useEffect(() => {
    if (!form.original_sku) { setOptions([]); return; }
    fetchApi(`/catalog/replacement-options/?source_sku=${encodeURIComponent(form.original_sku)}&page_size=500`)
      .then((data) => setOptions(Array.isArray(data) ? data : (data?.results || [])))
      .catch(() => setOptions([]));
  }, [form.original_sku]);

  const reload = useCallback(async () => {
    setError('');
    try {
      const [list, orderRows, skuRows] = await Promise.all([
        fetchApi('/reverse/replacements/?page_size=500'),
        siteId ? fetchApi(`/orders/orders/?site=${encodeURIComponent(siteId)}&page_size=200`) : Promise.resolve([]),
        fetchApi('/catalog/skus/?page_size=500'),
      ]);
      setRows(Array.isArray(list) ? list : (list?.results || []));
      setOrders(Array.isArray(orderRows) ? orderRows : (orderRows?.results || []));
      setSkus(Array.isArray(skuRows) ? skuRows : (skuRows?.results || []));
    } catch (err) { setError(describeError(err) || 'Could not load replacements.'); }
  }, [siteId]);
  useEffect(() => { reload(); }, [reload]);

  const originalSkus = skus.filter((s) => s.can_replace);
  const optionIds = options.map((o) => String(o.replacement_sku));
  const eligibleSkus = skus.filter((s) => optionIds.includes(String(s.sku_id)));
  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return rows;
    return rows.filter((r) => [r.order_no, r.sku_name, r.status].some((v) => String(v || '').toLowerCase().includes(q)));
  }, [rows, search]);

  const create = async (event) => {
    event.preventDefault();
    if (!form.order || !form.sku) { setError('Pick an order and a replacement product.'); return; }
    setBusy(true); setError('');
    try {
      await postApi('/reverse/replacements/', { ...form, qty: Number(form.qty) || 1 });
      setForm(emptyForm()); await reload();
      setNotice('Replacement raised.');
      window.setTimeout(() => setNotice(''), 3500);
    } catch (err) { setError(describeError(err) || 'Could not raise replacement.'); }
    finally { setBusy(false); }
  };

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
      {!canEdit && <div className="vend-feedback">Only an OPS_MANAGER or SUPER_ADMIN can manage replacements.</div>}
      <section className="vend-card">
        <div className="vend-card__head vend-card__head--blue">
          <Truck size={18} />
          <div><h2>Raise a replacement</h2><p>Only products enabled in Product policies can be selected.</p></div>
        </div>
        {canEdit && (
          <form className="vend-form" onSubmit={create}>
            <fieldset disabled={busy}>
              <div className="vend-grid vend-grid--two">
                <label>Customer order *
                  <select value={form.order} onChange={(e) => setForm({ ...form, order: e.target.value })}>
                    <option value="">Select order</option>
                    {orders.map((o) => <option key={o.order_id} value={o.order_id}>{o.order_no} · {o.customer_name || ''}</option>)}
                  </select>
                </label>
                <label>Original product *
                  <select value={form.original_sku} onChange={(e) => setForm({ ...form, original_sku: e.target.value, sku: '' })}>
                    <option value="">Select product</option>
                    {originalSkus.map((s) => <option key={s.sku_id} value={s.sku_id}>{s.name} · {s.sku_code}</option>)}
                  </select>
                </label>
                <label>Replacement product *
                  <select value={form.sku} onChange={(e) => setForm({ ...form, sku: e.target.value })}>
                    <option value="">{form.original_sku ? 'Select product' : 'Choose original product first'}</option>
                    {eligibleSkus.map((s) => <option key={s.sku_id} value={s.sku_id}>{s.name} · {s.sku_code}</option>)}
                  </select>
                </label>
                <label>Quantity<input type="number" min="1" value={form.qty} onChange={(e) => setForm({ ...form, qty: e.target.value })} /></label>
                <label>Reason<input value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} /></label>
              </div>
              <div className="vend-form__actions"><button type="submit" className="vend-btn vend-btn--primary">Raise replacement</button></div>
            </fieldset>
          </form>
        )}
      </section>
      <section className="vend-card">
        <div className="vend-card__head">
          <Truck size={18} />
          <div><h2>Replacements</h2><p>{rows.length} record(s)</p></div>
          <div className="vend-card__tools">
            <div className="vend-search"><Search size={14} /><input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search replacements…" /></div>
            <button type="button" className="vend-btn" onClick={() => reload()}><RefreshCw size={14} /> Sync</button>
          </div>
        </div>
        <div className="vend-table-wrap">
          <table className="vend-table">
            <thead><tr><th>#</th><th>Order</th><th>Original</th><th>Replacement</th><th>Qty</th><th>Reason</th><th>Status</th><th>Action</th></tr></thead>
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
                  <td className="vend-actions">
                    {canEdit && row.status === 'PENDING' && <button type="button" title="Approve" onClick={() => act(row, 'approve')}><CheckCircle2 size={13} /></button>}
                    {canEdit && row.status === 'APPROVED' && <button type="button" title="Issue" onClick={() => act(row, 'issue')}><Truck size={13} /></button>}
                    {canEdit && !['ISSUED', 'CANCELLED'].includes(row.status) && <button type="button" title="Cancel" onClick={() => act(row, 'cancel')}><XCircle size={13} /></button>}
                  </td>
                </tr>
              ))}
              {!filtered.length && <tr><td colSpan={8} className="vend-empty">No replacements yet.</td></tr>}
            </tbody>
          </table>
        </div>
        <div className="vend-card__foot">Showing {filtered.length} of {rows.length} replacements</div>
      </section>
    </div>
  );
}
