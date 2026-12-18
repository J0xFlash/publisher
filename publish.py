"""Публикация по расписанию: Google Drive (папка Publisher) -> Composio -> YouTube.
Запускается GitHub Actions каждые 30 минут; ПК может быть выключен.

На Drive:  Publisher/queue/<выпуск>/  файлы роликов (mp4, png, srt) + задания job_*.json.
Задание публикуется, когда наступило его время "at" (UTC). После успеха файл задания
переименовывается в done_*.json (в нём id ролика), после ошибки в fail_*.json (в нём текст ошибки).

Задание (job_*.json):
{"platform": "youtube", "account": "bytindie", "at": "2026-12-17T10:00:00Z",
 "video": "S1 Medieval II.mp4", "cover": "S1 Medieval II.png",
 "title": "...", "description": "...", "tags": ["..."], "category_id": "20", "privacy": "public",
 "captions": [{"file": "S1 Medieval II RU.srt", "lang": "ru"}, {"file": "S1 Medieval II EN.srt", "lang": "en"}]}
Аккаунты (account -> connected account Composio): accounts.json.
  python publish.py           опубликовать всё, что пора
  python publish.py --dry     только показать план
"""
import os, sys, json, time, datetime as dt, tempfile, traceback
from pathlib import Path
from composio import Composio

DRY = '--dry' in sys.argv
ROOT = 'Publisher'
VER = {'youtube': '20261211_00', 'googledrive': '20261208_00'}
ACC = json.load(open(Path(__file__).with_name('accounts.json'), encoding='utf-8'))
WORK = Path(tempfile.mkdtemp(prefix='pub_'))

key = os.environ['COMPOSIO_API_KEY']
C = Composio(api_key=key, toolkit_versions=VER, dangerously_allow_auto_upload_download_files=True,
             file_upload_dirs=[str(WORK)], file_download_dir=str(WORK))
RAW = Composio(api_key=key, toolkit_versions=VER)   # без авто-скачивания: нужен s3url обложки

def log(*a): print(*a, flush=True)

def run(client, slug, args, acc):
    r = client.tools.execute(slug, args, connected_account_id=acc, user_id=ACC['user_id'])
    r = r if isinstance(r, dict) else (r.model_dump() if hasattr(r, 'model_dump') else dict(r))
    if not r.get('successful', r.get('successfull')):
        raise RuntimeError('%s: %s' % (slug, str(r.get('error') or r)[:800]))
    return r.get('data') or {}

def drive(slug, args, client=None): return run(client or C, slug, args, ACC['googledrive'])

def ls(folder_id, q_extra=''):
    q = "'%s' in parents and trashed = false%s" % (folder_id, q_extra)
    d = drive('GOOGLEDRIVE_LIST_FILES', {'q': q, 'pageSize': 1000, 'fields': 'files(id,name,mimeType)'})
    return d.get('files') or d.get('response_data', {}).get('files') or []

def child(folder_id, name):
    for f in ls(folder_id):
        if f['name'] == name: return f
    return None

def find_root():
    d = drive('GOOGLEDRIVE_LIST_FILES', {'q': "name = '%s' and mimeType = 'application/vnd.google-apps.folder' and trashed = false" % ROOT,
                                         'fields': 'files(id,name)'})
    fs = d.get('files') or d.get('response_data', {}).get('files') or []
    return [f['id'] for f in fs]   # папок Publisher может быть несколько (Мой диск и синхронизированная с ПК)

def download(file_id, client=None):
    d = drive('GOOGLEDRIVE_DOWNLOAD_FILE', {'fileId': file_id}, client)
    return d.get('downloaded_file_content') or d.get('file') or d

def read_json(file_id):
    p = download(file_id)
    return json.load(open(p, encoding='utf-8-sig'))

def rename(file_id, name):
    drive('GOOGLEDRIVE_UPDATE_FILE_PUT', {'fileId': file_id, 'name': name})

def publish_youtube(job, files):
    a = ACC['youtube'][job['account']]
    # upload/extras: своё приложение (своя квота). 18.12 проверено: видео без аудита НЕ блокируется как приватное.
    # fallback: общее приложение Composio, если своё упёрлось в квоту.
    acc, extra = (a['upload'], a.get('extras', a['upload'])) if isinstance(a, dict) else (a, a)
    fb = a.get('fallback') if isinstance(a, dict) else None
    def path(name):
        f = files.get(name)
        if not f: raise RuntimeError('нет файла на Drive: ' + name)
        return download(f['id'])
    video = path(job['video'])
    log('  видео скачано:', os.path.getsize(video) // 1024, 'КБ')
    up = {'title': job['title'][:100], 'description': job.get('description', '')[:5000], 'tags': job.get('tags', []),
          'categoryId': str(job.get('category_id', '20')), 'privacyStatus': job.get('privacy', 'public'), 'videoFile': video}
    try:
        d = run(C, 'YOUTUBE_MULTIPART_UPLOAD_VIDEO', up, acc)
    except RuntimeError as e:
        if not fb or not any(k in str(e) for k in ('quotaExceeded', 'rateLimitExceeded', 'RESOURCE_EXHAUSTED')): raise
        log('  своя квота исчерпана, гружу через запасной аккаунт')
        d = run(C, 'YOUTUBE_MULTIPART_UPLOAD_VIDEO', up, fb)
    vid = d.get('id') or d.get('response_data', {}).get('id') or (d.get('video') or {}).get('id')
    if not vid: raise RuntimeError('YouTube не вернул id: ' + json.dumps(d)[:500])
    log('  загружено: https://youtu.be/' + vid)
    notes = []
    for c in job.get('captions', []):
        try:
            run(C, 'YOUTUBE_UPLOAD_CAPTION_TRACK', {'videoId': vid, 'language': c['lang'],
                                                     'name': c.get('name') or {'ru': 'Русский', 'en': 'English'}.get(c['lang'], c['lang']),
                                                     'isDraft': False, 'file': path(c['file'])}, extra)
            log('  субтитры', c['lang'])
        except Exception as e: notes.append('субтитры %s: %s' % (c['lang'], e))
    if job.get('cover'):
        try:
            f = files.get(job['cover'])
            if not f: raise RuntimeError('нет файла ' + job['cover'])
            cov = download(f['id'], RAW)
            url = cov.get('s3url') if isinstance(cov, dict) else None
            if not url: raise RuntimeError('нет ссылки на обложку: ' + str(cov)[:300])
            run(C, 'YOUTUBE_UPDATE_THUMBNAIL', {'videoId': vid, 'thumbnailUrl': url}, extra)
            log('  обложка')
        except Exception as e: notes.append('обложка: %s' % e)
    for n in notes: log('  ВНИМАНИЕ', n)
    return {'video_id': vid, 'url': 'https://youtu.be/' + vid, 'notes': notes}

def main():
    now = dt.datetime.now(dt.timezone.utc)
    roots = find_root()
    if not roots: log('Папки %s на Drive нет, публиковать нечего' % ROOT); return
    done = 0; errors = 0; retry = 0
    folders = []
    for root in roots:
        queue = child(root, 'queue')
        if queue: folders += ls(queue['id'], " and mimeType = 'application/vnd.google-apps.folder'")
    log('Папок Publisher на Drive: %d, выпусков в очереди: %d' % (len(roots), len(folders)))
    for folder in folders:
        files = {f['name']: f for f in ls(folder['id'])}
        jobs = sorted(n for n in files if n.startswith('job_') and n.endswith('.json'))
        for n in jobs:
            job = read_json(files[n]['id'])
            at = dt.datetime.fromisoformat(job['at'].replace('Z', '+00:00'))
            if at > now: continue
            log('%s/%s: %s (время %s)' % (folder['name'], n, job.get('title', '')[:60], job['at']))
            if DRY: continue
            try:
                if job.get('platform', 'youtube') != 'youtube': raise RuntimeError('площадка пока не поддержана: ' + job['platform'])
                res = publish_youtube(job, files)
                rename(files[n]['id'], 'done_' + n[4:]); done += 1
                log('  готово')
            except Exception as e:
                if 'quotaExceeded' in str(e) or 'rateLimitExceeded' in str(e) or 'RESOURCE_EXHAUSTED' in str(e):
                    log('  квота YouTube исчерпана, повтор в следующий час:', str(e)[:200]); retry += 1
                else:
                    errors += 1; log('  ОШИБКА', e); traceback.print_exc()
                    rename(files[n]['id'], 'fail_' + n[4:])
            time.sleep(2)
    log('Итог: опубликовано %d, ошибок %d, ждут квоту %d' % (done, errors, retry))
    if errors: sys.exit(1)

if __name__ == '__main__':
    main()
