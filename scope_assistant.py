"""Scope-to-SOW prototype, initial local CLI slice.

Rule-based parsing is a demo baseline, NOT an AI model. No client data leaves
this computer. Human review is mandatory before exporting.
"""
import argparse
import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from ai_extraction import configured_provider, extract, ExtractionError

KINDS = ("deliverable", "exclusion", "dependency", "question")

def now():
    return datetime.now(timezone.utc).isoformat()

def connect(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript("""
    CREATE TABLE IF NOT EXISTS projects (
      id INTEGER PRIMARY KEY, name TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'DRAFT');
    CREATE TABLE IF NOT EXISTS notes (
      id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
      body TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS items (
      id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
      note_id INTEGER REFERENCES notes(id), kind TEXT NOT NULL, body TEXT NOT NULL,
      status TEXT NOT NULL DEFAULT 'PENDING', origin TEXT NOT NULL, reviewer TEXT,
      updated_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS events (
      id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
      item_id INTEGER, action TEXT NOT NULL, reviewer TEXT NOT NULL, at TEXT NOT NULL);
    """)
    db.execute("CREATE TABLE IF NOT EXISTS ai_evidence (item_id INTEGER PRIMARY KEY REFERENCES items(id) ON DELETE CASCADE, quote TEXT NOT NULL, model TEXT NOT NULL, provider TEXT NOT NULL)")
    return db

def require_owner(owner):
    if owner != 'founder':
        raise PermissionError('Founder permission required')

def create(db, name):
    with db:
        cur = db.execute('INSERT INTO projects(name) VALUES (?)', (name,))
    return cur.lastrowid

def add_note(db, project_id, body):
    if not body.strip() or len(body) > 12000:
        raise ValueError('Note must contain 1 to 12,000 characters')
    with db:
        cur = db.execute('INSERT INTO notes(project_id,body) VALUES (?,?)', (project_id, body.strip()))
    return cur.lastrowid

def classify(sentence):
    line = sentence.lower()
    if '?' in sentence or any(x in line for x in ('unknown', 'confirm', 'clarify', 'which provider')):
        return 'question'
    if any(x in line for x in ('exclude', 'not included', 'out of scope', 'will not')):
        return 'exclusion'
    if any(x in line for x in ('requires', 'needs access', 'must provide', 'depends on', 'client-owned', 'prerequisite')):
        return 'dependency'
    return 'deliverable'

def analyze_baseline(db, project_id):
    """Transparent sentence organizer; not AI. One candidate per non-empty line."""
    notes = db.execute('SELECT * FROM notes WHERE project_id=?', (project_id,)).fetchall()
    if not notes:
        raise ValueError('Add notes before analysis')
    if db.execute('SELECT state FROM projects WHERE id=?', (project_id,)).fetchone()['state'] == 'APPROVED':
        raise ValueError('Approved project is locked')
    created = []
    with db:
        for note in notes:
            for line in note['body'].splitlines():
                line = line.strip(' -\t')
                if not line:
                    continue
                kind = classify(line)
                cur = db.execute('INSERT INTO items(project_id,note_id,kind,body,origin,updated_at) VALUES (?,?,?,?,?,?)',
                                 (project_id, note['id'], kind, line, 'rule_based_demo', now()))
                created.append(cur.lastrowid)
        db.execute("UPDATE projects SET state='IN_REVIEW' WHERE id=?", (project_id,))
    return created

def analyze_ai(db, project_id, provider='ollama', *, base_url=None, model=None, token=None, allow_remote=False, extraction_fn=extract):
    """Strict all-or-nothing AI candidate creation; failures never erase notes."""
    project = db.execute('SELECT state FROM projects WHERE id=?', (project_id,)).fetchone()
    if project is None:
        raise ValueError('Project not found')
    if project['state'] == 'APPROVED':
        raise ValueError('Approved project is locked')
    notes = db.execute('SELECT id,body FROM notes WHERE project_id=? ORDER BY id', (project_id,)).fetchall()
    if not notes:
        raise ValueError('Add notes before analysis')
    config = configured_provider(provider, base_url=base_url, model=model, token=token, allow_remote=allow_remote)
    staged = []
    for note in notes:
        for candidate in extraction_fn(note['body'], config):
            staged.append((note['id'], candidate))
    if not staged:
        raise ExtractionError('Model returned no supported candidates; no changes saved')
    created=[]
    with db:
        for note_id, candidate in staged:
            cur=db.execute('INSERT INTO items(project_id,note_id,kind,body,origin,updated_at) VALUES (?,?,?,?,?,?)',
                           (project_id,note_id,candidate['kind'],candidate['body'],'ai_'+provider,now()))
            db.execute('INSERT INTO ai_evidence(item_id,quote,model,provider) VALUES (?,?,?,?)',
                       (cur.lastrowid,candidate['evidence'],config['model'],provider))
            created.append(cur.lastrowid)
        db.execute("UPDATE projects SET state='IN_REVIEW' WHERE id=?", (project_id,))
    return created

def add_manual_item(db, project_id, kind, body, reviewer):
    require_owner(reviewer)
    if kind not in KINDS or not body.strip():
        raise ValueError('Valid kind and text required')
    with db:
        cur = db.execute('INSERT INTO items(project_id,note_id,kind,body,status,origin,reviewer,updated_at) VALUES (?,?,?,?,?,?,?,?)',
                         (project_id, None, kind, body.strip(), 'PENDING', 'manual', reviewer, now()))
        db.execute('INSERT INTO events(project_id,item_id,action,reviewer,at) VALUES (?,?,?,?,?)',
                   (project_id, cur.lastrowid, 'CREATED', reviewer, now()))
    return cur.lastrowid

def review(db, item_id, decision, reviewer, new_text=None):
    require_owner(reviewer)
    if decision not in ('ACCEPTED', 'REJECTED'):
        raise ValueError('Decision must be ACCEPTED or REJECTED')
    item = db.execute('SELECT * FROM items WHERE id=?', (item_id,)).fetchone()
    if item is None:
        raise ValueError('Item not found')
    if db.execute('SELECT state FROM projects WHERE id=?', (item['project_id'],)).fetchone()['state'] == 'APPROVED':
        raise ValueError('Approved project is locked')
    if new_text is not None and not new_text.strip():
        raise ValueError('Edited text cannot be blank')
    with db:
        db.execute('UPDATE items SET status=?,body=?,reviewer=?,updated_at=? WHERE id=?',
                   (decision, new_text.strip() if new_text is not None else item['body'], reviewer, now(), item_id))
        db.execute('INSERT INTO events(project_id,item_id,action,reviewer,at) VALUES (?,?,?,?,?)',
                   (item['project_id'], item_id, decision, reviewer, now()))

def approve(db, project_id, reviewer):
    require_owner(reviewer)
    items = db.execute('SELECT * FROM items WHERE project_id=?', (project_id,)).fetchall()
    if not items or any(i['status'] == 'PENDING' for i in items):
        raise ValueError('Every scope item needs a review decision')
    # Blocking open questions/dependencies must be addressed before final approval.
    if any(i['status'] == 'ACCEPTED' and i['kind'] == 'question' for i in items):
        raise ValueError('Resolve accepted open questions before approval')
    with db:
        db.execute("UPDATE projects SET state='APPROVED' WHERE id=?", (project_id,))
        db.execute('INSERT INTO events(project_id,item_id,action,reviewer,at) VALUES (?,?,?,?,?)',
                   (project_id, None, 'APPROVED', reviewer, now()))

def list_items(db, project_id):
    return db.execute(
        'SELECT i.id, i.kind, i.status, i.note_id, i.body, e.quote AS evidence '
        'FROM items i LEFT JOIN ai_evidence e ON e.item_id = i.id '
        'WHERE i.project_id = ? ORDER BY i.id',
        (project_id,),
    ).fetchall()

def export(db, project_id):
    project = db.execute('SELECT * FROM projects WHERE id=?', (project_id,)).fetchone()
    if not project or project['state'] != 'APPROVED':
        raise PermissionError('Only approved projects can be exported')
    items = db.execute("SELECT * FROM items WHERE project_id=? AND status='ACCEPTED' ORDER BY id", (project_id,)).fetchall()
    sections = [('Included work', 'deliverable'), ('Excluded work', 'exclusion'),
                ('Dependencies', 'dependency'), ('Open questions', 'question')]
    out = [f"# Scope summary: {project['name']}", 'Founder-approved draft for manual SOW writing. Not a contract.']
    for title, kind in sections:
        out.extend([f'\n## {title}'])
        matches = [i for i in items if i['kind'] == kind]
        out += [f"- {i['body']} (source: {'note '+str(i['note_id']) if i['note_id'] else 'manual founder entry'})" for i in matches] or ['- None recorded']
    return '\n'.join(out)+'\n'

def main():
    p = argparse.ArgumentParser(description='Local Scope-to-SOW proof of concept')
    p.add_argument('--db', default='scope_demo.sqlite3')
    sp = p.add_subparsers(dest='cmd', required=True)
    for cmd, fields in [('create',['name']), ('note',['project_id','file']), ('analyze',['project_id']),
                        ('list',['project_id']), ('review',['item_id','decision']), ('approve',['project_id']),
                        ('export',['project_id']), ('delete',['project_id']), ('analyze-ai',['project_id'])]:
        s=sp.add_parser(cmd)
        for field in fields: s.add_argument(field)
    ai=sp.choices["analyze-ai"]
    ai.add_argument("--provider", choices=("ollama","hosted"), default="ollama")
    ai.add_argument("--model")
    ai.add_argument("--base-url")
    ai.add_argument("--allow-remote", action="store_true")
    args=p.parse_args()
    db=connect(args.db)
    try:
        if args.cmd=='create': print('Project ID:', create(db,args.name))
        elif args.cmd=='note': print('Note ID:',add_note(db,int(args.project_id),Path(args.file).read_text()))
        elif args.cmd=='analyze': print('Candidate IDs:',analyze_baseline(db,int(args.project_id)))
        elif args.cmd=='analyze-ai': print('AI candidate IDs:',analyze_ai(db,int(args.project_id),provider=args.provider,model=args.model,base_url=args.base_url,allow_remote=args.allow_remote))
        elif args.cmd=='list':
            for row in list_items(db, int(args.project_id)):
                print(dict(row))
        elif args.cmd=='review': review(db,int(args.item_id),args.decision,'founder');print('Recorded')
        elif args.cmd=='approve': approve(db,int(args.project_id),'founder');print('Approved')
        elif args.cmd=='export': print(export(db,int(args.project_id)))
        elif args.cmd=='delete':
            require_owner('founder')
            with db: db.execute('DELETE FROM projects WHERE id=?',(int(args.project_id),))
            print('Deleted')
    except (ValueError,PermissionError,sqlite3.IntegrityError,ExtractionError) as e:
        p.exit(2, f'Error: {e}\n')

if __name__=='__main__': main()
