// 0.26 (from the CAD page, 0.25): after an exact part was built on a device, its picture for the start screen and what
// Mona needs to check it: build/status.json and four views.
import { api } from '../api.js';
import { featureLabel } from './model.js';

export async function reportBuild({ project, model, mtime, result: r, viewer, still = () => true }) {
  const status = {
    built: new Date().toISOString(), model_mtime: mtime, ms: r.ms,
    features: r.features.map((f, i) => ({ id: f.id, type: (model.features[i] || {}).type, name: featureLabel(model.features[i]), ok: f.ok, ...(f.error ? { error: f.error } : {}), ...(f.warning ? { warning: f.warning } : {}), ...(f.skipped ? { skipped: f.skipped } : {}), ...(f.body ? { body: f.body } : {}) })),
    variables: r.vars, variable_errors: r.varErrors,
    parts: r.bodies.map((b) => ({ name: b.name, ...(b.error ? { error: b.error } : {}), bounds: b.bounds, size: b.bounds ? b.bounds[1].map((v, i) => +(v - b.bounds[0][i]).toFixed(3)) : null, volume_mm3: b.volume === null || b.volume === undefined ? null : +b.volume.toFixed(3) })),
    views: ['build/iso.png', 'build/front.png', 'build/top.png', 'build/right.png'],
  };
  const send = (file, body) => api.request('POST', '/api/v1/cad/file?' + new URLSearchParams({ project, file }), body).catch(() => {});
  try {
    const preview = await viewer.snapshot('iso', 480, 360);
    if (!still()) return;
    await send('preview.png', preview);
    for (const v of ['iso', 'front', 'top', 'right']) await send(`build/${v}.png`, await viewer.snapshot(v, 800, 600));
    await send('build/status.json', new Blob([JSON.stringify(status, null, 1)], { type: 'application/octet-stream' }));
  } catch {}
}
