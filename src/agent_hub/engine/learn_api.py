"""Routes of Purrsuit (0.28), mixed into ``engine.api.Api``; documented in docs/API.md."""
from __future__ import annotations


class LearnRoutes:
    def learn_routes(self, r):
        L = lambda: self.engine.learn                     # noqa: E731
        r('GET', '/api/v1/learn', lambda q: self.call(L().overview))
        r('POST', '/api/v1/learn/start', lambda q: self.call(L().start, q.body or {}))
        r('GET', '/api/v1/learn/record', lambda q: L().record.graph())
        r('PATCH', '/api/v1/learn/record/{id}', lambda q: L().record.edit(q.params['id'], str(q.get('text') or '')))
        r('DELETE', '/api/v1/learn/record/{id}', self.learn_forget)
        r('POST', '/api/v1/learn/anim', self.learn_anim)
        r('GET', '/api/v1/learn/anim/{id}', lambda q: L().anim.state(q.params['id']))
        r('GET', '/api/v1/learn/anim/{id}/video', self.learn_video)
        r('GET', '/api/v1/learn/manim', lambda q: L().anim.status())
        r('POST', '/api/v1/learn/manim/install', lambda q: L().anim.install())

    def learn_forget(self, q):
        if not self.engine.learn.record.forget(q.params['id']):
            raise KeyError('no such idea')
        return {'forgotten': q.params['id']}

    def learn_anim(self, q):
        """``{code}`` → ``{id, state}``: the video of a scene, rendered now if it was not yet (shown by the page)."""
        code = str(q.get('code') or '')
        if not code.strip():
            raise ValueError('no scene')
        return self.engine.learn.anim.request(code, str(self.engine.conf.get('manim_quality') or 'medium'))

    def learn_video(self, q):
        try:
            return 200, self.engine.learn.anim.video(q.params['id']), 'video/mp4'
        except OSError as exc:
            raise KeyError('the video is not ready') from exc
