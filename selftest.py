"""Самопроверка цепочки: делает 3-секундный тестовый ролик, кладёт его на Drive в Publisher/queue/_selftest
с заданием на "сейчас" (приватно), затем запускает publish.py. На канал попадает ПРИВАТНОЕ видео "selftest".
Запуск: Actions -> selftest -> Run workflow."""
import os, json, subprocess, datetime as dt, tempfile
from pathlib import Path
from composio import Composio
W = Path(tempfile.mkdtemp(prefix='st_'))
ACC = json.load(open('accounts.json'))
C = Composio(api_key=os.environ['COMPOSIO_API_KEY'], toolkit_versions={'googledrive': '20261208_00'},
             dangerously_allow_auto_upload_download_files=True, file_upload_dirs=[str(W)], file_download_dir=str(W))
def drive(slug, args):
    r = C.tools.execute(slug, args, connected_account_id=ACC['googledrive'], user_id=ACC['user_id'])
    r = r if isinstance(r, dict) else r.model_dump()
    print(slug, 'ok' if r.get('successful') else 'FAIL', json.dumps(r.get('data'), ensure_ascii=False)[:600], r.get('error'), flush=True)
    if not r.get('successful'): raise SystemExit(1)
    return r['data']
def folder(name, parent=None):
    q = "name = '%s' and mimeType = 'application/vnd.google-apps.folder' and trashed = false and '%s' in parents" % (name, parent or 'root')
    d = drive('GOOGLEDRIVE_LIST_FILES', {'q': q, 'fields': 'files(id,name)'})
    fs = d.get('files') or []
    if fs: return fs[0]['id']
    d = drive('GOOGLEDRIVE_CREATE_FOLDER', {'name': name, **({'parent_id': parent} if parent else {})})
    return d.get('id') or d.get('response_data', {}).get('id')
v = W / 'selftest.mp4'; p = W / 'selftest.png'; s = W / 'selftest RU.srt'; j = W / 'job_selftest.json'
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=s=1080x1920:d=3:r=30', '-f', 'lavfi', '-i', 'sine=f=440:d=3',
                '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', str(v)], check=True)
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=s=1280x720', '-frames:v', '1', str(p)], check=True)
s.write_text('1\n00:00:00,000 --> 00:00:02,500\nПроверка субтитров\n', encoding='utf-8')
now = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
j.write_text(json.dumps({'platform': 'youtube', 'account': 'bytindie', 'at': now, 'video': v.name, 'cover': p.name,
    'title': 'selftest (удалить)', 'description': 'Проверка автопубликации', 'tags': ['test'], 'category_id': '20', 'privacy': 'private',
    'captions': [{'file': s.name, 'lang': 'ru'}]}, ensure_ascii=False), encoding='utf-8')
root = folder('Publisher'); q = folder('queue', root); t = folder('_selftest', q)
for f in (v, p, s, j):
    drive('GOOGLEDRIVE_UPLOAD_FILE', {'file_to_upload': str(f), 'folder_to_upload_to': t})
