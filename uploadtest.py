"""Проверка: грузит ли СВОЁ OAuth-приложение (extras, без аудита) видео, которое остаётся доступным,
или YouTube блокирует его как приватное. Грузит 3-с ролик 'доступ по ссылке', потом смотрит статус.
Запуск: Actions -> uploadtest -> Run workflow."""
import os, json, time, subprocess, tempfile
from pathlib import Path
from composio import Composio
W = Path(tempfile.mkdtemp()); ACC = json.load(open('accounts.json'))
acc = ACC['youtube']['bytindie']['extras']
C = Composio(api_key=os.environ['COMPOSIO_API_KEY'], toolkit_versions={'youtube': '20261211_00'},
             dangerously_allow_auto_upload_download_files=True, file_upload_dirs=[str(W)], file_download_dir=str(W))
def ex(slug, args):
    r = C.tools.execute(slug, args, connected_account_id=acc, user_id=ACC['user_id'])
    r = r if isinstance(r, dict) else r.model_dump()
    print(slug, json.dumps(r, ensure_ascii=False)[:2500], flush=True); return r
v = W / 'uploadtest.mp4'
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=s=1080x1920:d=3:r=30', '-f', 'lavfi', '-i', 'sine=f=440:d=3',
                '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', str(v)], check=True)
r = ex('YOUTUBE_MULTIPART_UPLOAD_VIDEO', {'title': 'uploadtest (удалить)', 'description': 'Проверка загрузки своим приложением',
       'tags': ['test'], 'categoryId': '20', 'privacyStatus': 'unlisted', 'videoFile': str(v)})
d = r.get('data') or {}
vid = d.get('id') or d.get('response_data', {}).get('id') or (d.get('video') or {}).get('id')
print('VIDEO', vid, 'https://youtu.be/%s' % vid, flush=True)
if not vid: raise SystemExit(1)
cands = [t.slug for t in C.tools.get_raw_composio_tools(toolkits=['youtube'], limit=300)
         if 'VIDEO' in t.slug and any(k in t.slug for k in ('DETAIL', 'LIST', 'GET'))]
print('кандидаты статуса:', cands, flush=True)
for s in cands:
    print('SCHEMA', s, json.dumps(C.tools.get_raw_composio_tool_by_slug(s).input_parameters, ensure_ascii=False)[:800], flush=True)
for wait in (60, 180, 300):
    time.sleep(wait if wait == 60 else 120 if wait == 180 else 120)
    print('\n=== через ~%d с' % wait, flush=True)
    for s in cands:
        for args in ({'id': vid, 'part': 'status,processingDetails'}, {'id': [vid], 'parts': ['status', 'processingDetails']},
                     {'videoId': vid, 'part': 'status,processingDetails'}, {'video_ids': [vid], 'parts': ['status']}):
            try:
                if ex(s, args).get('successful'): break
            except Exception as e: print(s, 'ERR', e, flush=True)
