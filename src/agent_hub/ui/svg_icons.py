"""Line icons of Agent Hub: the same 24 px SVG set as SPM Studio (stroke 1.75, round caps and joins),
coloured from the live theme tokens. Icons that SPM Studio does not have (brainstorm, dock, full access — a
cat paw: a cat goes anywhere —, layouts, archive, help, calendar, to-do, mail …) are drawn in the
same style. No emoji or font glyphs are used anywhere.
"""
from __future__ import annotations

_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{c}" '
        'stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">{d}</svg>')

ICONS = {
    # ---- 0.30.1: draw around something
    'draw-around': '<path d="M12 4.500c4.700 0 8 2.700 8 6.300S16.700 17 12 17s-8-2.600-8-6.200 3.300-6.300 8-6.300z" stroke-dasharray="3.200 2.800"/><path d="M9.500 17c-.4 1.600-1.500 2.700-3.500 3"/><circle cx="12" cy="10.800" r="1.600"/>',
    # ---- 0.29: Astrophoto (Saturn: the planet, its ring passing in front)
    'saturn': '<path d="M15.80 15.25A5 5 0 0 1 10.83 16.86M7.78 14.69A5 5 0 1 1 16.99 11.69"/><path d="M16.50 7.87A10.4 3.0 -18 1 1 5.94 11.30"/>',
    # ---- 0.26: the desk beside a chat and the Workshop
    'printer3d': '<path d="M4 4v16h16V4"/><path d="M4 4h16"/><path d="M4 9h16"/><path d="M10 9v2.2l2 1.8 2-1.8V9"/><path d="M8.5 20v-3.500h7V20"/>',
    'board': '<rect x="3.5" y="4.5" width="17" height="12.5" rx="1.5"/><path d="M7 13.500c1.500-4 3-4 3.500-1.500s1.500 1 2.500-1 2-2 3.500-1.500"/><path d="M9 20l1.500-3M15 20l-1.500-3"/>',
    'app-window': '<rect x="3.5" y="4.5" width="17" height="15" rx="1.5"/><path d="M3.5 8.500h17"/><path d="M6 6.500v.1M8.300 6.500v.1"/><path d="M10.500 11.500l4 2.500-4 2.500z"/>',
    'desk-panel': '<rect x="3.5" y="4.5" width="17" height="15" rx="1.5"/><path d="M12.500 4.500v15"/><path d="M15 8.500h3M15 11.500h3"/>',
    'pause': '<path d="M8.500 6v12M15.500 6v12"/>',
    'light': '<path d="M9 16.500c0-2-2.500-3-2.500-6a5.500 5.500 0 0 1 11 0c0 3-2.500 4-2.500 6z"/><path d="M9.500 19.500h5"/>',
    'eraser': '<path d="M9 19.500 4.500 15a1.500 1.500 0 0 1 0-2l8-8a1.500 1.500 0 0 1 2 0l5 5a1.500 1.500 0 0 1 0 2L12 19.500z"/><path d="M8.500 9l6.500 6.500"/><path d="M8 19.500h12"/>',
    'marker': '<path d="M9 13.500l6.500-9 4 3-6.500 9z"/><path d="M9 13.500l-1 4 3.500.5 1.500-1.500"/><path d="M4 20.500h8"/>',
    'lasso': '<path d="M6 3.500l5 14 2-5.500 5.500-2z"/>',
    'arrow-shape': '<path d="M5 19 18.500 5.500"/><path d="M11 5.500h7.500V13"/>',
    'thought': '<path d="M12 4.500c4.400 0 8 2.700 8 6s-3.600 6-8 6c-.8 0-1.600-.1-2.300-.3L6 18.500l.7-3.300C5 14.100 4 12.400 4 10.500c0-3.300 3.600-6 8-6z"/>',
    'nozzle': '<path d="M8 4h8v6l-3 4v2h-2v-2l-3-4z"/><path d="M8 19.500h8"/>',
    'spool': '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="2.500"/><path d="M12 4v2.500M12 17.500V20M4 12h2.500M17.500 12H20"/>',
    # ---- 0.24: window buttons drawn inside the app (Linux), and the marks of the specialist agents
    'win-min': '<path d="M6 12.5h12"/>',
    'win-max': '<rect x="6" y="6" width="12" height="12" rx="1.5"/>',
    'win-restore': '<rect x="5.5" y="8.5" width="10" height="10" rx="1.5"/><path d="M8.5 8.5V6.5a1 1 0 0 1 1-1h8a1 1 0 0 1 1 1v8a1 1 0 0 1-1 1h-2"/>',
    'agent-searcher': '<circle cx="10.5" cy="10.5" r="5.5"/><path d="M14.6 14.6 19.5 19.5"/><path d="M10.5 7.8v5.4M7.8 10.5h5.4"/>',
    'agent-reader': '<path d="M3.5 6.5c2.8-1.3 5.6-1.3 8.5.6 2.9-1.9 5.7-1.9 8.5-.6v12c-2.8-1.3-5.6-1.3-8.5.6-2.9-1.9-5.7-1.9-8.5-.6z"/><path d="M12 7.1v12"/>',
    'agent-writer': '<path d="M15.5 4.5 19.5 8.5 9 19H5v-4z"/><path d="M13 7l4 4"/><path d="M13.5 19.5h6"/>',
    'agent-synthesist': '<circle cx="6" cy="7" r="2.2"/><circle cx="18" cy="7" r="2.2"/><circle cx="12" cy="17.5" r="2.5"/><path d="M7.6 8.6 10.6 15.3M16.4 8.6 13.4 15.3M8.2 7h7.6"/>',
    'agent-reviewer': '<path d="M12 3.5 5 6v5.5c0 4.3 3 7.6 7 9 4-1.4 7-4.7 7-9V6z"/><path d="M9 12l2.2 2.2L15.5 10"/>',
    'agent-coder': '<path d="M8.5 7 3.5 12l5 5M15.5 7l5 5-5 5"/><path d="M13.5 5.5 10.5 18.5"/>',
    'agent-planner': '<path d="M9 6.5h11M9 12h11M9 17.5h11"/><path d="M3.8 6.5l1.2 1.2 2-2.2"/><path d="M3.8 12l1.2 1.2 2-2.2"/><circle cx="5" cy="17.5" r="1.1"/>',
    'agent-teacher': '<path d="M2.5 9 12 4.5 21.5 9 12 13.5z"/><path d="M6.5 11v4.5c3.3 2.3 7.7 2.3 11 0V11"/><path d="M21.5 9v5"/>',
    'agent-translator': '<path d="M4 5.5h8M8 4v1.5c0 4-2 7-4.5 8.5M6 9.5c1.3 2 3.3 3.5 5.5 4.2"/><path d="M12.5 20l4-9 4 9M14 17h5"/>',
    'agent-analyst': '<path d="M4 20V4M4 20h16"/><path d="M7.5 15.5l3.5-4 3 2.5 5-6.5"/>',
    'agent-designer': '<circle cx="12" cy="12" r="8.5"/><circle cx="8.5" cy="9.5" r="1.2"/><circle cx="12.5" cy="7.5" r="1.2"/><circle cx="15.8" cy="10.5" r="1.2"/><path d="M12 20.5c-1.5-1.5-1-3.5 1-3.5h2.5"/>',
    'agent-custom': '<circle cx="12" cy="8.5" r="3.5"/><path d="M5 20c.8-3.8 3.6-6 7-6s6.2 2.2 7 6"/><path d="M18.5 3.5v3M17 5h3"/>',
    'attach': '<path d="M15.5 7.5 8.8 14.2a2 2 0 0 0 2.8 2.8l6.9-6.9a4 4 0 0 0-5.7-5.7l-6.9 6.9a6 6 0 0 0 8.5 8.5l6.1-6.1"/>',
    'mic': '<rect x="9" y="3.5" width="6" height="11" rx="3"/><path d="M5.5 11v1a6.5 6.5 0 0 0 13 0v-1"/><path d="M12 18v2.5M8.5 20.5h7"/>',
    'stop': '<rect x="6.5" y="6.5" width="11" height="11" rx="1.5"/>',
    'send': '<path d="M4 12 20 4l-5 16-3.5-6.5z"/><path d="M11.5 13.5 20 4"/>',
    'close': '<path d="M6 6l12 12M18 6 6 18"/>',
    'settings': '<path d="M4 7h9M18 7h2M4 17h3M12 17h8"/><circle cx="15.5" cy="7" r="2.2"/><circle cx="9.5" cy="17" r="2.2"/>',
    'gear': '<path d="M10.19 5.24 L10.56 2.91 L13.44 2.91 L13.81 5.24 L15.50 5.94 L17.41 4.56 L19.44 6.59 L18.06 8.50 L18.76 10.19 L21.09 10.56 L21.09 13.44 L18.76 13.81 L18.06 15.50 L19.44 17.41 L17.41 19.44 L15.50 18.06 L13.81 18.76 L13.44 21.09 L10.56 21.09 L10.19 18.76 L8.50 18.06 L6.59 19.44 L4.56 17.41 L5.94 15.50 L5.24 13.81 L2.91 13.44 L2.91 10.56 L5.24 10.19 L5.94 8.50 L4.56 6.59 L6.59 4.56 L8.50 5.94z"/><circle cx="12" cy="12" r="3.1"/>',
    'refresh': '<path d="M19.5 12A7.5 7.5 0 1 1 17 6.4"/><path d="M19.5 4v4h-4"/>',
    'copy': '<rect x="8" y="8" width="11.5" height="11.5" rx="1.5"/><path d="M5 15.5V5.5A1 1 0 0 1 6 4.5h9.5"/>',
    'edit': '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13.5 6.5l4 4"/>',
    'more': '<circle cx="6" cy="12" r="1.2"/><circle cx="12" cy="12" r="1.2"/><circle cx="18" cy="12" r="1.2"/>',
    'menu': '<path d="M4 7h16M4 12h16M4 17h16"/>',
    'plus': '<path d="M12 5v14M5 12h14"/>',
    'float': '<rect x="3.5" y="6.5" width="12" height="12" rx="1.5"/><path d="M12 3.5h8.5V12"/><path d="M20.5 3.5 13 11"/>',
    'camera': '<path d="M4 8.5h3l1.5-2.5h7L17 8.5h3v10.5H4z"/><circle cx="12" cy="13.5" r="3.5"/>',  # 0.23: photos of paper
    'scan': '<rect x="3.5" y="4.5" width="17" height="15" rx="1.5"/><path d="M3.5 16l5-5 4 4 3-3 5 5"/><circle cx="15.5" cy="8.5" r="1.3"/>',
    'info': '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5"/><path d="M12 7.6v.1"/>',
    'search': '<circle cx="10.5" cy="10.5" r="6"/><path d="M15 15l5 5"/>',
    'trash': '<path d="M4.5 7h15"/><path d="M9 7V5h6v2"/><path d="M6.5 7l1 12.5h9l1-12.5"/>',
    'check': '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    'chevron-down': '<path d="M6 9l6 6 6-6"/>',
    'chevron-up': '<path d="M6 15l6-6 6 6"/>',
    'folder': '<path d="M3.5 7.5A1.5 1.5 0 0 1 5 6h4l2 2h8a1.5 1.5 0 0 1 1.5 1.5v8A1.5 1.5 0 0 1 19 19H5a1.5 1.5 0 0 1-1.5-1.5z"/>',
    'ai': '<path d="M11 3.5l1.8 4.9 4.9 1.8-4.9 1.8L11 16.9l-1.8-4.9-4.9-1.8 4.9-1.8z"/><path d="M18 14.5l.8 2 2 .8-2 .8-.8 2-.8-2-2-.8 2-.8z"/>',
    'history': '<path d="M4 12a8 8 0 1 0 2.4-5.7"/><path d="M4 4v4h4"/><path d="M12 8v4l3 2"/>',
    'keep': '<path d="M9 4h6l-1 6 3 3H7l3-3z"/><path d="M12 13v7"/>',
    'compare': '<rect x="3.5" y="5" width="7" height="14" rx="1.5"/><rect x="13.5" y="5" width="7" height="14" rx="1.5"/>',
    'download': '<path d="M12 4v11"/><path d="M7.5 10.5 12 15l4.5-4.5"/><path d="M5 19.5h14"/>',
    'export': '<path d="M12 15V4"/><path d="M7.5 8.5 12 4l4.5 4.5"/><path d="M5 13.5v5A1.5 1.5 0 0 0 6.5 20h11a1.5 1.5 0 0 0 1.5-1.5v-5"/>',
    'import': '<path d="M12 4v11"/><path d="M7.5 10.5 12 15l4.5-4.5"/><path d="M5 13.5v5A1.5 1.5 0 0 0 6.5 20h11a1.5 1.5 0 0 0 1.5-1.5v-5"/>',
    'minus': '<path d="M6 12h12"/>',
    'link': '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
    'run': '<path d="M8 5.5v13l10-6.5z"/>',
    'brainstorm': '<path d="M9.5 17.5h5M10.5 20.5h3"/><path d="M12 3.5a5.8 5.8 0 0 0-3.4 10.5c.6.5.9 1.1.9 1.9v.1h5v-.1c0-.8.3-1.4.9-1.9A5.8 5.8 0 0 0 12 3.5z"/>',
    'dock': '<rect x="3.5" y="4.5" width="17" height="15" rx="1.5"/><path d="M20.5 4.5 13.5 11.5"/><path d="M13.5 7.5v4h4"/>',
    'full': '<path d="M12 12.2c-2.7 0-5.2 2.6-5.2 4.9 0 1.6 1.2 2.5 2.7 2.5.9 0 1.6-.5 2.5-.5s1.6.5 2.5.5c1.5 0 2.7-.9 2.7-2.5 0-2.3-2.5-4.9-5.2-4.9z"/>'
            '<ellipse cx="5.6" cy="10.6" rx="1.6" ry="2.1" transform="rotate(-18 5.6 10.6)"/><ellipse cx="9.4" cy="6.6" rx="1.7" ry="2.3" transform="rotate(-6 9.4 6.6)"/>'
            '<ellipse cx="14.6" cy="6.6" rx="1.7" ry="2.3" transform="rotate(6 14.6 6.6)"/><ellipse cx="18.4" cy="10.6" rx="1.6" ry="2.1" transform="rotate(18 18.4 10.6)"/>',
    'classic': '<rect x="3.5" y="4.5" width="17" height="15" rx="1.5"/><path d="M14.5 4.5v15"/><path d="M16.8 8.5h1.7M16.8 11.5h1.7"/>',
    'archive': '<rect x="3.5" y="4.5" width="17" height="4.5" rx="1"/><path d="M5 9v9.5A1.5 1.5 0 0 0 6.5 20h11a1.5 1.5 0 0 0 1.5-1.5V9"/><path d="M10 13h4"/>',
    'help': '<circle cx="12" cy="12" r="8.5"/><path d="M9.6 9.6a2.5 2.5 0 0 1 4.8.9c0 1.7-2.4 2.1-2.4 3.6"/><path d="M12 16.9v.1"/>',
    'layout-single': '<rect x="4" y="5" width="16" height="14" rx="1.5"/>',
    'layout-columns': '<rect x="3.5" y="5" width="7" height="14" rx="1.5"/><rect x="13.5" y="5" width="7" height="14" rx="1.5"/>',
    'layout-grid': '<rect x="4" y="4" width="7" height="7" rx="1.5"/><rect x="13" y="4" width="7" height="7" rx="1.5"/><rect x="4" y="13" width="7" height="7" rx="1.5"/><rect x="13" y="13" width="7" height="7" rx="1.5"/>',
    'warning': '<path d="M12 4.5 3 19.5h18z"/><path d="M12 10v4.5"/><path d="M12 17.2v.1"/>',
    'regenerate': '<path d="M19.5 12A7.5 7.5 0 1 1 17 6.4"/><path d="M19.5 4v4h-4"/><path d="M10 9.5v5l4-2.5z"/>',
    'prompt': '<path d="M6 3.5h8.5L19 8v12.5H6z"/><path d="M14 3.5V8h5"/><path d="M8.8 12.5l2 1.7-2 1.8M12.5 16.5h3"/>',
    'chat-new': '<path d="M5 5.5h14v10H10l-4 3.5v-3.5H5z"/><path d="M12 8v5M9.5 10.5h5"/>',
    'usage': '<path d="M4 19.5h16"/><path d="M7 16v-4M12 16V7M17 16v-6"/>',
    # ---- 0.3: calendar, to-do, e-mail, sidebar
    'calendar': '<rect x="3.5" y="5" width="17" height="15" rx="1.5"/><path d="M3.5 9.5h17"/><path d="M8 3.5v3M16 3.5v3"/>',
    'calendar-day': '<rect x="3.5" y="5" width="17" height="15" rx="1.5"/><path d="M3.5 9.5h17"/><path d="M8 3.5v3M16 3.5v3"/><rect x="7.5" y="12.5" width="4" height="4" rx=".8"/>',
    'calendar-week': '<rect x="3.5" y="5" width="17" height="15" rx="1.5"/><path d="M3.5 9.5h17"/><path d="M8 3.5v3M16 3.5v3"/><path d="M7 14h10"/>',
    'calendar-month': '<rect x="3.5" y="5" width="17" height="15" rx="1.5"/><path d="M3.5 9.5h17"/><path d="M8 3.5v3M16 3.5v3"/><path d="M7.5 13h.1M12 13h.1M16.5 13h.1M7.5 16.5h.1M12 16.5h.1M16.5 16.5h.1"/>',
    'schedule': '<path d="M9 6.5h11M9 12h11M9 17.5h11"/><path d="M4.5 6.5h.1M4.5 12h.1M4.5 17.5h.1"/>',
    'todo': '<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M8 12.2l2.6 2.6L16 9.4"/>',
    'checklist': '<path d="M4 6.5l1.5 1.5L8 5.5M4 12.5l1.5 1.5L8 11.5"/><path d="M11 7h9M11 13h9M11 19h9"/><path d="M5 19h1.5"/>',
    'circle': '<circle cx="12" cy="12" r="7.5"/>',
    'circle-check': '<circle cx="12" cy="12" r="7.5"/><path d="M8.6 12.2l2.3 2.3 4.5-4.6"/>',
    'mail': '<rect x="3.5" y="5.5" width="17" height="13" rx="1.5"/><path d="M4 6.5l8 6 8-6"/>',
    'mail-send': '<rect x="3.5" y="5.5" width="12" height="10" rx="1.5"/><path d="M4 6.5l5.5 4.5 5.5-4.5"/><path d="M14 19h6.5M18 16.5l2.5 2.5-2.5 2.5"/>',
    'inbox': '<path d="M4 13.5 6.5 5.5h11l2.5 8v5A1.5 1.5 0 0 1 18.5 20h-13A1.5 1.5 0 0 1 4 18.5z"/><path d="M4 13.5h4.5l1 2h5l1-2H20"/>',
    'bell': '<path d="M6.5 16.5V11a5.5 5.5 0 0 1 11 0v5.5l1.5 1.5H5z"/><path d="M10 20.5h4"/>',
    'repeat': '<path d="M5 11V9.5A2.5 2.5 0 0 1 7.5 7H18"/><path d="M15.5 4.5 18 7l-2.5 2.5"/><path d="M19 13v1.5a2.5 2.5 0 0 1-2.5 2.5H6"/><path d="M8.5 19.5 6 17l2.5-2.5"/>',
    'tag': '<path d="M4 4.5h7.5l8.5 8.5-7 7-8.5-8.5z"/><path d="M8.2 8.7v.1"/>',
    'flag': '<path d="M5.5 20.5V4"/><path d="M5.5 4.5h11l-2.5 4 2.5 4h-11"/>',
    'clock': '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    'location': '<path d="M12 20.5s6-5.6 6-10.5a6 6 0 0 0-12 0c0 4.9 6 10.5 6 10.5z"/><circle cx="12" cy="10" r="2.2"/>',
    'notes': '<path d="M6 3.5h12v17H6z"/><path d="M9 8h6M9 12h6M9 16h3.5"/>',
    'chevron-left': '<path d="M15 6l-6 6 6 6"/>',
    'chevron-right': '<path d="M9 6l6 6-6 6"/>',
    'eye': '<path d="M3 12s3.3-6 9-6 9 6 9 6-3.3 6-9 6-9-6-9-6z"/><circle cx="12" cy="12" r="2.6"/>',
    'eye-off': '<path d="M4 4l16 16"/><path d="M10.5 6.2A9.6 9.6 0 0 1 12 6c5.7 0 9 6 9 6a15 15 0 0 1-2.6 3.3M6.6 7.7A15 15 0 0 0 3 12s3.3 6 9 6c1.5 0 2.8-.4 4-1"/>',
    'palette': '<path d="M12 3.5a8.5 8.5 0 1 0 0 17c1.2 0 1.7-.8 1.7-1.6 0-1.4-1.4-1.6-1.4-2.9 0-1 .8-1.6 1.8-1.6h2.1a3.3 3.3 0 0 0 3.3-3.3c0-4.3-3.4-7.6-7.5-7.6z"/><path d="M7.8 11.5h.1M10 8h.1M14 8h.1"/>',
    'list': '<path d="M9 6.5h11M9 12h11M9 17.5h11"/><path d="M4.5 6.5h1M4.5 12h1M4.5 17.5h1"/>',
    'star': '<path d="M12 4l2.5 5.1 5.6.8-4 4 .9 5.6-5-2.7-5 2.7.9-5.6-4-4 5.6-.8z"/>',
    'briefcase': '<rect x="3.5" y="7.5" width="17" height="12" rx="1.5"/><path d="M9 7.5V5.5h6v2"/><path d="M3.5 12.5h17"/>',
    'home': '<path d="M4 11 12 4.5l8 6.5"/><path d="M6 9.5v10h12v-10"/><path d="M10 19.5v-5h4v5"/>',
    # 0.9: Purrview — a folded newspaper: a page with a small back page on the right, a headline, three lines
    'newspaper': '<path d="M5 4.5h11a1 1 0 0 1 1 1V18a1.5 1.5 0 0 0 1.5 1.5H6.5A1.5 1.5 0 0 1 5 18z"/><path d="M17 8.5h2a.5.5 0 0 1 .5.5v9a1.5 1.5 0 0 1-3 0"/><path d="M8 8h6M8 11.5h6M8 15h3.5"/>',
    'book': '<path d="M5 4.5h10.5A2.5 2.5 0 0 1 18 7v13H7.5A2.5 2.5 0 0 1 5 17.5z"/><path d="M5 17.5A2.5 2.5 0 0 1 7.5 15H18"/>',
    'code': '<path d="M8.5 7.5 4 12l4.5 4.5M15.5 7.5 20 12l-4.5 4.5"/><path d="M13.5 5.5l-3 13"/>',
    'chart': '<path d="M4 19.5h16"/><path d="M5 15.5l4.5-5 3.5 3 6-7"/>',
    'today': '<rect x="3.5" y="5" width="17" height="15" rx="1.5"/><path d="M3.5 9.5h17"/><path d="M8 3.5v3M16 3.5v3"/><circle cx="12" cy="14.5" r="2"/>',
    'upcoming': '<rect x="3.5" y="5" width="17" height="15" rx="1.5"/><path d="M3.5 9.5h17"/><path d="M8 3.5v3M16 3.5v3"/><path d="M8 14.5h7M13 12.5l2 2-2 2"/>',
    'overdue': '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5v5.5"/><path d="M12 16.4v.1"/>',
    'sort': '<path d="M7 4.5v15M4 16.5l3 3 3-3"/><path d="M17 19.5v-15M14 7.5l3-3 3 3"/>',
    'filter': '<path d="M4 5.5h16l-6.2 7.3v5.2l-3.6 1.8v-7z"/>',
    'grip': '<path d="M9 6.5h.1M15 6.5h.1M9 12h.1M15 12h.1M9 17.5h.1M15 17.5h.1"/>',
    'undo': '<path d="M9 14.5 4.5 10 9 5.5"/><path d="M4.5 10H15a4.5 4.5 0 0 1 0 9h-3"/>',
    'outbox': '<path d="M4 13.5 6.5 5.5h11l2.5 8v5A1.5 1.5 0 0 1 18.5 20h-13A1.5 1.5 0 0 1 4 18.5z"/><path d="M12 15V8.5M9.5 11l2.5-2.5 2.5 2.5"/>',
    'file-pdf': '<path d="M6 3.5h8.5L19 8v12.5H6z"/><path d="M14 3.5V8h5"/><path d="M9 12.5h6M9 15.5h6M9 18h3.5"/>',
    'form': '<rect x="4.5" y="3.5" width="15" height="17" rx="1.5"/><path d="M8 8h8M8 12h8M8 16h4.5"/>',
    'file': '<path d="M6 3.5h8.5L19 8v12.5H6z"/><path d="M14 3.5V8h5"/>',
    'file-doc': '<path d="M6 3.5h8.5L19 8v12.5H6z"/><path d="M14 3.5V8h5"/><path d="M9 11.5h3M9 14.5h6M9 17.5h6"/>',
    'file-sheet': '<path d="M6 3.5h8.5L19 8v12.5H6z"/><path d="M14 3.5V8h5"/><path d="M8.5 11.5h8v6.5h-8zM8.5 14.75h8M12.5 11.5V18"/>',
    'file-image': '<path d="M6 3.5h8.5L19 8v12.5H6z"/><path d="M14 3.5V8h5"/><path d="m8 18 3-3.5 2 2 1.5-1.5L17 18z"/><path d="M9.5 11.5h.1"/>',
    'file-slides': '<path d="M6 3.5h8.5L19 8v12.5H6z"/><path d="M14 3.5V8h5"/><rect x="8.5" y="11.5" width="8" height="5" rx=".8"/><path d="M12.5 16.5V19"/>',
    'file-archive': '<path d="M6 3.5h8.5L19 8v12.5H6z"/><path d="M14 3.5V8h5"/><path d="M11 5v1.5M12 7.5V9M11 10v1.5M12 12.5V14"/><rect x="10.3" y="15" width="2.4" height="3" rx=".6"/>',
    'upload': '<path d="M12 15.5v-11M7.5 9 12 4.5 16.5 9"/><path d="M4.5 15v3.5A1.5 1.5 0 0 0 6 20h12a1.5 1.5 0 0 0 1.5-1.5V15"/>',
    'share': '<circle cx="17.5" cy="6" r="2.5"/><circle cx="6.5" cy="12" r="2.5"/><circle cx="17.5" cy="18" r="2.5"/><path d="m8.7 10.8 6.6-3.6M8.7 13.2l6.6 3.6"/>',
    'user': '<circle cx="12" cy="8.5" r="3.5"/><path d="M5 19.5a7 7 0 0 1 14 0"/>',
    'playbook': '<path d="M5.5 4.5h10a3 3 0 0 1 3 3v12h-10a3 3 0 0 1-3-3z"/><path d="M5.5 16.5a3 3 0 0 1 3-3h10"/><path d="M9 8h6"/>',
    'folder-closed': '<path d="M3.5 7.5A1.5 1.5 0 0 1 5 6h4l2 2h8a1.5 1.5 0 0 1 1.5 1.5v8A1.5 1.5 0 0 1 19 19H5a1.5 1.5 0 0 1-1.5-1.5z"/>',
    'folder-open': '<path d="M3.5 17.5V7.5A1.5 1.5 0 0 1 5 6h4l2 2h6.5A1.5 1.5 0 0 1 19 9.5V11"/><path d="M3.5 17.5 6 11.5h15l-2.6 6.5A1.5 1.5 0 0 1 17 19H5a1.5 1.5 0 0 1-1.5-1.5z"/>',
    'chat': '<path d="M5 5.5h14v10H10l-4 3.5v-3.5H5z"/>',
    'pin': '<path d="M9 4h6l-1 6 3 3H7l3-3z"/><path d="M12 13v7"/>',
    'rename': '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13.5 6.5l4 4"/>',
    'sparkle': '<path d="M12 4l1.6 4.4L18 10l-4.4 1.6L12 16l-1.6-4.4L6 10l4.4-1.6z"/>',
    'server': '<rect x="4" y="4" width="16" height="6.5" rx="1.5"/><rect x="4" y="13.5" width="16" height="6.5" rx="1.5"/><path d="M7.5 7.2h.1M7.5 16.7h.1M11 7.2h5.5M11 16.7h5.5"/>',
    'phone': '<rect x="7" y="2.5" width="10" height="19" rx="2"/><path d="M11 18.5h2"/>',
    'laptop': '<rect x="5" y="5" width="14" height="10" rx="1.2"/><path d="M3 18.5h18"/>',
    'devices': '<rect x="3" y="5" width="12.5" height="9" rx="1.2"/><path d="M2 17.5h11"/><rect x="16.5" y="8" width="5" height="10.5" rx="1.2"/>',
    'shield': '<path d="M12 3.5 5 6v5.5c0 4.3 3 7.6 7 9 4-1.4 7-4.7 7-9V6z"/><path d="M9 12l2.2 2.2L15.5 10"/>',
    'key': '<circle cx="8" cy="15" r="3.5"/><path d="M10.5 12.5 19 4M15.5 7.5l2.5 2.5M13.5 9.5l2 2"/>',
    'branch': '<circle cx="7" cy="5.5" r="2"/><circle cx="7" cy="18.5" r="2"/><circle cx="17" cy="8" r="2"/><path d="M7 7.5v9"/><path d="M17 10c0 4-10 2.5-10 6.5"/>',
    'merge': '<circle cx="7" cy="5.5" r="2"/><circle cx="7" cy="18.5" r="2"/><circle cx="17" cy="14" r="2"/><path d="M7 7.5v9"/><path d="M7 8.5c0 3.5 5 5.5 8 5.5"/>',
    'pull-request': '<circle cx="7" cy="5.5" r="2"/><circle cx="7" cy="18.5" r="2"/><circle cx="17" cy="18.5" r="2"/><path d="M7 7.5v9"/><path d="M17 16.5V9a2.5 2.5 0 0 0-2.5-2.5H10"/><path d="M12 4.5 10 6.5l2 2"/>',
    'skill': '<path d="M5 4.5h10.5L19 8v11.5H5z"/><path d="M8.5 9.5h7M8.5 13h7M8.5 16.5h4"/><path d="M15.5 4.5V8H19"/>',
    'plug': '<path d="M9 3.5v4M15 3.5v4"/><path d="M6.5 7.5h11V11a5.5 5.5 0 0 1-11 0z"/><path d="M12 16.5v4"/>',
    'sun': '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/>',
    'moon': '<path d="M19.5 14.5A8 8 0 0 1 9.5 4.5a8 8 0 1 0 10 10z"/>',
    'sidebar': '<rect x="3.5" y="4.5" width="17" height="15" rx="1.5"/><path d="M9.5 4.5v15"/>',
    'arrow-left': '<path d="M19 12H5"/><path d="M11 6l-6 6 6 6"/>',
    'wifi-off': '<path d="M3 3l18 18"/><path d="M8.5 16a5 5 0 0 1 6.9-.3M5 12.5a10 10 0 0 1 4.3-2.3M14.7 10.2A10 10 0 0 1 19 12.5M2 9a15 15 0 0 1 4.2-2.6M11 5.6A15 15 0 0 1 22 9"/><path d="M12 19.5v.1"/>',
    'cloud': '<path d="M7 18.5a4.5 4.5 0 0 1-.6-9 6 6 0 0 1 11.5 1.5 3.8 3.8 0 0 1-.4 7.5z"/>',
    'qr': '<rect x="4" y="4" width="6" height="6" rx="1"/><rect x="14" y="4" width="6" height="6" rx="1"/><rect x="4" y="14" width="6" height="6" rx="1"/><path d="M14 14h2.5v2.5H14zM18.5 18.5H20V20h-1.5zM14 18.5h2v1.5M18.5 14H20v2.5"/>',
    'resume': '<path d="M5.5 5v14"/><path d="M9.5 5.5v13l10-6.5z"/>',
    'video': '<rect x="3.5" y="6.5" width="12" height="11" rx="2"/><path d="M15.5 10.5 20.5 7.5v9l-5-3"/>',
    'away': '<path d="M13 4.5H6.5v15H13"/><path d="M10 12h10"/><path d="M17 8.5l3.5 3.5-3.5 3.5"/>',
    # 0.31: a telescope on its tripod
    'telescope': '<path d="M3.600 12.700 16.900 5.200 19.300 9.500 6 17Z"/><path d="M14.200 6.700 16.600 11"/><path d="M11.500 14 8 21M11.500 14 15 21M11.500 14v3.500"/>',
    'arrow-right': '<path d="M5 12h14M13 6l6 6-6 6"/>',
    'focus': '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="4.5"/><path d="M12 12h.1"/>',
    'users': '<circle cx="9" cy="8.5" r="3"/><path d="M3.5 19a5.5 5.5 0 0 1 11 0"/><path d="M15.5 6a3 3 0 0 1 0 5.5"/><path d="M17 14.2a5.5 5.5 0 0 1 3.5 4.8"/>',
    'keyboard': '<rect x="2.5" y="6" width="19" height="12" rx="1.5"/><path d="M6 9.5h.1M9.3 9.5h.1M12.6 9.5h.1M15.9 9.5h.1M18 9.5h.1M6 12.5h.1M18 12.5h.1M9 15h6"/>',
    # 0.15: Notes reader and file tools
    'highlight': '<path d="m14.5 4.5 5 5-8 8H6.5v-5z"/><path d="M4 20.5h16"/><path d="m12 7 5 5"/>',
    'rotate': '<path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3"/><path d="M19.5 4.5v4h-4"/>',
    'compress': '<path d="M9 4.5v4.5H4.5"/><path d="M15 4.5v4.5h4.5"/><path d="M9 19.5V15H4.5"/><path d="M15 19.5V15h4.5"/>',
    'tools': '<path d="M14.5 6.5a4 4 0 0 0 5 5L12 19a2.1 2.1 0 0 1-3-3z"/><path d="m4.5 4.5 5 5"/><path d="M4 8 8 4"/>',
    'signature': '<path d="M3.5 17.5c2.5-1 4-5.5 3.5-8.5-.4-2.3-2.6-1.4-2.4 1.3.3 4 3.4 7.4 6 5.7 1.6-1 1.4-3.4 2.6-3.4 1 0 .7 2.4 1.9 2.4 1 0 1.4-1.3 2.4-1.3"/><path d="M3.5 20.5h17"/>',
    'bold': '<path d="M7 5h6a3.5 3.5 0 0 1 0 7H7z"/><path d="M7 12h7a3.5 3.5 0 0 1 0 7H7z"/>',  # 0.18: LaTeX and Presentations
    'italic': '<path d="M10 5h8"/><path d="M6 19h8"/><path d="M14 5l-4 14"/>',  # 0.18: LaTeX and Presentations
    'underline': '<path d="M7 5v6a5 5 0 0 0 10 0V5"/><path d="M5 20h14"/>',  # 0.18: LaTeX and Presentations
    'align-left': '<path d="M4 6h16"/><path d="M4 10h10"/><path d="M4 14h16"/><path d="M4 18h10"/>',  # 0.18: LaTeX and Presentations
    'align-center': '<path d="M4 6h16"/><path d="M7 10h10"/><path d="M4 14h16"/><path d="M7 18h10"/>',  # 0.18: LaTeX and Presentations
    'align-right': '<path d="M4 6h16"/><path d="M10 10h10"/><path d="M4 14h16"/><path d="M10 18h10"/>',  # 0.18: LaTeX and Presentations
    'sigma': '<path d="M17 5H7l6 7-6 7h10"/>',  # 0.18: LaTeX and Presentations
    'table': '<rect x="3.5" y="5" width="17" height="14" rx="1.5"/><path d="M3.5 10h17"/><path d="M3.5 14.5h17"/><path d="M9.5 5v14"/><path d="M15 5v14"/>',  # 0.18: LaTeX and Presentations
    'play': '<path d="M7 5v14l12-7z"/>',  # 0.18: LaTeX and Presentations
    'text': '<path d="M5 6V5h14v1"/><path d="M12 5v14"/><path d="M9 19h6"/>',  # 0.18: LaTeX and Presentations
    'shape': '<rect x="3.5" y="10" width="9" height="9" rx="1"/><circle cx="15.5" cy="8.5" r="5"/>',  # 0.18: LaTeX and Presentations
    'front': '<rect x="8" y="8" width="11" height="11" rx="1.5"/><path d="M5 15V6a1 1 0 0 1 1-1h9"/>',  # 0.18: LaTeX and Presentations
    'back-layer': '<rect x="5" y="5" width="11" height="11" rx="1.5"/><path d="M19 9v9a1 1 0 0 1-1 1H9"/>',  # 0.18: LaTeX and Presentations
    'numbered': '<path d="M10 6h10"/><path d="M10 12h10"/><path d="M10 18h10"/><path d="M4 5h1.5v4"/><path d="M4 14.5c.5-1 2.5-1 2.5.3 0 1-2.5 2-2.5 3.2h2.6"/>',  # 0.18: LaTeX and Presentations
    'comment': '<path d="M8 6l-4 6 4 6"/><path d="M16 6l4 6-4 6"/><path d="M13.5 5l-3 14"/>',  # 0.18: LaTeX and Presentations
    'redo': '<path d="M19 8H10a5 5 0 0 0 0 10h5"/><path d="M15 4l4 4-4 4"/>',  # 0.18: LaTeX and Presentations
    'zoom-in': '<circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.3-4.3"/><path d="M11 8v6M8 11h6"/>',  # 0.18: LaTeX and Presentations
    'zoom-out': '<circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.3-4.3"/><path d="M8 11h6"/>',  # 0.18: LaTeX and Presentations
    'fit': '<path d="M4 9V4h5"/><path d="M20 9V4h-5"/><path d="M4 15v5h5"/><path d="M20 15v5h-5"/>',  # 0.18: LaTeX and Presentations
    'slides': '<rect x="3.5" y="4.5" width="17" height="11.5" rx="1.5"/><path d="M12 16v3.5"/><path d="M8 19.5h8"/>',  # 0.18: LaTeX and Presentations
    # 0.21: the Poster page and its abstract editor
    'poster': '<rect x="5.5" y="3" width="13" height="18" rx="1.5"/><path d="M8.5 7h7"/><path d="M8.5 10.5h2.5M8.5 13.5h2.5M8.5 16.5h2.5"/><rect x="13.5" y="10.5" width="2" height="6" rx=".5"/>',
    'strike': '<path d="M5 12h14"/><path d="M16 7.6c-.6-1.5-2-2.6-4-2.6-2.4 0-4 1.3-4 3.1 0 .7.2 1.3.7 1.9"/><path d="M8 16.4c.6 1.5 2 2.6 4 2.6 2.4 0 4-1.3 4-3.2 0-.3 0-.6-.1-.8"/>',
    'subscript': '<path d="M5 7l7 9M12 7l-7 9"/><path d="M15.5 15.6a1.8 1.8 0 0 1 3.5.5c0 1.6-3.5 2.3-3.5 3.9H19"/>',
    'superscript': '<path d="M5 9l7 9M12 9l-7 9"/><path d="M15.5 5.6a1.8 1.8 0 0 1 3.5.5c0 1.6-3.5 2.3-3.5 3.9H19"/>',
    'align-justify': '<path d="M4 6h16M4 10h16M4 14h16M4 18h16"/>',
    'indent': '<path d="M4 6h16M11 10h9M11 14h9M4 18h16"/><path d="M4.5 9.5l3 2.5-3 2.5"/>',
    'outdent': '<path d="M4 6h16M11 10h9M11 14h9M4 18h16"/><path d="M7.5 9.5l-3 2.5 3 2.5"/>',
    'line-spacing': '<path d="M11 6h9M11 12h9M11 18h9"/><path d="M5.5 5v14"/><path d="M3.5 7l2-2 2 2M3.5 17l2 2 2-2"/>',
    'clear-format': '<path d="M7 5h11"/><path d="M12.5 5l-3 14"/><path d="M15 15l5 5M20 15l-5 5"/>',
    'page-break': '<path d="M6 3.5v5h12v-5"/><path d="M6 20.5v-5h12v5"/><path d="M3.5 12h2M8 12h2M12.5 12h2M17 12h3.5"/>',
    'omega': '<path d="M5 19h4.5v-2.3a6.3 6.3 0 1 1 5 0V19H19"/>',
    'print': '<path d="M7 8V4h10v4"/><rect x="4" y="8" width="16" height="8" rx="1.5"/><path d="M7 14h10v6H7z"/>',
    'wrap-left': '<rect x="4" y="7.5" width="7" height="7" rx="1"/><path d="M14 8h6M14 11h6M14 14h6M4 18.5h16M4 4h16"/>',
    'wrap-right': '<rect x="13" y="7.5" width="7" height="7" rx="1"/><path d="M4 8h6M4 11h6M4 14h6M4 18.5h16M4 4h16"/>',
    'wrap-none': '<rect x="8.5" y="8" width="7" height="6.5" rx="1"/><path d="M4 4.5h16M4 18.5h16"/>',
    'template': '<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M4 9.5h16M9.5 9.5V20"/>',
    'arrow-up': '<path d="M12 19V5"/><path d="M6.5 10.5L12 5l5.5 5.5"/>',
    'arrow-down': '<path d="M12 5v14"/><path d="M6.5 13.5L12 19l5.5-5.5"/>',
    'tex': '<path d="M4 7h7"/><path d="M7.5 7v10"/><path d="M12 12h5"/><path d="M12 12v6h5"/><path d="M12 15h4"/><path d="M15 6l5 5M20 6l-5 5"/>',  # 0.18: LaTeX and Presentations
    'image': '<rect x="3.5" y="5" width="17" height="14" rx="1.5"/><circle cx="9" cy="10" r="1.6"/><path d="M20.5 16l-5-5-8.5 8"/>',  # 0.18: LaTeX and Presentations
    'gif': '<rect x="3.5" y="6" width="17" height="12" rx="1.5"/><path d="M10 10H8a1 1 0 0 0-1 1v2a1 1 0 0 0 1 1h2v-2H9"/><path d="M12.5 10v4"/><path d="M15 14v-4h2.5M15 12h2"/>',  # 0.18: LaTeX and Presentations
    'logs': '<path d="M5 6h14"/><path d="M5 10h14"/><path d="M5 14h9"/><path d="M5 18h6"/>',  # 0.18: LaTeX and Presentations
    'save': '<path d="M5 4.5h11l3.5 3.5V19a.5.5 0 0 1-.5.5H5a.5.5 0 0 1-.5-.5V5a.5.5 0 0 1 .5-.5z"/><path d="M8 4.5v5h7v-5"/><rect x="7.5" y="13" width="9" height="6.5"/>',  # 0.18: LaTeX and Presentations
    # 0.22: the design studio of the Presentations and Poster pages (Scientific Graphics, layers, paths, pictures)
    'atom': '<circle cx="12" cy="12" r="1.7"/><ellipse cx="12" cy="12" rx="9" ry="3.6"/><ellipse cx="12" cy="12" rx="9" ry="3.6" transform="rotate(60 12 12)"/><ellipse cx="12" cy="12" rx="9" ry="3.6" transform="rotate(120 12 12)"/>',
    'library': '<rect x="3.5" y="3.5" width="7" height="7" rx="1.2"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.2"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.2"/><path d="M17 14v6M14 17h6"/>',
    'group': '<rect x="3.5" y="3.5" width="17" height="17" rx="1.5" stroke-dasharray="2.5 3"/><rect x="7" y="7" width="6" height="6" rx="1"/><rect x="11" y="11" width="6" height="6" rx="1"/>',
    'ungroup': '<rect x="4" y="4" width="7" height="7" rx="1"/><rect x="13" y="13" width="7" height="7" rx="1"/><path d="M14 6h5v5M10 18H5v-5" stroke-dasharray="2 2.6"/>',
    'layers': '<path d="M12 4 3.5 8.5 12 13l8.5-4.5z"/><path d="M3.5 12.5 12 17l8.5-4.5"/><path d="M3.5 16.5 12 21l8.5-4.5"/>',
    'crop': '<path d="M7 3v14h14"/><path d="M3 7h14v14"/>',
    'pen': '<path d="M4 20c2.5-7 4.5-11 8-14l6 6c-3 3.5-7 5.5-14 8z"/><path d="M4 20l6.5-6.5"/><circle cx="11.5" cy="12.5" r="1.3"/>',
    'nodes': '<path d="M5 18C8 6 16 6 19 18"/><rect x="3.2" y="16.2" width="3.6" height="3.6" rx=".6"/><rect x="17.2" y="16.2" width="3.6" height="3.6" rx=".6"/><rect x="10.2" y="7.2" width="3.6" height="3.6" rx=".6"/>',
    'flip-h': '<path d="M12 3.5v17" stroke-dasharray="2.2 2.6"/><path d="M9 7 4 12l5 5z"/><path d="M15 7l5 5-5 5z"/>',
    'flip-v': '<path d="M3.5 12h17" stroke-dasharray="2.2 2.6"/><path d="M7 9l5-5 5 5z"/><path d="M7 15l5 5 5-5z"/>',
    'lock': '<rect x="5.5" y="10.5" width="13" height="9.5" rx="1.5"/><path d="M8.5 10.5V8a3.5 3.5 0 0 1 7 0v2.5"/>',
    'unlock': '<rect x="5.5" y="10.5" width="13" height="9.5" rx="1.5"/><path d="M8.5 10.5V8a3.5 3.5 0 0 1 6.700-1.400"/>',
    'forward': '<rect x="4" y="9" width="11" height="11" rx="1.2"/><path d="M9 6V4.5h10.5V15H18"/><path d="M12 12.5 9.5 15M12 12.5l2.5 2.5" transform="translate(-2.5 1)"/>',
    'backward': '<rect x="9" y="4" width="11" height="11" rx="1.2"/><path d="M6 9H4.5v10.5H15V18"/>',
    'distribute': '<path d="M4 4v16M20 4v16"/><rect x="8" y="7" width="3" height="10" rx=".8"/><rect x="13" y="9" width="3" height="6" rx=".8"/>',
    'font': '<path d="M5 19 11 5h2l6 14"/><path d="M7.6 14h8.800"/>',
    'filters': '<circle cx="9" cy="9.5" r="5.5"/><circle cx="15" cy="9.5" r="5.5"/><circle cx="12" cy="14.5" r="5.5"/>',
    'prompt-magic': '<path d="M5 6h9M5 10h6M5 14h4"/><path d="M14.5 20.5 20 15l-2-2-5.5 5.5v2z"/><path d="M17 4.5v3M15.5 6h3"/>',
    # 0.25: the CAD page
    'cube': '<path d="M12 3 4 7.5v9L12 21l8-4.5v-9z"/><path d="M4 7.5 12 12l8-4.5"/><path d="M12 12v9"/>',
    'extrude': '<path d="M4 17.5h10l6-3.5H10z"/><path d="M4 17.5V9l6-3.5h10V14"/><path d="M14 17.5V9H4"/><path d="M14 9l6-3.5"/>',
    'revolve': '<ellipse cx="12" cy="17" rx="7" ry="2.5"/><path d="M5 17V8.5M19 17V8.5"/><ellipse cx="12" cy="8.5" rx="7" ry="2.5"/><path d="M12 3v18" stroke-dasharray="2 2"/>',
    'hole': '<path d="M3.5 9.5 12 5l8.5 4.5L12 14z"/><ellipse cx="12" cy="9.5" rx="2.6" ry="1.4"/><path d="M3.5 9.5v5L12 19l8.5-4.5v-5"/><path d="M12 14v5"/>',
    'fillet': '<path d="M4 20V10a6 6 0 0 1 6-6h10"/><path d="M4 20h16V4" opacity=".45"/>',
    'chamfer': '<path d="M4 20V10l6-6h10"/><path d="M4 20h16V4" opacity=".45"/>',
    'shell': '<path d="M3.5 8 12 4l8.5 4v8.5L12 20.5 3.5 16.5z"/><path d="M7 9.5 12 7l5 2.5v5.5L12 17.5 7 15z"/>',
    'box': '<path d="M4 8.5 9 5h11v10.5L15 19H4z"/><path d="M4 8.5h11V19M15 8.5 20 5"/>',
    'cylinder': '<ellipse cx="12" cy="6" rx="7" ry="2.5"/><path d="M5 6v12c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5V6"/>',
    'sphere': '<circle cx="12" cy="12" r="8"/><ellipse cx="12" cy="12" rx="8" ry="3"/>',
    'pattern': '<rect x="3.5" y="3.5" width="6" height="6" rx="1"/><rect x="14.5" y="3.5" width="6" height="6" rx="1"/><rect x="3.5" y="14.5" width="6" height="6" rx="1"/><rect x="14.5" y="14.5" width="6" height="6" rx="1"/>',
    'pattern-circle': '<circle cx="12" cy="12" r="7.5" stroke-dasharray="2 2.5"/><circle cx="12" cy="4.5" r="1.8"/><circle cx="18.5" cy="15.8" r="1.8"/><circle cx="5.5" cy="15.8" r="1.8"/>',
    'mirror': '<path d="M12 3v18" stroke-dasharray="2 2"/><path d="M9 6 3.5 17H9z"/><path d="M15 6l5.5 11H15z"/>',
    'move': '<path d="M12 3v18M3 12h18"/><path d="m9 6 3-3 3 3M9 18l3 3 3-3M6 9l-3 3 3 3M18 9l3 3-3 3"/>',
    'combine': '<circle cx="9" cy="12" r="5.5"/><circle cx="15" cy="12" r="5.5"/>',
    'loft': '<rect x="7" y="3.5" width="10" height="4" rx="1"/><ellipse cx="12" cy="18" rx="7" ry="2.5"/><path d="M7 7.5 5 18M17 7.5l2 10.5"/>',
    'measure': '<path d="M3.5 15.5 15.5 3.5l5 5-12 12z"/><path d="M7 12l2 2M10 9l2 2M13 6l2 2"/>',
    'section': '<path d="M12 3 4 7.5v9L12 21l8-4.5v-9z"/><path d="M2.5 13.5 21.5 9" /><path d="M4 12.8 12 16.5l8-4.5"/>',
    'sketch-line': '<path d="M5 19 19 5"/><circle cx="5" cy="19" r="1.6"/><circle cx="19" cy="5" r="1.6"/>',
    'sketch-rect': '<rect x="4" y="6" width="16" height="12" rx="0.5"/><circle cx="4" cy="18" r="1.4"/><circle cx="20" cy="6" r="1.4"/>',
    'sketch-circle': '<circle cx="12" cy="12" r="7.5"/><path d="M12 12h7.5"/><circle cx="12" cy="12" r="1.2"/>',
    'sketch-arc': '<path d="M5 18a9 9 0 0 1 14-9"/><circle cx="5" cy="18" r="1.5"/><circle cx="19" cy="9" r="1.5"/>',
    'sketch-point': '<circle cx="12" cy="12" r="2.2"/><path d="M12 4v3M12 17v3M4 12h3M17 12h3"/>',
    'sketch-slot': '<rect x="3.5" y="8" width="17" height="8" rx="4"/>',
    'sketch-polygon': '<path d="M12 3.5 20 9.3 17 19H7L4 9.3z"/>',
    'dimension': '<path d="M4 9v10M20 9v10"/><path d="M4 14h16"/><path d="m7 11.5-3 2.5 3 2.5M17 11.5l3 2.5-3 2.5"/><path d="M9 6h6"/>',
    'constraint': '<path d="M9 7a5 5 0 0 1 0 10"/><path d="M15 7a5 5 0 0 0 0 10"/><path d="M4 12h16"/>',
    'construction': '<path d="M4 20 20 4" stroke-dasharray="3 2.5"/>',
    'view-iso': '<path d="M12 3 4 7.5v9L12 21l8-4.5v-9z"/><path d="M4 7.5 12 12l8-4.5"/><path d="M12 12v9"/><circle cx="12" cy="12" r="1.2"/>',
    # ---- 0.32: the picture editor (raster and vector tools)
    'brush': '<path d="M20 4c-3.500 1.500-7.500 5.500-9.500 8.500l1.500 1.500C15 12 18.500 8 20 4z"/><path d="M10.500 12.500c-2 0-3.500 1.500-3.500 3.500 0 1.500-1 2.500-3 3 3 1.500 7.500.5 8-3"/>',
    'pencil': '<path d="M15.500 4.500l4 4L9 19l-5 1 1-5z"/><path d="M13 7l4 4"/>',
    'airbrush': '<path d="M9 9h8l3 3-3 3H9z"/><path d="M9 12H5"/><path d="M12 15v4"/><path d="M4 7v.1M6 5v.1M3 10v.1"/>',
    'bucket': '<path d="M5 11l7-7 7 7-7 7z"/><path d="M5 11h14"/><path d="M19.500 15.500c.8 1.200 1.200 2 1.200 2.700a1.200 1.200 0 0 1-2.400 0c0-.7.4-1.500 1.200-2.700z"/>',
    'gradient': '<rect x="3.5" y="3.5" width="17" height="17" rx="1.5"/><path d="M8 3.500v17M12 3.500v17" stroke-dasharray="1.500 2"/><path d="M16 3.500v17" stroke-dasharray=".5 3"/>',
    'eyedropper': '<path d="M14 6l4 4"/><path d="M16.500 3.500a2.100 2.100 0 0 1 3 3l-2 2-3-3z"/><path d="M15 9l-8 8-3 1 1-3 8-8"/>',
    'wand': '<path d="M4 20 15 9"/><path d="M13.500 7.500l3 3"/><path d="M17 3v2M20 6h-2M19.500 3.500l-1.500 1.500M14 3.500l1 1"/>',
    'select-rect': '<rect x="4" y="5" width="16" height="14" rx="1" stroke-dasharray="3 2.500"/>',
    'select-ellipse': '<ellipse cx="12" cy="12" rx="8.500" ry="6.500" stroke-dasharray="3 2.500"/>',
    'clone': '<rect x="9" y="3.500" width="6" height="5" rx="1"/><path d="M12 8.500v4"/><path d="M6 12.500h12v3H6z"/><path d="M5 20h14"/>',
    'heal': '<rect x="3" y="9" width="18" height="6" rx="3" transform="rotate(-45 12 12)"/><path d="M10.500 10.500v.1M13.500 13.500v.1M13.500 10.500v.1M10.500 13.500v.1"/>',
    'smudge': '<path d="M9 21v-5.500l-2-2V8a1.500 1.500 0 0 1 3 0v3"/><path d="M10 11V5.500a1.500 1.500 0 0 1 3 0V11M13 11V7a1.500 1.500 0 0 1 3 0v4"/><path d="M16 11V9a1.500 1.500 0 0 1 3 0v4.500L16.500 21"/>',
    'droplet': '<path d="M12 3.500c3.500 4.500 5.500 7.500 5.500 10.500a5.500 5.500 0 0 1-11 0c0-3 2-6 5.500-10.500z"/>',
    'dodge': '<circle cx="12" cy="12" r="4"/><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.600 5.600l1.400 1.400M17 17l1.400 1.400M5.600 18.400 7 17M17 7l1.400-1.400"/><path d="M12 8v8" />',
    'star-shape': '<path d="M12 3.500l2.600 5.300 5.900.9-4.300 4.100 1 5.800L12 16.900l-5.200 2.700 1-5.800L3.500 9.700l5.900-.9z"/>',
    'bezier': '<path d="M5 18C7 9 17 15 19 6"/><rect x="3" y="16" width="4" height="4" rx=".5"/><rect x="17" y="4" width="4" height="4" rx=".5"/><path d="M5 18 11 9" stroke-dasharray="1.500 2"/>',
    'adjust': '<circle cx="12" cy="12" r="8.500"/><path d="M12 3.500v17"/><path d="M12 7.500h3.500M12 11.500h5M12 15.500h4"/>',
    'canvas-size': '<rect x="6" y="6" width="12" height="12" rx="1"/><path d="M3 9V3h6M21 15v6h-6"/>',
    # ---- 0.32.1: the menus of the picture editor
    'dot': '<circle cx="12" cy="12" r="2.500"/>',
    'align-top': '<path d="M4 4h16"/><rect x="6" y="7" width="4" height="12" rx="1"/><rect x="14" y="7" width="4" height="7" rx="1"/>',
    'align-middle': '<path d="M4 12h16"/><rect x="6" y="5" width="4" height="14" rx="1"/><rect x="14" y="8" width="4" height="8" rx="1"/>',
    'align-bottom': '<path d="M4 20h16"/><rect x="6" y="5" width="4" height="12" rx="1"/><rect x="14" y="10" width="4" height="7" rx="1"/>',
    'grid': '<rect x="3.500" y="3.500" width="17" height="17" rx="1.500"/><path d="M9.200 3.500v17M14.800 3.500v17M3.500 9.200h17M3.500 14.800h17"/>',
    'magnet': '<path d="M6 4v8a6 6 0 0 0 12 0V4"/><path d="M6 8h4M14 8h4"/><path d="M10 4v8a2 2 0 0 0 4 0V4"/>',
    'paste': '<rect x="5" y="4.500" width="14" height="16" rx="1.500"/><rect x="9" y="3" width="6" height="3" rx="1"/><path d="M9 11h6M9 15h4"/>',
    'ruler': '<rect x="2.500" y="8" width="19" height="8" rx="1"/><path d="M6 8v3M9.500 8v2M13 8v3M16.500 8v2M20 8v3"/>',
    'scissors': '<circle cx="6" cy="7" r="2.500"/><circle cx="6" cy="17" r="2.500"/><path d="M8 8.500 20 17M8 15.500 20 7"/>',
    'calligraphy': '<path d="M14.500 4.500l5 5L10 19l-6 1 1-6z"/><path d="M4 20l6-6"/><path d="M12.500 6.500l5 5"/>',
    'spiral': '<path d="M12 12a1.500 1.500 0 1 1 1.500 1.500 3 3 0 0 1-3-3 4.500 4.500 0 0 1 4.500-4.500 6 6 0 0 1 6 6 7.500 7.500 0 0 1-7.500 7.500A9 9 0 0 1 4.500 10.500"/>',
    'spray': '<rect x="4" y="9" width="7" height="12" rx="1.500"/><path d="M5.500 9V6.500h4V9M9.500 6.500H12"/><path d="M15 5v.1M18 4v.1M17 8v.1M20 7v.1M15 10v.1M19 11v.1"/>',
    'warp': '<path d="M4 7c4-3 6 3 10 0s4-3 6-1"/><path d="M4 12c4-3 6 3 10 0s4-3 6-1"/><path d="M4 17c4-3 6 3 10 0s4-3 6-1"/>',
}

_cache = {}
_registered = []          # (widget, name, colour token) to recolour on theme changes


def svg(name: str, color: str) -> str:
    return _SVG.format(c=color, d=ICONS.get(name, ICONS['more']))


def icon(name: str, color: str | None = None):
    """QIcon for ``name`` in ``color`` (default: the theme text colour), with a muted disabled state."""
    from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
    from PySide6.QtGui import QIcon, QImage, QPainter, QPixmap
    from PySide6.QtSvg import QSvgRenderer
    from . import theme
    t = theme.tokens()
    color = color or str(t.get('text', '#2A2723'))
    key = (name, color, str(t.get('subtle', '#9A948A')))
    if key in _cache:
        return _cache[key]

    def pix(col, size):
        image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        renderer = QSvgRenderer(QByteArray(svg(name, col).encode('utf8')))
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        renderer.render(painter, QRectF(0, 0, size, size))
        painter.end()
        return QPixmap.fromImage(image)
    ic = QIcon()
    for size in (16, 20, 24, 32, 48):
        ic.addPixmap(pix(color, size), QIcon.Mode.Normal)
        ic.addPixmap(pix(key[2], size), QIcon.Mode.Disabled)
    _cache[key] = ic
    return ic


def icon_file(name: str, color: str) -> str:
    """Path of an SVG file of a line icon in ``color`` (for style sheets, e.g. the tab close button)."""
    import hashlib
    import tempfile
    from pathlib import Path
    folder = Path(tempfile.gettempdir()) / 'agent-hub-icons'
    folder.mkdir(parents=True, exist_ok=True)
    text = svg(name, color)
    path = folder / f"{name}-{hashlib.sha1(text.encode()).hexdigest()[:10]}.svg"
    if not path.exists():
        path.write_text(text, encoding='utf8')
    return path.as_posix()


def pixmap(name: str, size: int = 16, color_token: str | None = None):
    """QPixmap of a line icon in a theme colour (for labels), sharp at the screen's scaling."""
    from PySide6.QtGui import QGuiApplication
    from . import theme
    color = theme.tokens().get(color_token) if color_token else None
    app = QGuiApplication.instance()
    ratio = app.devicePixelRatio() if app else 1.0
    pm = icon(name, color).pixmap(size, size) if ratio <= 1 else icon(name, color).pixmap(int(size * ratio))
    pm.setDevicePixelRatio(max(1.0, ratio))
    return pm


def set_icon(widget, name: str, color_token: str | None = None):
    """Give a button a themed icon that follows later theme changes (see ``refresh``)."""
    from . import theme
    try:
        color = theme.tokens().get(color_token) if color_token else None
        widget.setIcon(icon(name, color))
        widget.setProperty('hubIconName', name)
    except RuntimeError:
        return widget
    _registered.append((widget, name, color_token))
    return widget


def refresh():
    """Recolour every registered icon after a theme change (deleted widgets are dropped)."""
    _cache.clear()
    alive = []
    for widget, _name, token in _registered:
        try:
            name = widget.property('hubIconName') or _name
            from . import theme
            widget.setIcon(icon(name, theme.tokens().get(token) if token else None))
            alive.append((widget, name, token))
        except RuntimeError:
            continue
    _registered[:] = alive
