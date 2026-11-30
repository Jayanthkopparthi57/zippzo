import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Save, Search, ShieldCheck } from 'lucide-react';
import { fetchApi, patchApi, describeError } from '../../api/client';
import { useAuth } from '../../context/AuthContext';
import '../../styles/vendors.css';

/** Manager-controlled after-sale eligibility, per product. */
export default function ProductPolicies() {
  const { user } = useAuth();
  const canEdit = Boolean(user?.is_admin || ['SUPER_ADMIN', 'OPS_MANAGER'].includes(user?.role));
  const [rows, setRows] = useState([]);
  const [edits, setEdits] = useState({});
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busyId, setBusyId] = useState('');

  const reload = useCallback(async () => {
    setLoading(true); setError('');
    try {
      const data = await fetchApi('/catalog/skus/?page_size=500');
      const list = Array.isArray(data) ? data : (data?.results || []);
      setRows(list);
      setEdits(Object.fromEntries(list.map((s) => [s.sku_id, {
        can_cancel: !!s.can_cancel, can_return: !!s.can_return,
        can_replace: !!s.can_replace, policy_notes: s.policy_notes || '',
      }])));
    } catch (err) { setError(describeError(err) || 'Could not load products.'); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { reload(); }, [reload]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return rows;
    return rows.filter((s) => [s.name, s.sku_code, s.brand].some((v) => String(v || '').toLowerCase().includes(q)));
  }, [rows, search]);

  const change = (id, key, value) => setEdits((prev) => ({ ...prev, [id]: { ...prev[id], [key]: value } }));
  const save = async (sku) => {
    setBusyId(sku.sku_id); setError('');
    try {
      await patchApi(`/catalog/skus/${sku.sku_id}/`, edits[sku.sku_id]);
      setNotice(`${sku.name} policy saved.`);
      window.setTimeout(() => setNotice(''), 3500);
      await reload();
    } catch (err) { setError(describeError(err) || 'Could not save policy.'); }
    finally { setBusyId(''); }
  };

  return (
    <div className="vend-page">
      {error && <div className="vend-feedback vend-feedback--error">{error}</div>}
      {notice && <div className="vend-feedback vend-feedback--ok">{notice}</div>}
      {loading && <div className="vend-feedback">Loading product policies…</div>}
      {!canEdit && <div className="vend-feedback">Your account can view policies but only an OPS_MANAGER or SUPER_ADMIN can edit them.</div>}
      <section className="vend-card">
        <div className="vend-card__head vend-card__head--blue">
          <ShieldCheck size={18} />
          <div><h2>Product policies</h2><p>Only products enabled here offer cancel, return or replacement.</p></div>
          <div className="vend-card__tools">
            <div className="vend-search"><Search size={14} /><input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search products…" /></div>
          </div>
        </div>
        <div className="vend-table-wrap">
          <table className="vend-table">
            <thead><tr><th>#</th><th>Product</th><th>Cancel</th><th>Return</th><th>Replacement</th><th>Notes</th><th>Action</th></tr></thead>
            <tbody>
              {filtered.map((sku, index) => (
                <tr key={sku.sku_id}>
                  <td>{index + 1}</td>
                  <td><b>{sku.name}</b><div className="vend-mono" style={{ fontSize: 10 }}>{sku.sku_code}</div></td>
                  <td><input type="checkbox" disabled={!canEdit} checked={!!edits[sku.sku_id]?.can_cancel} onChange={(e) => change(sku.sku_id, 'can_cancel', e.target.checked)} /></td>
                  <td><input type="checkbox" disabled={!canEdit} checked={!!edits[sku.sku_id]?.can_return} onChange={(e) => change(sku.sku_id, 'can_return', e.target.checked)} /></td>
                  <td><input type="checkbox" disabled={!canEdit} checked={!!edits[sku.sku_id]?.can_replace} onChange={(e) => change(sku.sku_id, 'can_replace', e.target.checked)} /></td>
                  <td><input value={edits[sku.sku_id]?.policy_notes || ''} disabled={!canEdit} onChange={(e) => change(sku.sku_id, 'policy_notes', e.target.value)} style={{ fontSize: 11, width: 200 }} /></td>
                  <td className="vend-actions">
                    {canEdit && (
                      <button type="button" title="Save policy" disabled={Boolean(busyId)} onClick={() => save(sku)}><Save size={13} /></button>
                    )}
                  </td>
                </tr>
              ))}
              {!filtered.length && <tr><td colSpan={7} className="vend-empty">No products found.</td></tr>}
            </tbody>
          </table>
        </div>
        <div className="vend-card__foot">Showing {filtered.length} of {rows.length} products</div>
      </section>
    </div>
  );
}
