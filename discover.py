"""Разведка: какие инструменты Composio есть для YouTube и Google Drive и какие у них параметры,
и какие аккаунты подключены. Ничего не меняет. Запуск: Actions -> discover -> Run workflow."""
import os, json
from composio import Composio

c = Composio(api_key=os.environ['COMPOSIO_API_KEY'])

print('## Подключённые аккаунты')
for a in c.connected_accounts.list().items:
    d = a.model_dump() if hasattr(a, 'model_dump') else dict(a)
    tk = d.get('toolkit') or {}
    print('-', d.get('id'), (tk.get('slug') if isinstance(tk, dict) else tk), d.get('status'), 'user:', d.get('user_id'))

TK = os.environ.get('TK')
want = {'youtube': None, 'googledrive': ['UPLOAD', 'DOWNLOAD', 'FIND', 'LIST', 'FOLDER', 'MOVE', 'RENAME', 'UPDATE', 'DELETE', 'TRASH', 'GET']}
if TK: want = {t: None for t in TK.split(',')}
for tk, keys in want.items():
    print('\n## Toolkit', tk)
    for t in c.tools.get_raw_composio_tools(toolkits=[tk], limit=300):
        if keys and not any(k in t.slug for k in keys):
            continue
        p = (t.input_parameters or {}).get('properties', {})
        req = set((t.input_parameters or {}).get('required', []))
        args = ', '.join(('*' if k in req else '') + k + ':' + str(v.get('type', v.get('$ref', v.get('anyOf', '?'))))[:40] for k, v in p.items())
        print('-', t.slug, '|', (t.version if hasattr(t, 'version') else ''), '|', args)

FULL = os.environ.get('FULL') or 'YOUTUBE_MULTIPART_UPLOAD_VIDEO,YOUTUBE_UPLOAD_VIDEO,GOOGLEDRIVE_DOWNLOAD_FILE,GOOGLEDRIVE_UPLOAD_FILE'
for slug in FULL.split(','):
    try:
        t = c.tools.get_raw_composio_tool_by_slug(slug)
        print('\n## FULL', slug, getattr(t, 'version', ''))
        print(json.dumps(t.input_parameters, ensure_ascii=False)[:4000])
    except Exception as e:
        print('\n## FULL', slug, 'нет:', e)
