"""Every text a user sees is English. This flags common French words in string literals of the sources (Python and
the web interface), with a small word list; docstrings, comments and regular expressions are not texts a user sees.

Allowed on purpose (each with its reason, by file and word):
* words Agent Hub *recognises* in what a user writes (routing / project keywords, "demande à Claude", form and
  date parsing): they are matched, never shown;
* the reply drafted to a French e-mail is written in the correspondent's language (the user edits it before
  sending);
* language names in the speech-recognition language list ("Français").
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src' / 'agent_hub'

FRENCH = ['vous', 'votre', 'vos', 'avec', 'dans', 'fichier', 'fichiers', 'paramètres', 'réglages', 'erreur',
          'enregistrer', 'annuler', 'ouvrir', 'fermer', 'merci', 'bonjour', 'modèle', 'télécharger', 'connexion',
          'être', 'sont', 'très', 'aussi', 'mais', 'une', 'les', 'cette', 'déjà', 'échec', 'réussi', 'aucun',
          'aucune', 'veuillez', 'cliquez', 'nouveau', 'nouvelle', 'dossier', 'supprimer', 'afficher', 'terminé',
          'chargement', 'répondre', 'envoyer', 'précédent', 'suivant', 'quitter', 'outil', 'outils', 'pièce',
          'jointe', 'français', 'courrier', 'lettre', 'facture']
WORD = re.compile(r'(?<![\w-])(' + '|'.join(map(re.escape, FRENCH)) + r')(?![\w-])', re.I)
REGEX_CALLS = {'compile', 'search', 'match', 'sub', 'findall', 'fullmatch', 'split', 'finditer'}
ALLOWED = {
    ('web/src/vendor/pdfjs/pdf.worker.min.js', 'les'): 'a scrambled lookup table inside PDF.js (third-party code), not text',
    ('host.py', 'répondre'): 'keywords that suggest a project for a French request (matched, not shown)',
    ('host.py', 'courrier'): 'same keyword list',
    ('engine/local_agent.py', 'fichier'): '0.33: words that choose the local model\'s tools for a French request (matched, not shown)',
    ('engine/local_agent.py', 'dossier'): 'same keyword list',
    ('engine/local_agent.py', 'nouveau'): 'same keyword list',
    ('engine/local_agent.py', 'outil'): 'same keyword list',
    ('host.py', 'lettre'): 'same keyword list',
    ('host.py', 'facture'): 'same keyword list',
    ('sorting.py', 'avec'): 'a stop word ignored when matching project names',
    ('organizer/admin.py', 'bonjour'): 'reply to a French e-mail, in its language',
    ('organizer/admin.py', 'les'): 'same reply',
    ('organizer/admin.py', 'vous'): 'same reply',
    ('organizer/admin.py', 'pièce'): 'same reply',
    ('organizer/admin.py', 'jointe'): 'same reply',
    ('ui/settings_dialog.py', 'français'): 'speech-recognition language list',
    ('web/src/js/settings.js', 'français'): 'speech-recognition language list',
}


def _python_hits(path: Path) -> list[tuple[int, str, str]]:
    tree = ast.parse(path.read_text(encoding='utf8'))
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    hits = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
            continue
        p, skip = parents.get(node), False
        while p is not None and not skip:
            skip = (isinstance(p, ast.Call) and getattr(p.func, 'attr', getattr(p.func, 'id', '')) in REGEX_CALLS) \
                or (isinstance(p, ast.Expr) and isinstance(p.value, ast.Constant))          # a docstring
            p = parents.get(p)
        if not skip:
            hits += [(node.lineno, w.lower(), node.value[:80]) for w in WORD.findall(node.value)]
    return hits


def _js_hits(path: Path) -> list[tuple[int, str, str]]:
    text = path.read_text(encoding='utf8')
    hits = []
    for m in re.finditer(r"'(?:[^'\\\n]|\\.)*'|\"(?:[^\"\\\n]|\\.)*\"|`(?:[^`\\]|\\.)*`", text):
        line = text.count('\n', 0, m.start()) + 1
        hits += [(line, w.lower(), m.group(0)[:80]) for w in WORD.findall(m.group(0))]
    return hits


def scan(base: Path, allowed: dict) -> list[str]:
    found = []
    files = [p for p in base.rglob('*.py')] + [p for p in base.rglob('*.js') if 'dist' not in p.parts]
    for path in files:
        rel = path.relative_to(base).as_posix()
        for line, word, text in (_python_hits(path) if path.suffix == '.py' else _js_hits(path)):
            if (rel, word) not in allowed:
                found.append(f'{rel}:{line}: "{word}" in {text!r}')
    return found


def test_the_word_list_finds_french():
    assert WORD.search('Veuillez choisir un dossier') and WORD.search('Erreur de connexion')
    assert not WORD.search('Choose a folder for the results. Connection error.')


def test_user_visible_strings_are_english():
    assert not scan(SRC, ALLOWED)
