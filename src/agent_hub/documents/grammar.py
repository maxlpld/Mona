"""0.31.6: spelling and grammar of LaTeX text, underlined in the LaTeX editor.

The LaTeX is turned into plain text first — commands, labels, references, maths and comments taken out, the words of
``\\section{…}``, ``\\caption{…}``, ``\\emph{…}`` and the like kept — with each character of the plain text knowing
where it came from, so a mistake found in the plain text is underlined at the right place of the .tex. The plain
text is checked by a grammar server speaking the usual ``/v2/check`` protocol: the public one by default, or your
own (Settings › LaTeX › Spelling and grammar)."""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_SERVER = 'https://api.languagetool.org'
MAX_CHARS = 18_000
LOCAL_SERVER = 'http://127.0.0.1:8081'         # 0.33: LanguageTool's own default port, when it runs on this computer
_local_seen: list = [0.0, '']


def local_server(timeout: float = 0.4) -> str:
    """The address of a LanguageTool server running on this computer, or '' (checked at most once a minute)."""
    import time
    if time.monotonic() - _local_seen[0] < 60:
        return _local_seen[1]
    found = ''
    try:
        with urllib.request.urlopen(LOCAL_SERVER + '/v2/languages', timeout=timeout) as r:
            if r.status == 200:
                found = LOCAL_SERVER
    except Exception:
        found = ''
    _local_seen[:] = [time.monotonic(), found]
    return found

# Commands dropped with their arguments; those in PLACEHOLDER leave a word-like stand-in so the sentence still reads
DROP = {
    'label', 'ref', 'eqref', 'autoref', 'cref', 'Cref', 'pageref', 'nameref', 'cite', 'citep', 'citet', 'citeauthor',
    'citeyear', 'parencite', 'textcite', 'autocite', 'footcite', 'nocite', 'includegraphics', 'usepackage',
    'documentclass', 'input', 'include', 'bibliography', 'bibliographystyle', 'addbibresource', 'newcommand',
    'renewcommand', 'providecommand', 'newenvironment', 'renewenvironment', 'def', 'setlength', 'addtolength',
    'setcounter', 'vspace', 'hspace', 'url', 'hypersetup', 'graphicspath', 'pagestyle', 'thispagestyle', 'newpage',
    'clearpage', 'cleardoublepage', 'maketitle', 'tableofcontents', 'listoffigures', 'listoftables', 'centering',
    'raggedright', 'raggedleft', 'noindent', 'small', 'footnotesize', 'scriptsize', 'tiny', 'large', 'Large', 'LARGE',
    'huge', 'Huge', 'normalsize', 'bfseries', 'itshape', 'ttfamily', 'rmfamily', 'sffamily', 'color', 'definecolor',
    'SI', 'si', 'num', 'qty', 'unit', 'ang', 'SIrange', 'numrange', 'subfloat', 'linewidth', 'textwidth',
    'printbibliography', 'appendix', 'item', 'bibitem', 'lstinputlisting', 'inputminted', 'resizebox', 'scalebox',
    'rule', 'hline', 'toprule', 'midrule', 'bottomrule', 'cline', 'multicolumn', 'multirow', 'newline', 'linebreak',
    'pagebreak', 'smallskip', 'medskip', 'bigskip', 'vfill', 'hfill', 'quad', 'qquad', 'fill', 'today', 'and',
    'affil', 'email', 'thanks', 'keywords', 'acronym', 'gls', 'Gls', 'glspl', 'ac', 'acp',
}
PLACEHOLDER = {'ref': '1', 'eqref': '(1)', 'autoref': 'Figure 1', 'cref': 'Figure 1', 'Cref': 'Figure 1',
               'pageref': '1', 'nameref': 'Section', 'cite': '[1]', 'citep': '[1]', 'citet': 'Smith', 'parencite': '[1]',
               'textcite': 'Smith', 'autocite': '[1]', 'footcite': '', 'SI': '5 units', 'si': 'units', 'num': '5',
               'qty': '5 units', 'unit': 'units', 'ang': '5 degrees', 'SIrange': '5 to 6 units', 'numrange': '5 to 6',
               'today': 'today', 'gls': 'term', 'Gls': 'Term', 'glspl': 'terms', 'ac': 'term', 'acp': 'terms',
               'and': 'and', 'url': 'the address'}
# Of a command, keep the text of its last argument only (href{url}{text})
LAST_ARG = {'href', 'textcolor', 'colorbox', 'hyperref', 'texorpdfstring', 'foreignlanguage'}
SKIP_ENVS = {'equation', 'equation*', 'align', 'align*', 'alignat', 'alignat*', 'gather', 'gather*', 'multline',
             'multline*', 'eqnarray', 'eqnarray*', 'displaymath', 'math', 'flalign', 'flalign*', 'split', 'tikzpicture',
             'verbatim', 'verbatim*', 'lstlisting', 'minted', 'tabular', 'tabular*', 'tabularx', 'longtable', 'array',
             'comment', 'filecontents', 'pgfpicture', 'axis', 'circuitikz', 'thebibliography', 'Verbatim', 'alltt'}
IGNORED_RULES = {'WHITESPACE_RULE', 'CONSECUTIVE_SPACES', 'COMMA_PARENTHESIS_WHITESPACE', 'UPPERCASE_SENTENCE_START',
                 'EN_QUOTES', 'DASH_RULE', 'PUNCTUATION_PARAGRAPH_END', 'FRENCH_WHITESPACE', 'DOUBLE_PUNCTUATION',
                 'SENTENCE_WHITESPACE', 'ARROWS', 'TYPOGRAFISCHE_ANFUEHRUNGSZEICHEN'}

_NAME = re.compile(r'[A-Za-z@]+\*?')


def plain(tex: str) -> tuple[str, list[int]]:
    """The text a reader sees, and for each of its characters the offset in ``tex`` it comes from."""
    out: list[str] = []
    where: list[int] = []
    n = len(tex)

    def emit(text: str, at: int) -> None:
        for ch in text:
            out.append(ch)
            where.append(at)

    def skip_group(i: int, open_: str, close: str) -> int:
        """``i`` at ``open_``: the index after the matching ``close``."""
        depth = 0
        while i < n:
            c = tex[i]
            if c == '\\':
                i += 2
                continue
            if c == open_:
                depth += 1
            elif c == close:
                depth -= 1
                if depth == 0:
                    return i + 1
            i += 1
        return n

    def skip_args(i: int, keep_last: bool = False) -> tuple[int, tuple[int, int] | None]:
        """After a command: skip its [options] and {arguments}; with ``keep_last`` the span of the last {…}."""
        last = None
        while i < n:
            j = i
            while j < n and tex[j] in ' \t' and j - i < 2:
                j += 1
            if j < n and tex[j] == '[':
                i = skip_group(j, '[', ']')
            elif j < n and tex[j] == '{':
                end = skip_group(j, '{', '}')
                last = (j + 1, end - 1)
                i = end
            else:
                break
        return i, (last if keep_last else None)

    def walk(i: int, stop: int) -> None:
        while i < stop:
            c = tex[i]
            if c == '%':
                while i < stop and tex[i] != '\n':
                    i += 1
                continue
            if c == '\\':
                if i + 1 >= stop:
                    return
                nxt = tex[i + 1]
                m = _NAME.match(tex, i + 1)
                if not m:
                    if nxt in '%&_#$':
                        emit(nxt, i)
                    elif nxt == '\\':
                        emit('\n', i)
                    elif nxt in ',;: ':
                        emit(' ', i)
                    elif nxt == '[':                               # display maths: left out
                        end = tex.find('\\]', i + 2)
                        i = n if end < 0 else end + 2
                        continue
                    elif nxt == '(':                               # inline maths: a stand-in
                        end = tex.find('\\)', i + 2)
                        emit('X', i)
                        i = n if end < 0 else end + 2
                        continue
                    i += 2
                    continue
                name = m.group(0).rstrip('*')
                after = m.end()
                if name == 'begin':
                    em = re.match(r'\s*\{([^}]*)\}', tex[after:])
                    env = em.group(1).strip() if em else ''
                    if env in SKIP_ENVS:
                        end = tex.find('\\end{' + env + '}', after)
                        i = n if end < 0 else end + len('\\end{' + env + '}')
                        continue
                    i, _ = skip_args(after)
                    continue
                if name == 'end':
                    i, _ = skip_args(after)
                    continue
                if name in LAST_ARG:
                    j, span = skip_args(after, keep_last=True)
                    if span:
                        walk(span[0], span[1])
                    i = j
                    continue
                if name in DROP:
                    j, _ = skip_args(after)
                    stand_in = PLACEHOLDER.get(name)
                    if stand_in:
                        emit(stand_in, i)
                    i = j
                    continue
                # any other command (\emph, \textbf, \section, \caption, \footnote …): its name goes, its words stay
                j = after
                while j < stop and tex[j] == '[':                 # but not its options
                    j = skip_group(j, '[', ']')
                i = j
                continue
            if c == '$':
                if tex.startswith('$$', i):
                    end = tex.find('$$', i + 2)
                    i = n if end < 0 else end + 2
                    continue
                end = i + 1
                while end < n and (tex[end] != '$' or tex[end - 1] == '\\'):
                    end += 1
                emit('X', i)
                i = end + 1
                continue
            if c in '{}':
                i += 1
                continue
            if c == '~':
                emit(' ', i)
                i += 1
                continue
            if tex.startswith('---', i):
                emit('—', i)
                i += 3
                continue
            if tex.startswith('--', i):
                emit('–', i)
                i += 2
                continue
            if tex.startswith('``', i) or tex.startswith("''", i):
                emit('"', i)
                i += 2
                continue
            emit(c, i)
            i += 1

    walk(0, n)
    return ''.join(out), where


def kind_of(match: dict) -> str:
    issue = ((match.get('rule') or {}).get('issueType') or '').lower()
    cat = (((match.get('rule') or {}).get('category') or {}).get('id') or '').upper()
    if issue == 'misspelling' or cat == 'TYPOS':
        return 'spelling'
    if issue in ('grammar',) or cat in ('GRAMMAR', 'CONFUSED_WORDS', 'AGREEMENT'):
        return 'grammar'
    return 'style'


def map_matches(tex: str, text: str, where: list[int], matches: list[dict]) -> list[dict]:
    out = []
    for m in matches:
        rule = (m.get('rule') or {}).get('id') or ''
        if rule in IGNORED_RULES:
            continue
        o, ln = int(m.get('offset', 0)), int(m.get('length', 0))
        if ln <= 0 or o < 0 or o + ln > len(where):
            continue
        piece = text[o:o + ln]
        if piece.strip() in ('X', '1', '[1]', '(1)'):              # a stand-in of ours, not the user's words
            continue
        start, end = where[o], where[o + ln - 1] + 1
        if tex[start:start + 1] in ('\\', '$'):
            continue
        out.append({'offset': start, 'length': end - start, 'message': m.get('message') or '',
                    'short': m.get('shortMessage') or '', 'rule': rule, 'kind': kind_of(m),
                    'replacements': [r.get('value', '') for r in (m.get('replacements') or [])[:6]]})
    return out


def check(tex: str, language: str = 'auto', server: str = DEFAULT_SERVER, *, mother: str = '',
          opener=None) -> dict:
    """The mistakes of ``tex``: ``{matches: [{offset, length, message, short, rule, kind, replacements}],
    language}``; ``{matches: [], retry: seconds}`` when the server asks to wait."""
    text, where = plain(tex[:MAX_CHARS * 2])
    if not text.strip():
        return {'matches': [], 'language': ''}
    text, where = text[:MAX_CHARS], where[:MAX_CHARS]
    form = {'text': text, 'language': language or 'auto'}
    if (language or 'auto') == 'auto':
        form['preferredVariants'] = 'en-GB,de-CH,pt-PT,ca-ES'
    if mother:
        form['motherTongue'] = mother
    url = server.rstrip('/') + ('' if server.rstrip('/').endswith('/v2') else '/v2') + '/check'
    if not url.startswith(('https://', 'http://')):
        raise ValueError('the grammar server must be an http(s) address')
    req = urllib.request.Request(url, data=urllib.parse.urlencode(form).encode('utf8'),
                                 headers={'Content-Type': 'application/x-www-form-urlencoded',
                                          'Accept': 'application/json', 'User-Agent': 'Mona'})
    try:
        with (opener or urllib.request.urlopen)(req, timeout=25) as r:
            data = json.loads(r.read().decode('utf8'))
    except urllib.error.HTTPError as exc:
        if exc.code in (429, 503):
            return {'matches': [], 'retry': 60}
        raise ValueError(f'the grammar server answered {exc.code}') from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ValueError(f'the grammar server cannot be reached ({getattr(exc, "reason", exc)})') from None
    lang = ((data.get('language') or {}).get('detectedLanguage') or data.get('language') or {}).get('code', '')
    return {'matches': map_matches(tex, text, where, data.get('matches') or []), 'language': lang}
