"""Threads: публикация по расписанию через официальный Threads API (31.12.2026, Empires Edge). Зовёт publish.py.
Задание: {"platform": "threads", "account": "empiresedge", "at": "...Z", "video": "video.mp4", "text": "...", "topic": "Game Dev", "alt": "..."}
Токен: секрет репозитория THREADS_TOKEN_EE (60 дней, продлевает ee\\social\\threads.py с ПК). Нет токена: проход молча пропускается.
Имена файлов заданий как у Instagram: job_ -> igtry1~ (до публикации) -> done_ | fail_. Перед каждой попыткой смотрим ленту: дублей не будет."""
import datetime as dt, json, os, time, traceback, urllib.error, urllib.parse, urllib.request
from zoneinfo import ZoneInfo
API = 'https://graph.threads.com/v1.0/'
ACC = {'empiresedge': {'env': 'THREADS_TOKEN_EE', 'username': 'empires_edge'}}
EARLY, LATE, TRIES = dt.timedelta(minutes=15), dt.timedelta(hours=2), 3
norm = lambda t: ' '.join((t or '').split())

def call(method, path, token, **p):
    p['access_token'] = token; q = urllib.parse.urlencode(p)
    req = urllib.request.Request(API + path + ('?' + q if method == 'GET' else ''), data=None if method == 'GET' else q.encode(), method=method)
    try: return json.load(urllib.request.urlopen(req, timeout=60))
    except urllib.error.HTTPError as e:   # адрес запроса не печатаем: в нём токен
        raise RuntimeError('Threads %s %s: HTTP %d %s' % (method, path, e.code, e.read()[:400].decode('utf-8', 'replace').replace(token, '***'))) from None

def account(name):
    a = ACC[name]; token = os.environ.get(a['env'], '').strip()
    if not token: return None
    me = call('GET', 'me', token, fields='id,username')
    if me.get('username') != a['username']: raise RuntimeError('токен от чужого профиля: %s' % me.get('username'))
    return me['id'], token

def already(text, uid, token, at):
    for m in call('GET', uid + '/threads', token, fields='id,text,timestamp', limit=15).get('data', []):
        if norm(m.get('text')) == norm(text) and dt.datetime.strptime(m['timestamp'], '%Y-%m-%dT%H:%M:%S%z') > at - dt.timedelta(hours=1): return m['id']

def publish(job, url, uid, token, log, wait=20):
    p = {'media_type': 'VIDEO' if url else 'TEXT', 'text': job['text']}
    if url: p['video_url'] = url
    if job.get('topic'): p['topic_tag'] = job['topic']
    if job.get('alt') and url: p['alt_text'] = job['alt'][:1000]
    cid = call('POST', uid + '/threads', token, **p)['id']; log('  контейнер', cid)
    for _ in range(20):
        s = call('GET', cid, token, fields='status,error_message')
        if s.get('status') == 'FINISHED': break
        if s.get('status') in ('ERROR', 'EXPIRED'): raise RuntimeError('Threads не принял видео: %s' % s.get('error_message'))
        time.sleep(wait)
    else: raise RuntimeError('Threads не обработал видео вовремя')
    return call('POST', uid + '/threads_publish', token, creation_id=cid)['id']

def run_pass(items, now, dry, log, rename, s3url):
    ok = err = 0; accs = {}
    for at, folder, files, n, job in items:
        if job.get('platform') != 'threads' or not n.startswith(('job_', 'igtry')) or (at - now > EARLY and not dry): continue
        fid = files[n]['id']; tries = int(n[5:].split('~')[0]) if n.startswith('igtry') else 0
        base = (n.split('~', 1)[1] if tries else n.split('_', 1)[1])[:-5]
        log('%s/%s: Threads (выход %s, попыток было %d)' % (folder['name'], n, job['at'], tries))
        try:
            name = job['account']
            if name not in accs: accs[name] = account(name)
            if not accs[name]: log('  нет токена, пропускаю'); err += 1; continue
            if dry:   # проверка всей очереди: токен, видео на Диске, публичная ссылка
                u = s3url(files[job['video']]['id']) if job.get('video') else None
                if u: urllib.request.urlopen(urllib.request.Request(u, headers={'Range': 'bytes=0-99'}), timeout=60).read()
                log('  проверка OK: токен, видео и ссылка'); continue
            uid, token = accs[name]
            done = lambda mid: rename(fid, 'done_%s~th%s~%s.json' % (base, mid, at.astimezone(ZoneInfo('Europe/Kyiv')).date()))
            mid = already(job['text'], uid, token, at)
            if mid: log('  уже вышло', mid); done(mid); ok += 1; continue
            if tries >= TRIES or now - at > LATE:
                log('  ОШИБКА: попытки кончились или слот пропущен больше чем на 2 часа'); rename(fid, 'fail_%s.json' % base); err += 1; continue
            rename(fid, 'igtry%d~%s.json' % (tries + 1, base))
            mid = publish(job, s3url(files[job['video']]['id']) if job.get('video') else None, uid, token, log)
            log('  опубликовано в Threads', mid); done(mid); ok += 1
        except Exception as e:
            err += 1; log('  ОШИБКА Threads, повтор при следующем запуске:', e); traceback.print_exc()
    return ok, err
