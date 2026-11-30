import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ImagePlus, Pencil, Save, Search } from 'lucide-react';
import { fetchApi, postApi, patchApi, deleteApi, describeError } from '../../api/client';
import { useAuth } from '../../context/AuthContext';
import '../../styles/vendors.css';

function ProductThumbnail({ sku }) {
  const [broken, setBroken] = useState(false);
  if (!sku.image_url || broken) {
    return <span className="pricing-offers__image-placeholder"><ImagePlus size={16} /></span>;
  }
  return <img src={sku.image_url} alt="" onError={() => setBroken(true)} />;
}

/** Pricing & Offers-style table for manager-controlled after-sale options. */
export default function ProductPolicies() {
  const { user } = useAuth();
  const canEdit = Boolean(user?.is_admin || ['SUPER_ADMIN', 'OPS_MANAGER'].includes(user?.role));
  const [rows, setRows] = useState([]);
  const [options, setOptions] = useState([]);
  const [edits, setEdits] = useState({});
  const [chosen, setChosen] = useState([]);
  const [expandedId, setExpandedId] = useState('');
  const [search, setSearch] = useState('');
  const [busyId, setBusyId] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const reload = useCallback(async () => {
    setError('');
    try {
      const [skuData, optionData] = await Promise.all([
        fetchApi('/catalog/skus/?page_size=500'),
        fetchApi('/catalog/replacement-options/?page_size=500'),
      ]);
      const list = Array.isArray(skuData) ? skuData : (skuData?.results || []);
      setRows(list);
      setOptions(Array.isArray(optionData) ? optionData : (optionData?.results || []));
      setEdits(Object.fromEntries(list.map((s) => [s.sku_id, {
        can_return: !!s.can_return, can_replace: !!s.can_replace,
        policy_notes: s.policy_notes || '',
      }])));
    } catch (err) { setError(describeError(err) || 'Could not load products.'); }
  }, []);
  useEffect(() => { reload(); }, [reload]);

  const flash = (message) => {
    setNotice(message);
    window.setTimeout(() => setNotice(''), 3500);
  };
  const visible = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return rows;
    return rows.filter((s) => [s.name, s.sku_code, s.brand].some((v) => String(v || '').toLowerCase().includes(q)));
  }, [rows, search]);

  const change = (id, key, value) => setEdits((prev) => ({ ...prev, [id]: { ...prev[id], [key]: value } }));

  const saveFlags = async (sku) => {
    setBusyId(`flags-${sku.sku_id}`); setError('');
    try {
      await patchApi(`/catalog/skus/${sku.sku_id}/`, edits[sku.sku_id]);
      flash(`${sku.name} options saved.`);
      await reload();
    } catch (err) { setError(describeError(err) || 'Could not save options.'); }
    finally { setBusyId(''); }
  };

  const openOptions = (sku) => {
    setExpandedId(expandedId === sku.sku_id ? '' : sku.sku_id);
    setChosen(options.filter((o) => String(o.source_sku) === String(sku.sku_id))
      .map((o) => String(o.replacement_sku)));
  };
  const toggle = (id) => setChosen((prev) => prev.includes(String(id))
    ? prev.filter((x) => x !== String(id)) : [...prev, String(id)]);

  const saveOptions = async (sku) => {
    setBusyId(`options-${sku.sku_id}`); setError('');
    try {
      const existing = options.filter((o) => String(o.source_sku) === String(sku.sku_id));
      const oldIds = existing.map((o) => String(o.replacement_sku));
      await Promise.all([
        ...existing.filter((o) => !chosen.includes(String(o.replacement_sku)))
          .map((o) => deleteApi(`/catalog/replacement-options/${o.option_id}/`)),
        ...chosen.filter((id) => !oldIds.includes(id))
          .map((id) => postApi('/catalog/replacement-options/', {
            source_sku: sku.sku_id, replacement_sku: id,
          })),
      ]);
      flash('Replacement products saved.');
      setExpandedId('');
      await reload();
    } catch (err) { setError(describeError(err) || 'Could not save replacement products.'); }
    finally { setBusyId(''); }
  };

  return (
    <div className="vend-page">
      {error && <div className="alert alert-error" role="alert">{error}</div>}
      {notice && <div className="vend-feedback vend-feedback--ok">{notice}</div>}
      {!canEdit && <div className="vend-feedback">Only an OPS_MANAGER or SUPER_ADMIN can edit these options.</div>}
      <div className="datagrid-card">
        <div className="datagrid-toolbar">
          <strong>After-sale options by product</strong>
          <label className="pricing-offers__search">
            <Search size={14} />
            <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Find product" />
          </label>
        </div>
        <div className="datagrid-table-wrap">
          <table className="datagrid-table">
            <thead><tr><th>Product</th><th>MRP</th><th>Available for return</th><th>Available for replacement</th><th>Replacement products</th><th /></tr></thead>
            <tbody>
              {visible.map((sku) => {
                const optionCount = options.filter((o) => String(o.source_sku) === String(sku.sku_id)).length;
                const isOpen = expandedId === sku.sku_id;
                return (
                  <React.Fragment key={sku.sku_id}>
                    <tr>
                      <td>
                        <div className="pricing-offers__sku">
                          <ProductThumbnail sku={sku} />
                          <span><strong>{sku.name}</strong><small>{sku.sku_code} · {sku.pack_size || sku.brand || 'Product'}</small></span>
                        </div>
                      </td>
                      <td>₹{Number(sku.mrp || 0).toFixed(2)}</td>
                      <td>
                        <label className="pricing-offers__check">
                          <input type="checkbox" disabled={!canEdit}
                            checked={!!edits[sku.sku_id]?.can_return}
                            onChange={(e) => change(sku.sku_id, 'can_return', e.target.checked)} />
                          Return
                        </label>
                      </td>
                      <td>
                        <label className="pricing-offers__check">
                          <input type="checkbox" disabled={!canEdit}
                            checked={!!edits[sku.sku_id]?.can_replace}
                            onChange={(e) => change(sku.sku_id, 'can_replace', e.target.checked)} />
                          Replacement
                        </label>
                      </td>
                      <td>
                        <button type="button" className="btn btn-secondary" disabled={!canEdit}
                          onClick={() => openOptions(sku)}>
                          <Pencil size={13} /> {optionCount ? `${optionCount} product${optionCount > 1 ? 's' : ''}` : 'Choose products'}
                        </button>
                      </td>
                      <td>
                        <div className="pricing-offers__actions">
                          <button type="button" className="btn btn-primary" disabled={!canEdit || Boolean(busyId)}
                            onClick={() => saveFlags(sku)}>
                            <Save size={13} /> {busyId === `flags-${sku.sku_id}` ? 'Saving' : 'Save'}
                          </button>
                        </div>
                      </td>
                    </tr>
                    {isOpen && (
                      <tr>
                        <td colSpan={6}>
                          <div className="pricing-offers__panel">
                            <strong>Replacement products for {sku.name}</strong>
                            <p className="pricing-offers__hint">Shoppers can only pick from these products when requesting a replacement.</p>
                            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(190px, 1fr))', gap: 6, maxHeight: 240, overflowY: 'auto' }}>
                              {rows.filter((s) => s.sku_id !== sku.sku_id).map((s) => (
                                <label key={s.sku_id} className="pricing-offers__check">
                                  <input type="checkbox" checked={chosen.includes(String(s.sku_id))}
                                    onChange={() => toggle(s.sku_id)} />
                                  {s.name} <small>{s.sku_code}</small>
                                </label>
                              ))}
                            </div>
                            <div className="pricing-offers__actions" style={{ marginTop: 12 }}>
                              <button type="button" className="btn btn-secondary" onClick={() => setExpandedId('')}>Close</button>
                              <button type="button" className="btn btn-primary" disabled={Boolean(busyId)}
                                onClick={() => saveOptions(sku)}>
                                <Save size={13} /> Save replacement products
                              </button>
                            </div>
                          </div>
                        </td>
                      </tr>
                    )}
                  </React.Fragment>
                );
              })}
              {!visible.length && <tr><td colSpan={6}>No active products found.</td></tr>}
            </tbody>
          </table>
        </div>
        <p className="pricing-offers__hint">Cancellation is available for every order. Enable return and replacement only for products that can safely come back or be swapped.</p>
      </div>
    </div>
  );
}
