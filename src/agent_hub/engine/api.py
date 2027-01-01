"""Routes of ``/api/v1`` (documented in docs/API.md). Every route runs engine changes on the engine loop."""
from __future__ import annotations

import base64
import html
import io
import datetime as dt
import json
import re
import threading
import time
import zipfile
from pathlib import Path

from .. import __version__
from . import API_VERSION
from .server import ApiError, dumps
from .paper import NewspaperRoutes
from .code_api import CodeRoutes
from .apps_api import AppsRoutes
from .docs_api import DocsRoutes
from .agents_api import AgentsRoutes
from .pdf_api import PdfRoutes
from .cad_api import CadRoutes
from .desk_api import DeskRoutes
from .privacy_api import PrivacyRoutes
from .notes_api import NotesFileRoutes
from .learn_api import LearnRoutes
from .astro_api import AstroRoutes
from .images_api import ImagesRoutes
from .telescope_api import TelescopeRoutes


class Route:
    def __init__(self, method, pattern, fn, public=False, local=False):
        self.method = method
        self.regex = re.compile('^' + re.sub(r'\{(\w+)\}', r'(?P<\1>[^/]+)', pattern) + '$')
        self.fn = fn
        self.public = public
        self.local = local


class Api(NewspaperRoutes, CodeRoutes, NotesFileRoutes, AppsRoutes, DocsRoutes, AgentsRoutes, PdfRoutes, CadRoutes, DeskRoutes, LearnRoutes, AstroRoutes, TelescopeRoutes, ImagesRoutes, PrivacyRoutes):
    def __init__(self, server):
        self.server = server
        self.engine = server.engine
        self.routes: list[Route] = []
        r = self.add
        # ---- engine, pairing, devices
        r('GET', '/api/v1/hello', self.hello, public=True)
        r('POST', '/api/v1/pair', self.pair, public=True)
        r('GET', '/api/v1/state', self.state)
        r('GET', '/api/v1/events', self.events_since)
        r('GET', '/api/v1/me', lambda q: q.device)
        r('GET', '/api/v1/devices', lambda q: {'devices': self.server.devices.list()})
        r('POST', '/api/v1/devices/pairing', self.new_pairing)        # 0.10: from any paired device
        r('PATCH', '/api/v1/devices/{id}', self.rename_device, local=True)
        r('DELETE', '/api/v1/devices/{id}', self.revoke_device, local=True)
        # ---- projects and chats
        r('GET', '/api/v1/projects', lambda q: {'projects': self.call(self.engine.store.projects)})
        r('POST', '/api/v1/projects', self.add_project)
        r('PATCH', '/api/v1/projects/{id}', self.update_project)
        r('GET', '/api/v1/projects/{id}/links', self.project_links)               # 0.31.4
        r('POST', '/api/v1/projects/{id}/links', self.project_link_add)
        r('DELETE', '/api/v1/projects/{id}/links', self.project_link_remove)
        r('DELETE', '/api/v1/projects/{id}', self.delete_project)
        r('POST', '/api/v1/projects/import', self.import_project)
        r('GET', '/api/v1/projects/{id}/export', self.export_project)
        r('GET', '/api/v1/projects/{id}/library', self.library_state)
        r('GET', '/api/v1/projects/{id}/library/file', self.library_download)
        r('PUT', '/api/v1/projects/{id}/library/file', self.library_write)
        r('DELETE', '/api/v1/projects/{id}/library/file', self.library_remove)
        r('POST', '/api/v1/projects/{id}/library/upload', self.library_upload)
        r('POST', '/api/v1/projects/{id}/library/keep', self.library_keep)
        r('PUT', '/api/v1/projects/{id}/library/values', self.library_values)
        # ---- files given to the assistant
        r('POST', '/api/v1/files', self.file_upload)
        r('POST', '/api/v1/files/from-path', self.file_from_path)
        r('GET', '/api/v1/files/search', self.file_search)
        r('GET', '/api/v1/files/{id}', self.file_meta)
        r('GET', '/api/v1/files/{id}/content', self.file_content)
        r('GET', '/api/v1/watches', self.watches)
        r('DELETE', '/api/v1/watches/{id}', self.watch_remove)
        r('GET', '/api/v1/chats', self.list_chats)
        r('POST', '/api/v1/chats', self.new_chat)
        r('GET', '/api/v1/chats/{id}', self.get_chat)
        r('PATCH', '/api/v1/chats/{id}', self.update_chat)
        r('DELETE', '/api/v1/chats/{id}', self.delete_chat)
        r('POST', '/api/v1/chats/{id}/send', self.send)
        r('POST', '/api/v1/chats/{id}/added', self.added)
        r('POST', '/api/v1/chats/{id}/stop', lambda q: self.run_action(q, 'stop'))
        r('POST', '/api/v1/chats/{id}/regenerate', lambda q: self.run_action(q, 'regenerate'))
        r('POST', '/api/v1/chats/{id}/resume', lambda q: self.run_action(q, 'resume'))
        r('POST', '/api/v1/chats/{id}/edit-last', self.edit_last)
        r('POST', '/api/v1/chats/{id}/final-prompt', self.final_prompt)
        r('POST', '/api/v1/chats/{id}/compact', self.compact)                 # 0.27
        r('GET', '/api/v1/github', self.github_state)                          # 0.27: Settings › GitHub
        r('POST', '/api/v1/github/install', self.github_install)
        r('POST', '/api/v1/github/login', self.github_login)
        r('POST', '/api/v1/github/login/cancel', self.github_login_cancel)
        r('POST', '/api/v1/github/logout', self.github_logout)
        r('POST', '/api/v1/github/setup-git', self.github_setup_git)
        r('PUT', '/api/v1/github/identity', self.github_identity)
        r('POST', '/api/v1/chats/{id}/execute', self.execute)
        r('POST', '/api/v1/chats/{id}/approval', self.approval)
        r('POST', '/api/v1/chats/{id}/route', self.route_answer)
        r('POST', '/api/v1/chats/{id}/budget', self.budget_answer)
        r('POST', '/api/v1/chats/{id}/tool', self.tool_answer)
        r('POST', '/api/v1/chats/{id}/move', self.move_chat)
        r('GET', '/api/v1/chats/{id}/worktree', lambda q: self.call(self.engine.worktrees.info, q.params['id']))
        r('POST', '/api/v1/chats/{id}/worktree/{action}', self.worktree_action)
        r('GET', '/api/v1/worktrees', lambda q: {'worktrees': self.call(self.engine.worktrees.all)})
        # ---- models, usage, settings, providers
        r('GET', '/api/v1/backends', self.backends)
        r('POST', '/api/v1/backends/refresh', self.refresh_backends)
        r('GET', '/api/v1/usage', self.usage)
        r('GET', '/api/v1/badges', self.badges)
        r('POST', '/api/v1/usage/refresh', self.refresh_usage)
        r('GET', '/api/v1/settings', lambda q: self.call(lambda: dict(self.engine.conf)))
        r('GET', '/api/v1/settings/layout', self.settings_layout)
        r('GET', '/api/v1/accounts', self.accounts)
        r('POST', '/api/v1/accounts/refresh', self.refresh_accounts)
        r('GET', '/api/v1/updates/check', self.updates_check)
        r('POST', '/api/v1/updates/install', self.updates_install)
        r('GET', '/api/v1/updates/progress', self.updates_progress)    # 0.9.1: any paired device; runs on the engine
        r('POST', '/api/v1/engine/handoff', self.engine_handoff, local=True)
        r('PUT', '/api/v1/settings', self.put_settings)
        # 0.14: share the settings (no personal data, no secrets, no permissions)
        r('GET', '/api/v1/settings/export', self.export_settings)
        r('POST', '/api/v1/settings/import', self.import_settings)
        # ---- 0.12: research sources (Zotero, Consensus) and chat commands
        r('GET', '/api/v1/research', self.research_status)
        r('POST', '/api/v1/research/zotero/detect', self.research_zotero_detect)
        r('POST', '/api/v1/research/zotero/key', self.research_zotero_key)
        r('DELETE', '/api/v1/research/zotero/key', self.research_zotero_key_remove)
        r('POST', '/api/v1/research/zotero/test', self.research_zotero_test)
        r('POST', '/api/v1/research/consensus/signin', self.research_consensus_signin)
        r('GET', '/api/v1/research/consensus/callback', self.research_consensus_callback, public=True)
        r('POST', '/api/v1/research/consensus/finish', self.research_consensus_finish)
        r('POST', '/api/v1/research/consensus/key', self.research_consensus_key)
        r('DELETE', '/api/v1/research/consensus', self.research_consensus_signout)
        r('POST', '/api/v1/research/consensus/test', self.research_consensus_test)
        r('POST', '/api/v1/research/search', self.research_search)
        r('GET', '/api/v1/commands', self.commands_list)
        r('GET', '/api/v1/providers', self.providers)
        r('POST', '/api/v1/providers', self.add_provider)
        r('DELETE', '/api/v1/providers/{id}', self.remove_provider)
        r('PATCH', '/api/v1/providers/{id}', self.update_provider)             # 0.22
        r('POST', '/api/v1/providers/models', self.provider_models)            # 0.22
        # ---- skills and tool servers
        r('GET', '/api/v1/skills', self.skills)
        r('POST', '/api/v1/skills/prepare', self.skill_prepare)
        r('POST', '/api/v1/skills/approve', self.skill_approve)
        r('POST', '/api/v1/skills/reject', self.skill_reject)
        r('PATCH', '/api/v1/skills/{name}', self.skill_toggle)
        r('DELETE', '/api/v1/skills/{name}', self.skill_remove)
        r('POST', '/api/v1/skills/{name}/update', self.skill_update)
        # ---- calendar, to-do, e-mail
        r('GET', '/api/v1/calendar/calendars', lambda q: {'calendars': self.org_call(
            lambda o: o.calendar.calendars())})
        r('POST', '/api/v1/calendar/calendars', self.calendar_add)
        r('PATCH', '/api/v1/calendar/calendars/{id}', self.calendar_change)
        r('POST', '/api/v1/calendar/subscriptions', self.calendar_subscribe)
        r('GET', '/api/v1/calendar/events', self.calendar_events)
        r('POST', '/api/v1/calendar/events', self.calendar_create)
        r('PATCH', '/api/v1/calendar/events/{id}', self.calendar_update)
        r('DELETE', '/api/v1/calendar/events/{id}', self.calendar_delete)
        r('POST', '/api/v1/calendar/restore', self.calendar_restore)
        r('POST', '/api/v1/calendar/link', self.calendar_link)
        r('GET', '/api/v1/calendar/search', lambda q: {'events': self.org_call(
            lambda o: o.calendar.search(q.q('q')))})
        r('GET', '/api/v1/calendar/ics', self.calendar_ics)
        r('POST', '/api/v1/calendar/ics', self.calendar_import)
        r('GET', '/api/v1/todo/lists', self.todo_lists)
        r('POST', '/api/v1/todo/lists', self.todo_add_list)
        r('GET', '/api/v1/todo/tasks', self.todo_tasks)
        r('POST', '/api/v1/todo/tasks', self.todo_create)
        r('POST', '/api/v1/todo/quick', self.todo_quick)
        r('PATCH', '/api/v1/todo/tasks/{id}', self.todo_update)
        r('DELETE', '/api/v1/todo/tasks/{id}', self.todo_delete)
        # 0.11: several notes, with projects, tags and pins; 0.15: files, highlights, tools (before /notes/{id})
        self.notes_file_routes(r)
        r('GET', '/api/v1/notes', self.notes_list)
        r('POST', '/api/v1/notes', self.notes_create)
        r('GET', '/api/v1/notes/{id}', lambda q: self.org_call(lambda o: o.notes.get(q.params['id'])))
        r('PUT', '/api/v1/notes/{id}', self.notes_update)
        r('DELETE', '/api/v1/notes/{id}', self.notes_delete)
        r('GET', '/api/v1/todo/notes', self.todo_notes)                 # 0.9.2: the Notes page on every device
        r('PUT', '/api/v1/todo/notes', self.todo_set_notes)
        r('GET', '/api/v1/mail/accounts', lambda q: {'accounts': self.org_call(
            lambda o: [self._account(a) for a in o.mail.accounts()])})
        r('GET', '/api/v1/mail/messages', self.mail_messages)
        # 0.11: mail accounts from any device (the web interface is the app everywhere); passwords go to the keyring
        # or the engine's encrypted vault, never to a file in plain text, and are never sent back
        r('GET', '/api/v1/mail/presets', self.mail_presets)
        r('POST', '/api/v1/mail/accounts', self.mail_add_account)
        r('POST', '/api/v1/mail/accounts/test', self.mail_test_account)
        r('PATCH', '/api/v1/mail/accounts/{id}', self.mail_update_account)
        r('DELETE', '/api/v1/mail/accounts/{id}', self.mail_remove_account)
        r('GET', '/api/v1/outbox', lambda q: {'items': self.org_call(lambda o: o.mail.outbox.items())})
        r('POST', '/api/v1/outbox/{id}/send', self.outbox_send)
        r('PATCH', '/api/v1/outbox/{id}', self.outbox_edit)
        r('DELETE', '/api/v1/outbox/{id}', self.outbox_discard)
        r('GET', '/api/v1/reminders/summary', lambda q: getattr(getattr(self.engine, 'ticker', None), 'summary', {}))
        # ---- notifications, voice
        r('GET', '/api/v1/push/key', self.push_key)
        r('POST', '/api/v1/push/subscribe', self.push_subscribe)
        r('DELETE', '/api/v1/push/subscribe', self.push_unsubscribe)
        r('POST', '/api/v1/push/test', self.push_test)
        r('POST', '/api/v1/voice/transcribe', self.transcribe)
        r('GET', '/api/v1/voice/status', self.voice_status)
        # ---- moving a setup, profiles, diagnostics, service
        r('GET', '/api/v1/export', self.export_setup)
        r('POST', '/api/v1/import', self.import_setup, local=True)
        r('GET', '/api/v1/profile', self.export_profile)
        r('POST', '/api/v1/profile', self.import_profile)
        r('GET', '/api/v1/diagnose', self.diagnose)
        r('GET', '/api/v1/service', self.service_status)
        r('POST', '/api/v1/service', self.service_set, local=True)
        # ---- Purrview (engine.paper)
        self.newspaper_routes(r)
        self.code_routes(r)                     # 0.13: the Code page and the chat's file preview
        self.apps_routes(r)                     # 0.18: linked applications (SPM Studio)
        self.docs_routes(r)                     # 0.18: LaTeX and presentations
        self.agents_routes(r)                   # 0.24: the specialist agents
        self.pdf_routes(r)                      # 0.24: the PDF page
        self.cad_routes(r)
        from .sync_api import SyncRoutes             # 0.31.7: the desktop app's offline copy
        self.sync_routes = SyncRoutes(self)
        self.sync_routes.register(r)                      # 0.25: the CAD page
        self.desk_routes(r)                     # 0.26: the desk beside a chat, the Workshop
        self.learn_routes(r)                    # 0.28: Purrsuit
        self.telescope_routes(r)                # 0.31: Astrophoto › Telescope (before the pictures: /astro/{id})
        self.astro_routes(r)                    # 0.29: Astrophoto
        self.images_routes(r)                   # 0.32: the picture editor
        self.privacy_routes(r)                  # 0.33: Privacy & offline AI

    def add(self, method, pattern, fn, public=False, local=False):
        self.routes.append(Route(method, pattern, fn, public, local))

    def match(self, method, path):
        for route in self.routes:
            if route.method == method:
                m = route.regex.match(path)
                if m:
                    return route, m.groupdict()
        return None, {}

    def call(self, fn, *args, timeout=30.0):
        return self.engine.call(fn, *args, timeout=timeout)

    def org_call(self, fn):
        return self.call(lambda: fn(self.engine.organizer))

    def chat_or_404(self, chat_id: str) -> dict:
        chat = self.engine.store.get_chat(chat_id)
        if chat is None:
            raise KeyError('no such chat')
        return chat

    # ====================================================================== engine
    def hello(self, q):
        return {'name': 'Agent Hub', 'version': __version__, 'api': API_VERSION, 'epoch': self.engine.events.epoch,
                'contract': list(__import__('agent_hub.host', fromlist=['CONTRACT']).CONTRACT),
                'pairing_required': True, 'push': self.server.push is not None}

    def pair(self, q):
        token = self.server.devices.pair(str(q.get('code', '')), str(q.get('name', '')), q.client)
        if token is None:
            raise ApiError(403, 'wrong or expired pairing code')
        device = self.server.devices.verify(token)
        self.engine.events.publish('devices.changed')
        return {'token': token, 'device': device}

    def new_pairing(self, q):
        if (q.device or {}).get('kind') != 'local':
            self.engine.events.publish('devices.pairing', by=(q.device or {}).get('name', ''))
        code = self.server.devices.new_code(str(q.get('name', '')))
        base = str(q.get('base') or (('https://' + self.engine.conf['serve_hosts'][0]) if self.engine.conf.get(
            'serve_hosts') else self.server.url)).rstrip('/')
        link = f'{base}/#pair={code["code"]}'
        from .devices import qr_svg
        return dict(code, link=link, qr=qr_svg(link))

    def rename_device(self, q):
        if not self.server.devices.rename(q.params['id'], str(q.get('name', ''))):
            raise KeyError('no such device')
        return {'devices': self.server.devices.list()}

    def revoke_device(self, q):
        if not self.server.devices.revoke(q.params['id']):
            raise KeyError('no such device')
        if self.server.push is not None:
            self.server.push.unsubscribe(device=q.params['id'])
        self.engine.events.publish('devices.changed')
        return {'devices': self.server.devices.list()}

    def state(self, q):
        snap = self.call(self.engine.snapshot)
        snap.update(version=__version__, mode=self.engine.conf.get('mode', ''),
                    interrupted=[c for c, r in snap['runs'].items() if r['state'] == 'interrupted'])
        return snap

    def events_since(self, q):
        """Long-poll fallback of the WebSocket: events after ``since`` (waits up to 25 s)."""
        since = int(q.q('since', '0') or 0)
        if q.q('epoch') and q.q('epoch') != self.engine.events.epoch:
            return {'resync': True, 'epoch': self.engine.events.epoch, 'seq': self.engine.events.seq, 'events': []}
        events, complete = self.engine.events.since(since)
        if not events and complete:
            events = self.engine.events.wait(since, float(q.q('wait', '25') or 25))
        return {'resync': not complete, 'epoch': self.engine.events.epoch, 'seq': self.engine.events.seq,
                'events': events}

    def stream(self, ws, device, since: int, epoch: str):
        events = self.engine.events
        resync = bool(epoch and epoch != events.epoch)
        backlog, complete = ([], True) if resync else events.since(since)
        resync = resync or not complete
        seq = events.seq if resync else since
        ws.send(json.dumps({'type': 'hello', 'epoch': events.epoch, 'seq': events.seq, 'resync': resync,
                            'device': device}))
        if not resync:
            for e in backlog:
                ws.send(dumps(e).decode('utf8'))
                seq = e['seq']

        def reader():
            while not ws.closed:
                if ws.receive(timeout=None) is None:
                    break
        threading.Thread(target=reader, daemon=True).start()
        last_ping = time.time()
        while not ws.closed:
            batch = events.wait(seq, 15)
            for e in batch:
                if not ws.send(dumps(e).decode('utf8')):
                    return
                seq = e['seq']
            if time.time() - last_ping > 20:
                last_ping = time.time()
                if not ws.ping():
                    return
            if device.get('id') not in {d['id'] for d in self.server.devices.list()}:
                ws.close(4401)                     # a revoked device loses its open streams
                return

    # ====================================================================== projects / chats
    def add_project(self, q):
        name = str(q.get('name', '')).strip()
        if not name:
            raise ValueError('a project needs a name')
        p = self.call(self.engine.store.add_project, name, str(q.get('instructions', '')), str(q.get('folder', '')))
        self.engine.chats_changed()
        return p

    def update_project(self, q):
        fields = {k: v for k, v in (q.body or {}).items() if k in ('name', 'instructions', 'folder', 'color', 'icon',
                                                                   'pinned', 'archived', 'order', 'text_color')}
        for key in ('color', 'text_color'):              # 0.31.4: the colour of its icon and of its name
            if key in fields:
                value = str(fields[key] or '').strip()
                if value and not re.fullmatch(r'#[0-9a-fA-F]{6}', value):
                    raise ValueError('a colour is written #rrggbb')
                fields[key] = value.lower()
        if 'icon' in fields:                              # 0.31.4: one of Mona's icons, or a picture of the user's
            value = str(fields['icon'] or '').strip()
            if value.startswith('data:'):
                if not re.fullmatch(r'data:image/(png|jpeg|webp|gif);base64,[A-Za-z0-9+/=]+', value) or len(value) > 400_000:
                    raise ValueError('the icon must be a small PNG, JPEG, WebP or GIF picture')
            elif value and not re.fullmatch(r'[a-z0-9-]{1,40}', value):
                raise ValueError('unknown icon')
            fields['icon'] = value
        p = self.call(lambda: self.engine.store.update_project(q.params['id'], **fields))
        self.engine.chats_changed()
        return p

    # ---- 0.31.4: LaTeX, presentations, posters, CAD parts and folders linked to a project
    def project_links(self, q):
        from .. import project_links
        pid = q.params['id']
        projects = self.call(self.engine.store.projects)
        project = next((p for p in projects if p['id'] == pid), None)
        if project is None:
            raise KeyError('no such project')
        here = {link['path'] for link in project.get('links') or []}
        elsewhere = {}
        for p in projects:
            if p['id'] != pid:
                for link in p.get('links') or []:
                    elsewhere[link['path']] = p['name']
        links = [dict(link, exists=Path(link['path']).exists()) for link in project.get('links') or []]
        found, own = [], []
        for c in project_links.candidates(self.engine):
            if c['path'] in here:
                continue
            if project_links.inside(project, c['path']) and c['kind'] != 'folder':
                own.append(dict(c, exists=True, own=True))     # 0.31.4: in the project's folder: already part of it
            else:
                found.append(dict(c, linked_to=elsewhere.get(c['path'], '')))
        return {'links': own + links, 'candidates': found, 'kinds': project_links.KINDS}

    def project_link_add(self, q):
        from .. import project_links
        pid = q.params['id']
        item = project_links.clean([{'kind': q.get('kind', 'folder'), 'path': q.get('path', ''), 'name': q.get('name', '')}])
        if not item:
            raise ValueError('choose what to link (a kind and a path)')
        item = item[0]
        if not Path(item['path']).exists():
            raise FileNotFoundError(f"nothing at {item['path']}")

        def go():
            store = self.engine.store
            if store.project(pid) is None:
                raise KeyError('no such project')
            for p in store.projects():                # linked to one project at a time
                if p['id'] != pid and any(link['path'] == item['path'] for link in p.get('links') or []):
                    store.update_project(p['id'], links=[link for link in p['links'] if link['path'] != item['path']])
            project = store.project(pid)
            project = store.update_project(pid, links=project_links.clean((project.get('links') or []) + [item]))
            moved = 0                                     # its chats (LaTeX, Poster, … or Code chat) join the project
            for chat in store.chats(archived=None):
                path = project_links.chat_path(chat)
                if path and chat.get('project', '') != pid and (project_links.owner([project], path) or {}).get('id') == pid:
                    store.move_chat(chat['id'], pid)
                    moved += 1
            return project, moved
        project, moved = self.call(go)
        self.engine.chats_changed()
        return {'project': project, 'chats_moved': moved}

    def project_link_remove(self, q):
        from .. import project_links
        pid = q.params['id']
        target = project_links.clean([{'kind': 'folder', 'path': q.q('path')}])
        path = target[0]['path'] if target else ''

        def go():
            project = self.engine.store.project(pid)
            if project is None:
                raise KeyError('no such project')
            return self.engine.store.update_project(pid, links=[link for link in project.get('links') or []
                                                                if link['path'] != path and link['path'] != q.q('path')])
        project = self.call(go)
        self.engine.chats_changed()
        return {'project': project}

    def delete_project(self, q):
        n = self.call(self.engine.store.delete_project, q.params['id'], bool(q.get('delete_chats', False)))
        self.engine.chats_changed()
        return {'chats_deleted': n}

    def list_chats(self, q):
        archived = {'1': True, 'true': True, 'all': None}.get(q.q('archived'), False)
        project = q.q('project') or None
        chats = self.call(lambda: self.engine.store.chats(project=project, query=q.q('q'), archived=archived))
        runs = self.call(lambda: {c: r.state for c, r in self.engine.runs.items()})
        return {'chats': [dict(c, state=runs.get(c['id'], 'idle')) for c in chats]}

    def new_chat(self, q):
        def make():
            conf = self.engine.conf
            chat = self.engine.store.new_chat(project=str(q.get('project', '')),
                                              backend=str(q.get('backend') or conf.get('default_backend') or ''),
                                              title=str(q.get('title', '')))
            if q.get('mode') in ('brainstorm', 'learn'):                  # 0.28: learn (Purrsuit)
                self.engine.store.set_meta(chat['id'], mode=q.get('mode'))
            # 0.24: the model version, effort and agents of the message box (else the defaults of Settings)
            self.engine.store.set_meta(chat['id'], **self._choices(q.body or {}, conf))
            self.engine.chats_changed(chat['id'])
            return self.engine.store.get_chat(chat['id'])
        return self.call(make)

    def _choices(self, body: dict, defaults: dict | None) -> dict:
        """0.24: ``model`` (the agent's model, '' = its default), ``effort`` and ``agents`` (ids; [] = all, the model
        decides) from a request body; with ``defaults`` the missing ones come from Settings."""
        from .backends import clean_model
        from ..settings import EFFORTS
        out = {}
        d = defaults or {}
        if 'model' in body or defaults is not None:
            out['model'] = clean_model(body.get('model', d.get('default_model', '')))
        if 'effort' in body or defaults is not None:
            e = str(body.get('effort', d.get('default_effort', '')) or '')
            out['effort'] = e if e in EFFORTS else ''
        if 'agents' in body or defaults is not None:
            ids = body.get('agents', d.get('default_agents', []))
            out['agents'] = [str(a)[:60] for a in (ids if isinstance(ids, list) else [])][:20]
        return out

    def get_chat(self, q):
        def get():
            chat = self.chat_or_404(q.params['id'])
            run = self.engine.runs.get(chat['id'])
            return dict(chat, run=run.snapshot() if run else None)
        return self.call(get)

    def update_chat(self, q):
        cid = q.params['id']

        def update():
            self.chat_or_404(cid)
            body = q.body or {}
            if 'title' in body:
                self.engine.store.rename_chat(cid, str(body['title']))
            if 'project' in body:
                self.engine.store.move_chat(cid, str(body['project']))
            for flag in ('pinned', 'archived'):
                if flag in body:
                    self.engine.store.set_flag(cid, flag, bool(body[flag]))
            meta = {k: body[k] for k in ('backend', 'mode', 'budget') if k in body}
            meta.update(self._choices(body, None))                     # 0.24: model version, effort, agents
            if meta:
                self.engine.store.set_meta(cid, **meta)
            self.engine.chats_changed(cid)
            return self.engine.store.get_chat(cid)
        return self.call(update)

    def delete_chat(self, q):
        cid = q.params['id']

        def delete():
            run = self.engine.runs.get(cid)
            if run is not None and (run.busy or run.state == 'queued'):
                raise RuntimeError('stop the chat first')
            if run is not None:
                run.shutdown()
                self.engine.runs.pop(cid, None)
            self.engine.store.delete_chat(cid)
            self.engine.chats_changed(cid)
        self.call(delete)
        return {'deleted': cid}

    def send(self, q):
        cid = q.params['id']
        display = str(q.get('text', '')).strip()
        text, files = self._with_files(display, q.get('attachments') or [])
        if not text:
            raise ValueError('empty message')
        meta = {'display': display, 'files': files} if files else None
        learn = q.get('learn')                       # 0.28: a quiz answered in a Purrsuit session
        if isinstance(learn, dict):
            meta = dict(meta or {'display': display}, learn={'node': str(learn.get('node') or '')[:40],
                                                             'correct': learn.get('correct') if isinstance(learn.get('correct'), bool) else None,
                                                             'kind': str(learn.get('kind') or 'quiz')[:20],
                                                             **{k: int(learn[k]) for k in ('block', 'choice', 'of')
                                                                if isinstance(learn.get(k), int) and not isinstance(learn.get(k), bool)}})
        context = str(q.get('context', '') or '').strip()[:40000]
        if context:                                  # 0.13: the Code page adds the open file, selection or console
            meta = dict(meta or {'display': display}, prompt=context + '\n\n' + text)

        def go():
            chat = self.chat_or_404(cid)
            backend = str(q.get('backend') or chat.get('backend') or '')
            if q.get('backend'):
                self.engine.store.set_meta(cid, backend=backend)
            choices = self._choices(q.body or {}, None)                 # 0.24: what the message box shows now
            if choices:
                self.engine.store.set_meta(cid, **choices)
            run = self.engine.run_for(cid)
            if run.state == 'interrupted':
                run.set_state('idle')
            if run.busy or run.state == 'queued':             # 0.20: joins the running task, nothing is cancelled
                run.add(text, backend, meta)
                if q.get('now'):
                    run.deliver_now()
                return run.snapshot()
            if not run.send(text, backend, meta=meta):
                raise RuntimeError('this chat is busy: wait for the reply or stop it')
            return run.snapshot()
        return self.call(go)

    def added(self, q):
        """0.20: the messages waiting for the running task: ``{now: true}`` interrupts the step and gives them to
        the agent at once; ``{drop: id}`` (or ``{drop: '*'}``) takes one (or all) back."""
        cid = q.params['id']

        def go():
            self.chat_or_404(cid)
            run = self.engine.run_for(cid)
            if q.get('drop'):
                run.drop_added('' if q.get('drop') == '*' else str(q.get('drop')))
            if q.get('now'):
                run.deliver_now()
            return run.snapshot()
        return self.call(go)

    def _with_files(self, text: str, attachments: list) -> tuple[str, list]:
        """The prompt with every attached file read into it, and the files' metadata for the chat's cards.
        Attachments: ``{'id'}`` (uploaded), ``{'path'}`` (a file on the engine's computer) or ``{'name', 'text'}``;
        file paths written in the message are attached too (Settings › General › Files)."""
        from .. import files as filemod
        store = self.engine.files
        metas, parts, seen = [], [], set()
        for a in attachments[:20]:
            if not isinstance(a, dict):
                continue
            meta = None
            if a.get('id'):
                meta = store.get(str(a['id']))
                if meta is None:
                    raise ValueError(f"The file {a.get('name') or a['id']} is not available any more: attach it again")
            elif a.get('path'):
                meta = store.save_path(a['path'])
            elif a.get('text'):
                parts.append(f"[Attached file: {str(a.get('name', 'file'))[:120]}]\n{str(a['text'])[:200000]}")
                metas.append({'name': str(a.get('name', 'file'))[:120], 'kind': 'text', 'label': 'text',
                              'size': len(str(a['text']))})
                continue
            if meta and meta['id'] not in seen:
                seen.add(meta['id'])
                metas.append(meta)
        if self.engine.conf.get('attach_paths', True):
            named = {m.get('source') for m in metas}
            for path in filemod.paths_in(text):
                if str(path) in named:
                    continue
                try:
                    metas.append(store.save_path(path))
                except (OSError, ValueError):
                    continue
        for meta in metas:
            if meta.get('path'):
                info = filemod.extract(meta['path'])
                parts.append(filemod.prompt_block(meta, info))
        prompt = '\n\n'.join([text] + parts if text else parts) if parts else text
        return prompt, [filemod.public_meta(m) for m in metas]

    # ====================================================================== files
    def file_upload(self, q):
        from .server import body_source
        raw = body_source(q)                              # 0.31.4: a big file stays on disk (moved, not read)
        if raw is None:
            raise ValueError('send the file as the request body')
        return self.engine.files.save(q.q('name', 'file'), raw)

    def file_from_path(self, q):
        return self.engine.files.save_path(str(q.get('path', '')).strip())

    def file_search(self, q):
        from .. import files as filemod
        where = q.q('where')
        roots = [where] if where else [r for r in self.engine.conf.get('file_search_roots') or [] if r] or None
        return {'files': filemod.find(q.q('q'), roots, min(int(q.q('limit', '30') or 30), 200))}

    def file_meta(self, q):
        meta = self.engine.files.get(q.params['id'])
        if meta is None:
            raise KeyError('no such file')
        return meta

    def file_content(self, q):
        found = self.engine.files.content(q.params['id'])
        if found is None:
            raise KeyError('no such file')
        meta, data = found
        return 200, data, _ctype(meta['name'])

    # ====================================================================== project files
    def _pid(self, q) -> str:
        pid = q.params['id']
        if pid != 'general' and self.call(lambda: self.engine.store.project(pid)) is None:
            raise KeyError('no such project')
        return pid

    def library_state(self, q):
        pid = self._pid(q)
        lib = self.engine.library
        return {'folder': str(lib.folder(pid)), 'files': lib.files(pid), 'archived': lib.archived(pid),
                'me': lib.profile(pid, 'me'), 'values': lib.profile(pid, 'project'),
                'placeholders': lib.placeholders(pid), 'missing': lib.missing(pid),
                'watches': [w for w in self.engine.watches.items() if w.get('project') == pid]}

    def library_download(self, q):
        pid = self._pid(q)
        p = self.engine.library.path(pid, q.q('path'))
        if not p.is_file():
            raise KeyError('no such file')
        return 200, p.read_bytes(), _ctype(p.name)

    def library_write(self, q):
        pid = self._pid(q)
        meta = self.engine.library.write(pid, str(q.get('path', '')), str(q.get('content', '')))
        self.engine.events.publish('library.changed', project=pid)
        return meta

    def library_remove(self, q):
        pid = self._pid(q)
        self.engine.library.remove(pid, q.q('path'))
        self.engine.events.publish('library.changed', project=pid)
        return {'removed': q.q('path')}

    def library_upload(self, q):
        pid = self._pid(q)
        raw = q.body.get('_raw') if isinstance(q.body, dict) else None
        if raw is None:
            raise ValueError('send the file as the request body')
        name = q.q('name', 'file')
        if name.lower().endswith('.private.json'):           # private values: merged, kept private, never exported
            import json
            try:
                values = json.loads(raw.decode('utf8'))
            except (UnicodeDecodeError, ValueError):
                raise ValueError(f'{name} is not a JSON file of values')
            if not isinstance(values, dict):
                raise ValueError(f'{name} must hold an object: {{"name": "value", …}}')
            from ..library import flatten
            scope = 'me' if name.lower() == 'me.private.json' else 'project'
            values = {k: v for k, v in flatten(values).items() if not k.startswith('_')}
            result = self.engine.library.set_profile(pid, values, scope)
            self.engine.events.publish('library.changed', project=pid)
            return {'path': name, 'name': name, 'private': True, 'values': sorted(values), 'size': len(raw),
                    'kind': 'code', 'section': 'private', 'count': len(result)}
        section = q.q('section', '')
        if not section:
            section = '' if name.lower() in ('instructions.md',) else \
                'playbooks' if name.lower().endswith('.md') else 'templates'
        meta = self.engine.library.add(pid, name, raw, section=section, replace=q.q('replace', '1') != '0')
        self.engine.events.publish('library.changed', project=pid)
        return meta

    def library_keep(self, q):
        pid = self._pid(q)
        section = str(q.get('section') or 'templates')
        if q.get('file_id'):
            found = self.engine.files.content(str(q.get('file_id')))
            if found is None:
                raise KeyError('no such file')
            meta, data = found
            result = self.engine.library.add(pid, meta['name'], data, section=section)
        else:
            result = self.engine.library.add_path(pid, str(q.get('path', '')), section=section)
        self.engine.events.publish('library.changed', project=pid)
        return result

    def library_values(self, q):
        pid = self._pid(q)
        scope = 'me' if q.get('scope') == 'me' else 'project'
        values = q.get('values') or {}
        if not isinstance(values, dict):
            raise ValueError('values must be an object')
        result = self.engine.library.set_profile(pid, values, scope, replace=bool(q.get('replace')))
        self.engine.events.publish('library.changed', project=pid)
        return {'values': result}

    def export_project(self, q):
        from ..library import export_zip
        pid = self._pid(q)
        project = self.call(lambda: self.engine.store.project(pid)) or {'id': 'general', 'name': 'General'}
        return 200, export_zip(self.engine.library, project), 'application/zip'

    def import_project(self, q):
        from ..library import import_export, read_header
        from .server import body_source
        raw = body_source(q)                              # 0.31.4: up to 5 GB, read from disk, never in memory
        if not raw:
            raise ValueError('send the exported project (.zip)')
        header = read_header(raw)
        name = q.q('name') or str(header.get('name') or 'Imported project')[:80]

        def make():
            existing = {p['name'] for p in self.engine.store.projects()}
            final, n = name, 2
            while final in existing:
                final, n = f'{name} ({n})', n + 1
            return self.engine.store.add_project(final, str(header.get('instructions', ''))[:20000], '')
        project = self.call(make)
        try:
            count = import_export(self.engine.library, project['id'], raw)
        except Exception:
            self.call(lambda: self.engine.store.delete_project(project['id']))   # nothing half-imported is kept
            raise
        self.engine.chats_changed()
        return {'project': project, 'files': count, 'missing': self.engine.library.missing(project['id'])}

    def watches(self, q):
        return {'watches': self.engine.watches.items(chat=q.q('chat'))}

    def watch_remove(self, q):
        if not self.engine.watches.remove(q.params['id']):
            raise KeyError('no such watch')
        return {'removed': q.params['id']}

    def run_action(self, q, action):
        cid = q.params['id']

        def go():
            self.chat_or_404(cid)
            run = self.engine.run_for(cid)
            result = getattr(run, action)()
            return dict(run.snapshot(), result=result)
        return self.call(go)

    def edit_last(self, q):
        cid = q.params['id']

        def go():
            run = self.engine.run_for(cid)
            if run.busy:
                raise RuntimeError('stop the chat first')
            text = self.engine.store.edit_last_user(cid)
            self.engine.chats_changed(cid)
            return {'text': text}
        return self.call(go)

    # ---- 0.27: GitHub, set up from Settings (works on a server and in Docker: all in the user's home)
    def _gh_done(self, info=None):
        from .. import github
        try:
            self.engine.github = github.status()
        except Exception:
            pass
        self.engine.events.publish('github.changed', login=dict(info or {}))

    def github_state(self, q):
        from .. import github
        st = github.full_status()
        flow = getattr(self.engine, 'github_flow', None)
        st['login_flow'] = flow.snapshot() if flow else {'state': 'idle'}
        self.engine.github = {k: st[k] for k in ('installed', 'login', 'error')}
        return st

    def github_install(self, q):
        from .. import github
        r = github.install()
        self._gh_done()
        return r

    def github_login(self, q):
        from .. import github
        flow = getattr(self.engine, 'github_flow', None)
        if flow is None:
            flow = self.engine.github_flow = github.DeviceLogin(on_done=lambda info: self._gh_done(info))
        return flow.start()

    def github_login_cancel(self, q):
        flow = getattr(self.engine, 'github_flow', None)
        if flow:
            flow.cancel()
        return {'ok': True}

    def github_logout(self, q):
        from .. import github
        r = github.sign_out()
        self._gh_done()
        return r

    def github_setup_git(self, q):
        from .. import github
        github._run(['auth', 'setup-git', '--hostname', 'github.com'], timeout=30)
        github.default_identity()
        return github.full_status()

    def github_identity(self, q):
        from .. import github
        return github.set_identity(str(q.get('name', '')), str(q.get('email', '')))

    def compact(self, q):
        cid = q.params['id']
        return self.call(lambda: self.engine.compact_chat(cid, bool(q.get('notes', True))).snapshot())

    def final_prompt(self, q):
        cid = q.params['id']
        return self.call(lambda: self.engine.generate_final_prompt(cid).snapshot())

    def execute(self, q):
        prompt = str(q.get('prompt', '')).strip()
        if not prompt:
            raise ValueError('no prompt')
        return self.call(lambda: self.engine.start_execution(q.params['id'], prompt, str(q.get('backend', ''))))

    def approval(self, q):
        cid = q.params['id']

        def go():
            run = self.engine.runs.get(cid)
            if run is None or not run.answer_approval(str(q.get('choice', '')), str(q.get('card', '')),
                                                      (q.device or {}).get('name', '')):
                raise RuntimeError('this approval is no longer waiting (already answered on another device?)')
            return run.snapshot()
        return self.call(go)

    def route_answer(self, q):
        return self._card_answer(q, lambda run: run.resume_after_route(str(q.get('choice', '')), str(q.get('card', ''))))

    def budget_answer(self, q):
        return self._card_answer(q, lambda run: run.answer_budget(str(q.get('choice', '')), str(q.get('card', ''))))

    def tool_answer(self, q):
        return self._card_answer(q, lambda run: run.answer_tool(str(q.get('card', '')), bool(q.get('allow'))))

    def _card_answer(self, q, fn):
        cid = q.params['id']

        def go():
            run = self.engine.runs.get(cid)
            if run is None or not fn(run):
                raise RuntimeError('this card is no longer waiting')
            return run.snapshot()
        return self.call(go)

    def move_chat(self, q):
        cid, project = q.params['id'], str(q.get('project', ''))

        def go():
            self.engine.store.move_chat(cid, project)
            self.engine.chats_changed(cid)
            return self.engine.store.get_chat(cid)
        return self.call(go)

    def worktree_action(self, q):
        cid, action = q.params['id'], q.params['action']
        wt = self.engine.worktrees
        fn = {'review': wt.review, 'merge': wt.merge, 'pr': wt.open_pr, 'keep': wt.keep_working,
              'discard': wt.discard, 'venv': wt.ensure_venv}.get(action)
        if fn is None:
            raise KeyError('unknown worktree action')
        if action == 'review':                      # CI can take long: off the engine loop
            return fn(cid)
        return self.call(fn, cid, timeout=600)

    # ====================================================================== models, usage, settings
    def backends(self, q):
        return {'backends': self.call(lambda: [{k: v for k, v in b.items() if k not in ('env', 'connection')}
                                               for b in self.engine.backends])}

    def refresh_backends(self, q):
        self.call(self.engine.refresh_backends, timeout=60)
        return self.backends(q)

    def usage(self, q):
        from ..limits import human_reset
        from .. import setup_info, usage_refresh

        def get():
            rows = self.engine.ledger.summary()
            rings = usage_refresh.ring_keys(self.engine.backends, setup_info.cached())
            limits = {}
            for k in rings:
                entry = self.engine.limits.get(k)
                if entry:
                    for w in entry.get('windows', {}).values():
                        w['resets_in'] = human_reset(w.get('resets_at'))
                    entry['updated'] = usage_refresh.human_age(entry.get('observed'))
                limits[k] = entry                # None: the provider reported nothing yet
            return {'usage': rows, 'limits': limits, 'rings': rings,
                    'reasons': {k: usage_refresh.REASONS.get(k.split(':')[0], '') for k in rings},
                    'refreshable': [k for k in rings if k in ('anthropic', 'openai')]}
        return self.call(get)

    def settings_layout(self, q):
        """Pages, intros and every option's label and help (for the settings search). ``?pages=`` (JSON list of
        ``{title, icon, intro, place}``) adds the host app's own pages, named by what they contain."""
        from .. import settings_layout
        try:
            pages = json.loads(str(q.q('pages', '') or '[]'))
        except ValueError:
            pages = []
        pages = [p for p in pages if isinstance(p, dict)][:12] if isinstance(pages, list) else []
        return settings_layout.layout(host_pages=pages)

    def accounts(self, q):
        """Sign-in states (no secrets): one plain line per account family, and the states themselves."""
        from .. import setup_info
        backends = self.call(lambda: list(self.engine.backends))
        acc = setup_info.cached() or setup_info.accounts(backends, self.engine.ai_conf)
        return {'lines': setup_info.summary_lines(acc), 'accounts': {k: v for k, v in acc.items()
                                                                     if k in ('claude', 'codex')}}

    def research_status(self, q):
        """What Settings › Research sources shows (no secrets, nothing contacted)."""
        from ..research import consensus, library
        conf = self.engine.conf
        return {'zotero': {'enabled': bool(conf.get('zotero_enabled')), 'mode': conf.get('zotero_mode', 'auto'),
                           'library_type': conf.get('zotero_library_type', 'user'),
                           'library_id': conf.get('zotero_library_id', ''),
                           'data_dir': conf.get('zotero_data_dir', ''), 'has_key': bool(library.zotero_api_key())},
                'consensus': {'enabled': bool(conf.get('consensus_enabled')), 'signed_in': consensus.signed_in(),
                              'api_key': bool(consensus.api_key())},
                'research_auto': bool(conf.get('research_auto', True))}

    def research_zotero_detect(self, q):
        from ..research import library
        return library.detect_zotero(dict(self.engine.conf))

    def research_zotero_key(self, q):
        from ..research import secrets, library
        key = str(q.get('key') or '').strip()
        if not key or len(key) > 200 or not key.isalnum():
            raise ValueError('Paste the Zotero API key (letters and digits).')
        return {'stored': secrets.put(library.ZOTERO_KEY_NAME, key)}

    def research_zotero_key_remove(self, q):
        from ..research import secrets, library
        secrets.clear(library.ZOTERO_KEY_NAME)
        return {'ok': True}

    def research_zotero_test(self, q):
        from ..research import library
        return library.zotero_status(dict(self.engine.conf, zotero_enabled=True))

    def research_consensus_signin(self, q):
        """Start the browser sign-in; Consensus sends the browser back to this server's own address."""
        from ..research import consensus
        origin = str(q.get('origin') or '').rstrip('/')
        if not re.fullmatch(r'https?://[A-Za-z0-9.\-\[\]:]{1,200}', origin):
            raise ValueError('origin is missing')
        try:
            return dict(consensus.begin(origin + '/api/v1/research/consensus/callback'), paste=False)
        except consensus.ConsensusError as first:
            # Consensus may accept only a loopback address: the browser then ends on an error page whose address
            # the user pastes into Settings (it carries the answer)
            try:
                return dict(consensus.begin('http://127.0.0.1:53682/callback'), paste=True)
            except consensus.ConsensusError:
                raise ApiError(502, str(first))

    def research_consensus_callback(self, q):
        from ..research import consensus
        query = {k: v[0] for k, v in q.query.items()}
        try:
            consensus.complete(query)
            title, text = 'Signed in to Consensus', 'You can close this tab and return to Mona.'
            self.engine.loop.call_soon(lambda: self.engine.events.publish('research.changed'))
        except consensus.ConsensusError as exc:
            title, text = 'Sign-in not completed', html.escape(str(exc))
        page = consensus.CALLBACK_PAGE.format(title=title, text=text)
        return 200, page.encode('utf8'), 'text/html; charset=utf-8'

    def research_consensus_finish(self, q):
        from ..research import consensus
        try:
            result = consensus.complete_from_url(str(q.get('address') or ''))
        except consensus.ConsensusError as exc:
            raise ValueError(str(exc))
        self.engine.loop.call_soon(lambda: self.engine.events.publish('research.changed'))
        return result

    def research_consensus_key(self, q):
        from ..research import consensus, secrets
        key = str(q.get('key') or '').strip()
        if not key or len(key) > 400 or any(c.isspace() for c in key):
            raise ValueError('Paste the Consensus API key.')
        return {'stored': secrets.put(consensus.API_KEY_NAME, key)}

    def research_consensus_signout(self, q):
        from ..research import consensus
        consensus.sign_out()
        return {'ok': True}

    def research_consensus_test(self, q):
        from ..research import consensus
        return consensus.status()

    def research_search(self, q):
        """The chat commands /zotero and /consensus, and the search box of the settings page."""
        from ..research import library, tools
        source, query = str(q.get('source') or ''), str(q.get('query') or '').strip()
        conf = dict(self.engine.conf)
        try:
            if source == 'zotero':
                return {'source': source, 'items': library.zotero_search(query, int(q.get('limit') or 10), conf=conf)}
            if source == 'consensus':
                return {'source': source, 'text': tools.consensus_search(query, conf)}
        except library.LiteratureError as exc:
            raise ApiError(409, str(exc))
        raise ValueError('source is zotero or consensus')

    def commands_list(self, q):
        from .. import commands
        return {'commands': commands.catalog()}

    def refresh_accounts(self, q):
        """Look again for agents, sign-ins and local models, and refresh the usage rings."""
        from .. import setup_info, usage_refresh
        self.call(self.engine.refresh_backends, timeout=60)
        backends = self.call(lambda: list(self.engine.backends))
        setup_info.accounts(backends, self.engine.ai_conf, refresh=True)
        for group in ('anthropic', 'openai'):
            if any(b.get('group') == group for b in backends):
                try:
                    usage_refresh.refresh(group, self.engine.limits, backends)
                except Exception:
                    pass
        self.engine.loop.call_soon(lambda: self.engine.events.publish('limits.changed'))
        return self.accounts(q)

    def engine_handoff(self, q):
        """A newer Agent Hub on this computer asks for the data folder. Only when nothing runs; else it connects."""
        busy = self.call(lambda: [r.chat_id for r in self.engine.runs.values() if r.busy or r.state == 'queued'])
        handle = getattr(self.engine, 'handle', None)
        if busy or handle is None:
            return {'ok': False, 'reason': 'agents are working' if busy else 'this engine cannot hand over'}
        self.engine.events.publish('engine.handoff')
        handle.handoff()
        return {'ok': True}

    def updates_check(self, q):
        import os
        from .. import updates
        if q.q('auto') and os.environ.get('AGENT_HUB_NO_AUTO_REFRESH'):     # tests: no automatic network checks
            return {'version': '', 'newer': False, 'notes': '', 'error': '', 'current': updates.current_version()}
        return dict(updates.check(), current=updates.current_version())

    def updates_install(self, q):
        """Download the latest wheel, verify its SHA-256 against the release's SHA256SUMS.txt, install it."""
        from .. import updates
        release = updates.check()
        if release.get('error') or not release.get('newer'):
            # 0.22: "current" tells the page that nothing was wrong: this engine simply has the release already (the
            # one button then still updates the app window of the device that pressed it)
            return {'ok': False, 'error': release.get('error') or 'Already up to date.', 'version': release.get('version'),
                    'current': not release.get('error')}
        if q.get('hosted'):                       # inside a host app: into the user versions folder
            if (q.device or {}).get('kind') != 'local':
                raise PermissionError('a host app updates its own copy from this computer')
            from ..host import CONTRACT
            needs = tuple(int(x) for x in (q.get('needs') or CONTRACT)[:2])
            try:
                info = updates.install_for_host(release, self.engine.root / 'updates', needs)
            except Exception as exc:
                return {'ok': False, 'error': str(exc), 'version': release['version']}
            return {'ok': True, 'error': '', 'version': info['version'], 'hosted': True}
        from . import selfupdate
        if q.get('background'):                     # 0.11: the page follows /api/v1/updates/progress
            return selfupdate.start(self.engine, release, self.engine.root / 'updates')
        return selfupdate.apply(self.engine, release, self.engine.root / 'updates')

    def updates_progress(self, q):
        from . import selfupdate
        from .. import __version__
        return dict(selfupdate.progress(), current=__version__)

    def badges(self, q):
        """Sidebar badges: events left today, tasks due today or overdue, unread mail and drafts waiting."""
        from ..organizer.badges import counts
        out = counts(self.engine.organizer)
        try:
            out['paper'] = self.paper.store.unread()             # unread Purrview editions (a dot)
        except Exception:
            out['paper'] = 0
        return out

    def refresh_usage(self, q):
        """Refresh one ring now (Claude: one tiny Claude Code request; Codex: its logs). Runs off the engine loop."""
        from .. import usage_refresh
        group = str(q.get('group', ''))
        backends = self.call(lambda: list(self.engine.backends))
        result = usage_refresh.refresh(group, self.engine.limits, backends)
        self.engine.loop.call_soon(lambda: self.engine.events.publish('limits.changed'))
        return dict(result, updated=usage_refresh.human_age(result.get('observed')))

    SECRET_KEYS = re.compile(r'(?i)(key|token|secret|password)')

    def export_settings(self, q):
        from .. import settings_share, __version__
        data = settings_share.export(self.call(lambda: dict(self.engine.conf)), dict(self.paper.conf),
                                     interests=q.q('interests') == '1', version=__version__)
        return 200, json.dumps(data, indent=2, ensure_ascii=False).encode('utf8'), 'application/json; charset=utf-8'

    def import_settings(self, q):
        """``{data, apply}``: without ``apply``, what would change; with it, the settings are saved."""
        from .. import settings_share
        main, paper = settings_share.read((q.body or {}).get('data'))
        conf = self.call(lambda: dict(self.engine.conf))
        paper_conf = dict(self.paper.conf)
        out = {'settings': settings_share.changes(conf, main), 'newspaper': settings_share.changes(paper_conf, paper)}
        out['labels'] = settings_share.labels(out['settings'] + out['newspaper'])
        if not (q.body or {}).get('apply'):
            return dict(out, applied=False)
        if out['settings']:
            self.call(lambda: self.engine.save_settings(dict(self.engine.conf, **main)))      # tells every page
        if out['newspaper']:
            self.paper.save_settings(paper)
            self.engine.events.publish('newspaper.settings')
        return dict(out, applied=True)

    def put_settings(self, q):
        body = {k: v for k, v in (q.body or {}).items() if not self.SECRET_KEYS.search(k) or k in (
            'listen_everywhere_acknowledged',)}
        if (body.get('listen_everywhere') and not body.get('listen_everywhere_acknowledged')):
            raise ValueError('listening on every network interface needs the acknowledged warning')
        if (q.device or {}).get('kind') != 'local':     # 0.13: who may run programs is decided on the engine computer
            if 'code_python' in body and body['code_python'] != self.engine.conf.get('code_python'):
                raise PermissionError('this setting can only be changed on the engine computer')
            if body.get('code_remote') and not self.engine.conf.get('code_remote'):     # 0.13.2: off from anywhere,
                raise PermissionError('turning this on again is only possible on the engine computer '      # on only
                                      '(on a server: agent-hub code allow)')                             # there

        return self.call(lambda: self.engine.save_settings(dict(self.engine.conf, **body)))

    def providers(self, q):
        from .. import settings_store as ss
        conf = ss.load_ai()
        return {'catalog': {k: {kk: vv for kk, vv in v.items() if kk != 'key'} for k, v in ss.PROVIDERS.items()},
                'connections': [dict(c, has_key=bool(ss.api_key(c))) for c in conf.get('connections', [])]}

    def add_provider(self, q):
        from .. import settings_store as ss
        conn = ss.add_connection(str(q.get('provider', '')), str(q.get('label', '')), str(q.get('model', '')),
                                 str(q.get('base', '')), str(q.get('api_key', '')))
        self.call(self.engine.refresh_backends, timeout=60)
        return dict(conn, has_key=bool(ss.api_key(conn)))

    def update_provider(self, q):
        """0.22: ``{model, enabled: [...], label}`` — the main model of an account and the others to offer."""
        from .. import settings_store as ss
        body = q.body if isinstance(q.body, dict) else {}
        fields = {k: body[k] for k in ('model', 'enabled', 'label') if k in body}
        if 'model' in fields and not str(fields['model']).strip():
            raise ValueError('an account needs a model')
        if 'label' in fields:
            fields['label'] = str(fields['label'])[:60]
        conn = ss.update_connection(q.params['id'], **fields)
        self.call(self.engine.refresh_backends, timeout=60)
        return dict(conn, has_key=bool(ss.api_key(conn)))

    def provider_models(self, q):
        """0.22: the models an account offers: ``{id}`` of a saved account, or ``{provider, base, api_key}`` of one
        being added (the key is used for this one request and not stored)."""
        from .. import settings_store as ss
        models = ss.discover_models(str(q.get('provider', '')), str(q.get('base', '')), str(q.get('api_key', '')),
                                    str(q.get('id', '')))
        if q.get('id'):
            ss.update_connection(str(q.get('id')), models=models[:400])
        return {'models': models[:400]}

    def remove_provider(self, q):
        from .. import settings_store as ss
        ss.remove_connection(q.params['id'])
        self.call(self.engine.refresh_backends, timeout=60)
        return {'removed': q.params['id']}

    # ====================================================================== skills
    def skills(self, q):
        lib = self.engine.skills
        return {'skills': lib.list(), 'pending': [{k: v for k, v in c.items() if k != 'folder'}
                                                  for c in lib.pending.values()],
                'targets': {k: str(v) for k, v in lib.targets().items()},
                'mcp_servers': self.engine.conf.get('mcp_servers', [])}

    def skill_prepare(self, q):
        data = None
        source = q.get('source', '') if isinstance(q.body, dict) and '_raw' not in q.body else q.q('name', 'upload')
        if isinstance(q.body, dict) and '_raw' in q.body:
            data = q.body['_raw']
        elif q.get('data'):
            data = base64.b64decode(str(q.get('data')))
        if isinstance(q.body, dict) and isinstance(q.body.get('files'), list):     # "Import folder" (web)
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, 'w') as z:
                for f in q.body['files'][:2000]:
                    rel = str(f.get('path', '')).replace('\\', '/')
                    parts = [x for x in rel.split('/') if x not in ('', '.', '..')]
                    if parts:
                        z.writestr('/'.join(parts), base64.b64decode(str(f.get('data', ''))))
            name = str(q.body['files'][0].get('path', 'folder')).split('/')[0] if q.body['files'] else 'folder'
            return self.engine.skills.prepare(name or 'folder', buf.getvalue())
        if isinstance(q.body, dict) and '_raw' not in q.body and str(q.get('input', '')).strip():
            return self.engine.skills.prepare_input(str(q.get('input')), chat=str(q.get('chat', '')))
        if not source and data is None:
            raise ValueError('give a folder, a .zip / .skill file or a GitHub URL')
        return self.engine.skills.prepare(source, data)

    def skill_approve(self, q):
        selected = q.get('selected')
        return self.engine.skills.approve(str(q.get('id', '')), str(q.get('hash', '')),
                                          [str(x) for x in selected] if isinstance(selected, list) else None)

    def skill_reject(self, q):
        return {'rejected': self.engine.skills.reject(str(q.get('id', '')))}

    def skill_toggle(self, q):
        self.engine.skills.set_enabled(q.params['name'], bool(q.get('enabled')))
        return {'skills': self.engine.skills.list()}

    def skill_remove(self, q):
        self.engine.skills.uninstall(q.params['name'])
        return {'skills': self.engine.skills.list()}

    def skill_update(self, q):
        card = self.engine.skills.check_update(q.params['name'])
        return card or {'up_to_date': True}

    # ====================================================================== organizer
    def calendar_add(self, q):
        cal = self.org_call(lambda o: o.calendar.add_calendar(str(q.get('name', 'Calendar')), str(q.get('color', ''))))
        self.engine.events.publish('organizer.changed', kind='calendar')
        return cal

    def calendar_change(self, q):
        fields = {k: v for k, v in (q.body or {}).items() if k in ('name', 'color', 'visible', 'order')}
        cal = self.org_call(lambda o: o.calendar.update_calendar(q.params['id'], **fields))
        self.engine.events.publish('organizer.changed', kind='calendar')
        return cal

    def calendar_subscribe(self, q):
        from ..organizer import sync
        url = str(q.get('url', '')).strip()
        if not url:
            raise ValueError('give the address of the calendar')
        cal = sync.subscribe(self.engine.organizer.calendar, url, str(q.get('name', '')))   # network: off the loop
        self.engine.events.publish('organizer.changed', kind='calendar')
        return cal

    def calendar_events(self, q):
        start = q.q('start') or dt.date.today().isoformat()
        end = q.q('end') or (dt.date.fromisoformat(start[:10]) + dt.timedelta(days=7)).isoformat()
        from ..organizer import meetings
        found = self.org_call(lambda o: o.calendar.occurrences(start, end))
        return {'events': [dict(o, link=meetings.event_link(o)) for o in found]}

    def calendar_create(self, q):
        fields = dict(q.body or {})
        event = self.org_call(lambda o: o.create_entry(fields, created_by='user'))
        self.engine.events.publish('organizer.changed', kind='calendar')
        if fields.get('kind') == 'task':
            self.engine.events.publish('organizer.changed', kind='todo')
        return event

    def calendar_update(self, q):
        fields = dict(q.body or {})
        instance = fields.pop('instance', '')
        scope = fields.pop('scope', 'all')
        uid = q.params['id']

        def go(o):
            if instance and scope == 'this':
                return o.calendar.update_occurrence(uid, instance, **fields)
            if instance and scope == 'following':
                return o.calendar.split_series(uid, instance, **fields)
            return o.update_event(uid, **fields)
        event = self.org_call(go)
        self.engine.events.publish('organizer.changed', kind='calendar')
        return event

    def calendar_delete(self, q):
        uid, instance, scope = q.params['id'], q.q('instance'), q.q('scope', 'all')

        def go(o):
            snap = o.snapshot(uid)
            if instance and scope == 'this':
                o.calendar.delete_occurrence(uid, instance)
            elif instance and scope == 'following':
                o.calendar.end_series_before(uid, instance)
            else:
                o.delete_event(uid)
            return snap
        snap = self.org_call(go)
        self.engine.events.publish('organizer.changed', kind='calendar')
        return {'deleted': uid, 'undo': snap}

    def calendar_link(self, q):
        """The meeting link the editor shows while typing: {conference, location, description} → detected link."""
        from ..organizer import meetings
        body = q.body or {}
        return {'link': meetings.event_link({k: str(body.get(k, ''))[:4000] for k in
                                              ('conference', 'location', 'description')})}

    def calendar_restore(self, q):
        """Undo a delete: the snapshot returned by DELETE /calendar/events/{id}."""
        snap = (q.body or {}).get('undo') or {}
        if not isinstance(snap.get('event'), dict) or not snap['event'].get('uid'):
            raise ValueError('nothing to restore')
        event = self.org_call(lambda o: o.restore(snap))
        self.engine.events.publish('organizer.changed', kind='calendar')
        self.engine.events.publish('organizer.changed', kind='todo')
        return event

    def calendar_ics(self, q):
        text = self.org_call(lambda o: o.calendar.export_ics([q.q('calendar')] if q.q('calendar') else None))
        return 200, text.encode('utf8'), 'text/calendar; charset=utf-8'

    def calendar_import(self, q):
        text = q.body['_raw'].decode('utf8', 'replace') if isinstance(q.body, dict) and '_raw' in q.body else \
            str(q.get('text', ''))
        result = self.org_call(lambda o: o.calendar.import_ics(text, name=q.q('name', 'Imported')))
        self.engine.events.publish('organizer.changed', kind='calendar')
        return result

    def todo_lists(self, q):
        return self.org_call(lambda o: {'lists': o.todo.lists(), 'counts': o.todo.counts(), 'tags': o.todo.tags()})

    def todo_add_list(self, q):
        lst = self.org_call(lambda o: o.todo.add_list(str(q.get('name', 'List')), str(q.get('color', '')),
                                                      str(q.get('icon', 'list'))))
        self.engine.events.publish('organizer.changed', kind='todo')
        return lst

    def todo_tasks(self, q):
        view = q.q('view', 'open')
        list_id = view[5:] if view.startswith('list:') else ''
        name = 'all' if list_id else view
        return {'tasks': self.org_call(lambda o: o.todo.view(name, query=q.q('q'), tag=q.q('tag'),
                                                             sort=q.q('sort', 'manual'), list_id=list_id))}

    def todo_create(self, q):
        task = self.org_call(lambda o: o.add_task(dict(q.body or {}), created_by='user'))
        self.engine.events.publish('organizer.changed', kind='todo')
        return task

    def todo_quick(self, q):
        from ..organizer.todo import parse_quick
        fields = parse_quick(str(q.get('text', '')))
        if q.get('list'):
            fields['list'] = str(q.get('list'))

        def add(o):
            name = fields.pop('list_name', '')
            found = o.todo.list_by_name(name) if name else None
            if found:
                fields['list'] = found['id']
            return o.add_task(fields, created_by='user')
        task = self.org_call(add)
        self.engine.events.publish('organizer.changed', kind='todo')
        return task

    def todo_update(self, q):
        tid = q.params['id']
        fields = dict(q.body or {})

        def go(o):
            if 'done' in fields and len(fields) == 1:
                return o.complete_task(tid, bool(fields['done']))
            if 'subtask' in fields:
                return o.todo.toggle_subtask(tid, str(fields['subtask']), bool(fields.get('subtask_done')))
            return o.update_task(tid, **fields)
        task = self.org_call(go)
        self.engine.events.publish('organizer.changed', kind='todo')
        return task

    def notes_list(self, q):
        project = q.q('project', None) if 'project' in (q.query or {}) else None
        links = {k: q.q(k) for k in ('task', 'event', 'chat') if q.q(k)}
        return self.org_call(lambda o: {'notes': o.notes.list(project=project, query=q.q('q', ''),
                                                              archived=q.q('archived', '') == '1', tag=q.q('tag', ''),
                                                              links=links or None),
                                        'tags': o.notes.tags()})

    def notes_create(self, q):
        note = self.org_call(lambda o: o.notes.create(q.body if isinstance(q.body, dict) else {}))
        self.engine.events.publish('organizer.changed', kind='notes', note=note['id'])
        return note

    def notes_update(self, q):
        from ..organizer.notes import Conflict
        fields = {k: v for k, v in (q.body or {}).items() if k != 'base'}
        def go(o):
            note = o.notes.update(q.params['id'], fields, q.get('base'))
            if note.get('from') == 'to-do notes' and 'body' in fields:
                o.todo.set_notes(note['body'])        # the to-do window's Notes page stays the same text
            return note
        try:
            note = self.org_call(go)
        except Conflict as exc:
            raise ApiError(409, json.dumps(exc.note))
        self.engine.events.publish('organizer.changed', kind='notes', note=note['id'])
        return note

    def notes_delete(self, q):
        if not self.org_call(lambda o: o.notes.delete(q.params['id'])):
            raise KeyError('no such note')
        self.engine.events.publish('organizer.changed', kind='notes', note=q.params['id'])
        return {'ok': True}

    @staticmethod
    def _notes_version(text: str) -> str:
        import hashlib
        return hashlib.sha256(text.encode('utf8')).hexdigest()[:16]

    def todo_notes(self, q):
        def go(o):
            text = o.todo.notes()                              # reloads the file
            return {'notes': text, 'version': self._notes_version(text),
                    'updated': str(o.todo.file.data['meta'].get('notes_updated', ''))}
        return self.org_call(go)

    def todo_set_notes(self, q):
        """Save the notes. With ``base`` (the ``version`` the editor started from), a change saved meanwhile on
        another device is never overwritten: the answer is 409 with the current notes, to merge."""
        text = str(q.get('notes', ''))
        base = q.get('base')

        def go(o):
            current = o.todo.notes()
            if base is not None and str(base) != self._notes_version(current) and current != text:
                return {'conflict': True, 'notes': current, 'version': self._notes_version(current)}
            o.todo.set_notes(text)
            saved = o.todo.notes()
            return {'notes': saved, 'version': self._notes_version(saved),
                    'updated': str(o.todo.file.data['meta'].get('notes_updated', ''))}
        out = self.org_call(go)
        if out.get('conflict'):
            raise ApiError(409, json.dumps({'notes': out['notes'], 'version': out['version']}))
        self.engine.events.publish('organizer.changed', kind='notes')
        return out

    def todo_delete(self, q):
        self.org_call(lambda o: o.delete_task(q.params['id']))
        self.engine.events.publish('organizer.changed', kind='todo')
        return {'deleted': q.params['id']}

    @staticmethod
    def _account(a: dict) -> dict:
        return {k: v for k, v in a.items() if not re.search(r'(?i)password|secret|token', k)}

    def mail_presets(self, q):
        from ..organizer import secrets
        from ..organizer.mail import PRESETS
        return {'presets': [dict(v, key=k) for k, v in PRESETS.items()], 'secure': secrets.secure()}

    @staticmethod
    def _mail_fields(q) -> dict:
        allowed = ('label', 'address', 'preset', 'kind', 'imap', 'smtp', 'username', 'folders', 'poll_minutes', 'idle',
                   'enabled', 'sent_folder', 'admin_detection', 'aliases', 'display_name')
        fields = {k: q.get(k) for k in allowed if q.get(k) is not None}
        for side in ('imap', 'smtp'):
            if isinstance(fields.get(side), dict):
                v = fields[side]
                fields[side] = {'host': str(v.get('host', '')).strip()[:200], 'port': int(v.get('port') or 0) or
                                (993 if side == 'imap' else 587),
                                'security': v.get('security') if v.get('security') in ('ssl', 'starttls', 'none')
                                else 'ssl'}
        if fields.get('kind') not in (None, 'imap'):
            raise ValueError('From the web pages, accounts connect with IMAP and an (app) password; '
                             'Google and Microsoft sign-in work in the desktop app on the engine computer.')
        return fields

    def mail_add_account(self, q):
        from ..organizer import secrets
        fields = dict(self._mail_fields(q), kind='imap')
        password = str(q.get('password') or '')
        acc = self.org_call(lambda o: o.mail.add_account(fields, password))
        self.engine.events.publish('organizer.changed', kind='mail')
        where = 'keyring' if secrets._keyring() is not None else 'vault' if secrets.VAULT is not None else 'session'
        return {'account': self._account(acc), 'stored': where if password else ''}

    def mail_update_account(self, q):
        fields = {k: v for k, v in self._mail_fields(q).items() if k not in ('address', 'preset', 'kind')}
        password = str(q.get('password') or '')

        def go(o):
            acc = o.mail.update_account(q.params['id'], **fields)
            if password:
                o.mail.set_secret(acc['id'], password)
            return acc
        acc = self.org_call(go)
        self.engine.events.publish('organizer.changed', kind='mail')
        return {'account': self._account(acc)}

    def mail_remove_account(self, q):
        self.org_call(lambda o: o.mail.remove_account(q.params['id']))
        self.engine.events.publish('organizer.changed', kind='mail')
        return {'ok': True}

    def mail_test_account(self, q):
        """Connect with the fields as typed (and the password typed, or the stored one): the folders, or why not."""
        from ..organizer.mail import PRESETS, ImapClient
        from ..organizer.secrets import redact
        fields = self._mail_fields(q)
        preset = PRESETS.get(fields.get('preset') or 'custom', PRESETS['custom'])
        acc = {'id': str(q.get('id') or 'test'), 'kind': 'imap', 'address': str(fields.get('address', '')).strip(),
               'imap': fields.get('imap') or dict(preset['imap']), 'smtp': fields.get('smtp') or dict(preset['smtp']),
               'username': fields.get('username') or str(fields.get('address', '')).strip(), 'oauth': {}}
        password = str(q.get('password') or '')
        client = ImapClient(acc)
        if password:
            client.secret = lambda: password
        try:
            folders = client.folders()                       # network: this request's own thread
        except Exception as exc:
            return {'ok': False, 'error': redact(str(exc), password)[:300] or exc.__class__.__name__}
        return {'ok': True, 'folders': folders[:40]}

    def mail_messages(self, q):
        account, folder = q.q('account'), q.q('folder', 'INBOX')
        org = self.engine.organizer
        if q.q('cached', '1') == '1' or not account:
            return {'messages': org.mail.cached(account, q.q('q'), int(q.q('limit', '50') or 50))}
        client = org.mail.client(account)                     # network: off the engine loop
        msgs = client.search(q.q('q'), folder) if q.q('q') else client.recent(folder, days=int(q.q('days', '7') or 7))
        org.mail.remember(msgs)
        return {'messages': msgs}

    def outbox_send(self, q):
        """The user pressed Send on the card that showed this exact message (digest)."""
        item_id, digest = q.params['id'], str(q.get('digest', ''))
        outbox = self.engine.organizer.mail.outbox
        ticket = outbox.approve(item_id, digest)               # raises unless the shown digest matches
        result = outbox.execute(ticket)
        self.engine.events.publish('organizer.changed', kind='mail')
        self.engine.events.publish('outbox.sent', id=item_id, device=(q.device or {}).get('name', ''))
        return result

    def outbox_edit(self, q):
        fields = {k: v for k, v in (q.body or {}).items() if k in ('to', 'cc', 'bcc', 'subject', 'body', 'account')}
        item = self.org_call(lambda o: o.mail.outbox.edit(q.params['id'], **fields))
        self.engine.events.publish('organizer.changed', kind='mail')
        return item

    def outbox_discard(self, q):
        item = self.org_call(lambda o: o.mail.outbox.discard(q.params['id']))
        self.engine.events.publish('organizer.changed', kind='mail')
        return item

    # ====================================================================== push, voice
    def push_key(self, q):
        if self.server.push is None:
            return {'available': False, 'reason': 'install the "cryptography" package on the engine'}
        return {'available': True, 'key': self.server.push.public_key()}

    def push_subscribe(self, q):
        if self.server.push is None:
            raise RuntimeError('web push is not available on this engine')
        return self.server.push.subscribe(q.device['id'], q.get('subscription') or {}, q.get('kinds'))

    def push_unsubscribe(self, q):
        if self.server.push is None:
            return {'removed': 0}
        return {'removed': self.server.push.unsubscribe(device=q.device['id'])}

    def push_test(self, q):
        if self.server.push is None:
            raise RuntimeError('web push is not available on this engine')
        return {'accepted': self.server.push.send('approval', 'Agent Hub', 'Test notification', {})}

    def voice_status(self, q):
        from ..voice import speech
        lang = self.engine.conf.get('voice_language', 'en')
        return {'vosk': speech.vosk_installed(), 'model': speech.model_available(lang), 'language': lang,
                'cloud': bool(self.engine.conf.get('voice_cloud_consent'))}

    def transcribe(self, q):
        """Audio recorded by a browser microphone: 16 kHz mono 16-bit PCM (``application/octet-stream``) or WAV."""
        from ..voice import speech
        raw = q.body.get('_raw') if isinstance(q.body, dict) else None
        if not raw:
            raise ValueError('no audio')
        if raw[:4] == b'RIFF':
            import io
            import wave
            with wave.open(io.BytesIO(raw)) as w:
                if w.getsampwidth() != 2 or w.getnchannels() != 1:
                    raise ValueError('WAV must be 16-bit mono')
                rate, pcm = w.getframerate(), w.readframes(w.getnframes())
        else:
            rate, pcm = int(q.q('rate', '16000') or 16000), raw
        conf = self.engine.conf
        lang = q.q('language') or conf.get('voice_language', 'en')
        if conf.get('voice_backend') == 'cloud' and conf.get('voice_cloud_consent'):
            from .. import settings_store as ss
            conn = next((c for c in ss.load_ai().get('connections', []) if c['id'] == conf.get('voice_cloud_connection')),
                        None)
            if conn is None:
                raise ValueError('choose the cloud account in Settings › Voice')
            text = speech.transcribe_cloud(pcm, conn.get('base') or ss.PROVIDERS[conn['provider']]['base'],
                                           ss.api_key(conn), lang)
        else:
            if not speech.available(lang):
                raise RuntimeError('offline speech recognition is not installed on the engine '
                                   '(Settings › Voice › Download the model)')
            text = speech.Transcriber.transcribe_pcm16(pcm, rate, lang)
        return {'text': text}

    # ====================================================================== moving, profiles, diagnostics
    def export_setup(self, q):
        from . import portable
        data = self.call(lambda: portable.export_setup(self.engine), timeout=120)
        return 200, data, 'application/zip'

    def import_setup(self, q):
        from . import portable
        raw = q.body.get('_raw') if isinstance(q.body, dict) else None
        if not raw:
            raise ValueError('send the exported .zip')
        result = self.call(lambda: portable.import_setup(self.engine, raw), timeout=120)
        self.engine.chats_changed()
        return result

    def export_profile(self, q):
        from . import portable
        return self.call(lambda: portable.export_profile(self.engine))

    def import_profile(self, q):
        from . import portable
        return self.call(lambda: portable.import_profile(self.engine, q.body or {}))

    def diagnose(self, q):
        from . import diagnose
        return diagnose.report(self.server)

    def service_status(self, q):
        from . import service
        return service.status()

    def service_set(self, q):
        from . import service
        result = service.install(int(self.engine.conf.get('server_port', 8765))) if q.get('enable') else \
            service.uninstall()
        self.call(lambda: self.engine.save_settings(dict(self.engine.conf, keep_running=bool(q.get('enable')))))
        return result


def _ctype(name: str) -> str:
    import mimetypes
    return mimetypes.guess_type(name)[0] or 'application/octet-stream'
