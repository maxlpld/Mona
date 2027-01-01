"""Routes of Settings › Privacy & offline AI (0.33): what leaves this computer, a test of the filter, and the local
model (hardware, recommendation, install, measurements). Mixed into ``engine.api.Api``; documented in docs/API.md."""
from __future__ import annotations

import threading

from .. import localai, privacy


class PrivacyRoutes:
    _local_job: dict = {}

    def privacy_routes(self, r):
        r('GET', '/api/v1/privacy', self.privacy_status)
        r('POST', '/api/v1/privacy/preview', self.privacy_preview)
        r('DELETE', '/api/v1/privacy/log', lambda q: (privacy.clear_log(), {'ok': True})[1])
        r('GET', '/api/v1/local', self.local_status)
        r('PUT', '/api/v1/local', self.local_set)
        r('POST', '/api/v1/local/install', self.local_install)
        r('POST', '/api/v1/local/benchmark', self.local_benchmark)
        r('POST', '/api/v1/local/stop', lambda q: (localai.SERVER.stop(), {'ok': True})[1])
        r('GET', '/api/v1/grammar/local', self.grammar_status)                       # 0.33.1
        r('POST', '/api/v1/grammar/local/install', self.grammar_install)

    # ---- privacy
    def privacy_status(self, q):
        conf = dict(self.engine.conf)
        return {'services': privacy.services(conf), 'local': privacy.LOCAL, 'log': privacy.recent(int(q.q('limit') or 150)),
                'settings': {k: privacy.setting(conf, k) for k in privacy.DEFAULTS}}

    def privacy_preview(self, q):
        """Shows exactly what a cloud model would receive for a text (nothing is sent anywhere)."""
        text = str(q.get('text') or '')[:20000]
        pseudo = privacy.for_conf(self.engine.conf)
        found = {}
        if privacy.setting(self.engine.conf, 'privacy_local_filter'):
            from .backends import _local_filter_backend
            local = _local_filter_backend()
            if local:
                found = privacy.find_terms(text, local)
                privacy.apply_found(pseudo, found)
        scrubbed = pseudo.scrub(text)
        return {'sent': scrubbed, 'replaced': pseudo.summary(), 'labels': privacy.LABELS,
                'local_filter': bool(found), 'search_words': privacy.search_words(text, self.engine.conf)[0]}

    # ---- 0.33.1: spelling and grammar on this computer
    def grammar_status(self, q):
        from ..documents import grammar_local
        out = grammar_local.status()
        out['job'] = dict(self._local_job) if self._local_job.get('kind') == 'grammar' else {}
        return out

    def grammar_install(self, q):
        from ..documents import grammar_local
        return self._job('grammar', lambda log, progress: grammar_local.install(log=log, progress=progress))

    # ---- the local model
    def local_status(self, q):
        out = localai.status()
        out['job'] = dict(self._local_job)
        return out

    def local_set(self, q):
        state = localai.load_state()
        if q.get('idle_minutes') is not None:
            state['idle_minutes'] = max(0, min(600, int(q.get('idle_minutes') or 0)))
        localai.save_state(state)
        return self.local_status(q)

    def _job(self, kind: str, fn):
        if self._local_job.get('running'):
            raise RuntimeError('wait until the current download or measurement has finished')
        job = PrivacyRoutes._local_job
        job.clear()
        job.update(kind=kind, running=True, lines=[], percent=0, error='', result=None)

        def log(line):
            job['lines'] = (job['lines'] + [str(line)])[-40:]
            self.engine.events.publish('local.job', job=dict(job))

        def progress(done, total):
            pct = int(100 * done / max(1, total))
            if pct != job['percent']:
                job['percent'] = pct
                self.engine.events.publish('local.job', job=dict(job))

        def work():
            try:
                job['result'] = fn(log, progress)
            except Exception as exc:
                job['error'] = str(exc)[:400]
            finally:
                job['running'] = False
                if kind == 'install':
                    try:
                        self.engine.call(self.engine.refresh_backends, timeout=60)
                    except Exception:
                        pass
                self.engine.events.publish('local.job', job=dict(job))
        threading.Thread(target=work, daemon=True, name='mona-local-' + kind).start()
        return {'job': dict(job)}

    def local_install(self, q):
        model = str(q.get('model') or '')
        if model and not localai.model(model):
            raise ValueError('unknown model')
        return self._job('install', lambda log, progress: localai.install(model, log=log, progress=progress))

    def local_benchmark(self, q):
        def run(log, progress):
            result = localai.benchmark(log=log)
            return result
        return self._job('benchmark', run)
