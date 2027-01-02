"""Публикация по расписанию: Google Drive (папка Publisher) -> Composio -> YouTube и Instagram (Reels). Один конвейер на все каналы.
Запускается GitHub Actions раз в час; ПК может быть выключен.

На Drive:  Publisher/queue/<выпуск>/  файлы роликов (mp4, png, srt) + задания job_*.json.
YouTube (отложка):
  Порядок (правило Сергея 18.12): 1) все новые видео -> приватные с датой выхода (status.publishAt);
  2) когда все видео загружены -> все обложки; 3) когда загружены и обложки -> субтитры (дорого: 400 ед.)
     ТОЛЬКО к роликам ближайшего дня выхода после сегодняшнего (по Киеву), остальные ждут своих суток;
     срочные (< URGENT_H ч до выхода) без очереди и из резерва. Окно 09:00–10:00 Киев (аналитика прошла,
     квота скоро обнулится) -> весь остаток квоты на субтитры следующих дней; видео и обложки ждут 10:15.
  Файл задания: up{k}~<id>~<имя>.json (k = сколько дорожек субтитров стоит, upx = обложка ещё не стоит).
     Резерв RESERVE единиц не трогаем (ежедневная аналитика ~08:00 Киев в конце квотного дня),
     кроме случаев, когда до выхода < URGENT_H часов. Все дорожки стоят -> done_<имя>~<id>.json.
  Если время выхода уже прошло, видео грузится сразу публичным.
  Ошибка -> fail_*.json. Квота исчерпана -> повтор в следующий час.
Квотный день YouTube - по Тихоокеанскому времени (сброс в 10:00 Киев). Расход считаем сами в файле
Publisher/quota~<дата>~<единицы>.json (имя файла = счётчик).

Задание (job_*.json):
{"platform": "youtube", "account": "bytindie", "at": "2026-12-17T10:00:00Z",
 "video": "S1 Medieval II.mp4", "cover": "S1 Medieval II.png",
 "title": "...", "description": "...", "tags": ["..."], "category_id": "20", "privacy": "public",
 "captions": [{"file": "S1 Medieval II RU.srt", "lang": "ru"}, {"file": "S1 Medieval II EN.srt", "lang": "en"}]}
Аккаунты (account -> connected account Composio): accounts.json.
  python publish.py           выполнить всё, что можно
  python publish.py --dry     только показать план
"""
import os, sys, json, time, datetime as dt, tempfile, traceback
from zoneinfo import ZoneInfo
from pathlib import Path
from composio import Composio

DRY = '--dry' in sys.argv
ROOT = 'Publisher'
VER = {'youtube': '20261211_00', 'googledrive': '20261208_00', 'instagram': '20261211_00'}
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

def s3url(file_id):
    d = download(file_id, RAW); u = d.get('s3url') if isinstance(d, dict) else None
    if not u: raise RuntimeError('нет публичной ссылки на видео')
    return u

def read_json(file_id):
    p = download(file_id)
    return json.load(open(p, encoding='utf-8-sig'))

def rename(file_id, name):
    drive('GOOGLEDRIVE_UPDATE_FILE_PUT', {'fileId': file_id, 'name': name})


QUOTA = 10000          # дневная квота проекта Google (все каналы вместе)
RESERVE = 2000         # не трогаем: ежедневная аналитика
URGENT_H = 3           # если до выхода меньше, субтитры ставим и из резерва
MAX_UPLOADS = 8        # видео за один запуск (чтобы уложиться во время запуска Actions)
COST = {'upload': 1, 'update': 50, 'thumb': 50, 'caption': 400}
QUOTA_ERR = ('quotaExceeded', 'rateLimitExceeded', 'RESOURCE_EXHAUSTED', 'uploadLimitExceeded')

class Quota(Exception): pass

def is_quota(e): return any(k in str(e) for k in QUOTA_ERR)

def yt_accounts(job):
    a = ACC['youtube'][job['account']]
    if isinstance(a, str): return a, a, None
    return a['upload'], a.get('extras', a['upload']), a.get('fallback')

class Ledger:
    """Счётчик единиц квоты за квотный день (Тихоокеанское время) в имени файла на Drive."""
    def __init__(self, root):
        self.root = root
        self.day = dt.datetime.now(ZoneInfo('America/Los_Angeles')).strftime('%Y-%m-%d')
        self.file = None; self.used = 0
        for f in ls(root):
            p = f['name'].split('~')
            if len(p) == 3 and p[0] == 'quota':
                if p[1] == self.day: self.file = f; self.used = int(p[2].split('.')[0])
                elif not DRY: rename(f['id'], 'old_' + f['name'])   # вчерашний счётчик в архив
        log('Квота %s: потрачено %d из %d (резерв %d)' % (self.day, self.used, QUOTA, RESERVE))
    def full(self): self.spend(max(0, QUOTA - self.used))
    def left(self, urgent=False): return QUOTA - self.used - (0 if urgent else RESERVE)
    def spend(self, n):
        self.used += n
        if DRY: return
        name = 'quota~%s~%d.json' % (self.day, self.used)
        if self.file: rename(self.file['id'], name); self.file['name'] = name
        else:
            p = WORK / name; p.write_text('{}', encoding='utf-8')
            d = drive('GOOGLEDRIVE_UPLOAD_FILE', {'file_to_upload': str(p), 'folder_to_upload_to': self.root})
            self.file = {'id': d.get('id') or d.get('response_data', {}).get('id'), 'name': name}

def yt_status(vid, acc, status):
    """videos.update part=status напрямую через proxy Composio (в инструментах Composio нет publishAt)."""
    r = C.tools.proxy(endpoint='https://www.googleapis.com/youtube/v3/videos', method='PUT', connected_account_id=acc,
                      user_id=ACC['user_id'], parameters=[{'name': 'part', 'value': 'status', 'type': 'query'}],
                      body={'id': vid, 'status': status})
    r = r.model_dump() if hasattr(r, 'model_dump') else dict(r)
    if int(r.get('status') or 0) >= 300: raise RuntimeError('videos.update: ' + json.dumps(r.get('data'), ensure_ascii=False)[:600])
    return r.get('data') or {}

def path_of(files, name):
    f = files.get(name)
    if not f: raise RuntimeError('нет файла на Drive: ' + name)
    return download(f['id'])

def yt_upload(job, files, at, now, led):
    """Загрузка видео + отложка + обложка. Возвращает id ролика."""
    acc, extra, fb = yt_accounts(job)
    later = job.get('privacy', 'public') == 'public' and at > now + dt.timedelta(minutes=15)
    need = COST['upload'] + (COST['update'] if later else 0)
    if led.left(urgent=True) < need: raise Quota('quotaExceeded (свой счётчик)')
    video = path_of(files, job['video'])
    log('  видео скачано:', os.path.getsize(video) // 1024, 'КБ')
    up = {'title': job['title'][:100], 'description': job.get('description', '')[:5000], 'tags': job.get('tags', []),
          'categoryId': str(job.get('category_id', '20')), 'videoFile': video,
          'privacyStatus': 'private' if later else job.get('privacy', 'public')}
    try:
        d = run(C, 'YOUTUBE_MULTIPART_UPLOAD_VIDEO', up, acc)
    except RuntimeError as e:
        if not fb or not is_quota(e): raise
        log('  своя квота загрузок исчерпана, гружу через запасной аккаунт')
        d = run(C, 'YOUTUBE_MULTIPART_UPLOAD_VIDEO', up, fb)
    led.spend(COST['upload'])
    vid = d.get('id') or d.get('response_data', {}).get('id') or (d.get('video') or {}).get('id')
    if not vid: raise RuntimeError('YouTube не вернул id: ' + json.dumps(d)[:500])
    log('  загружено: https://youtu.be/' + vid)
    if later:
        yt_status(vid, extra, {'privacyStatus': 'private', 'publishAt': job['at'], 'selfDeclaredMadeForKids': False,
                              'embeddable': True, 'publicStatsViewable': True, 'license': 'youtube'})
        led.spend(COST['update']); log('  отложка на', job['at'])
    return vid, not job.get('cover')   # обложку ставим позже, когда загружены все видео

def small_jpeg(src, limit=1_900_000):
    """YouTube принимает обложку до 2 МБ: PNG -> JPEG, качество снижаем, пока не влезет."""
    from PIL import Image
    im = Image.open(src).convert('RGB')
    if max(im.size) > 1920: im.thumbnail((1920, 1920))
    out = WORK / (Path(src).stem + '_yt.jpg')
    for q in (92, 85, 78, 70, 60):
        im.save(out, 'JPEG', quality=q, optimize=True)
        if out.stat().st_size <= limit: break
    return out

def set_cover(job, files, vid, acc, led):
    """Обложка через thumbnails.set (proxy, двоичное тело). True, если стоит или её нет в задании."""
    if not job.get('cover'): return True
    try:
        import base64
        jpg = small_jpeg(path_of(files, job['cover']))
        r = C._client.tools.proxy(endpoint='https://www.googleapis.com/upload/youtube/v3/thumbnails/set', method='POST',
                                  connected_account_id=acc, user_id=ACC['user_id'],
                                  parameters=[{'name': 'videoId', 'value': vid, 'type': 'query'},
                                              {'name': 'uploadType', 'value': 'media', 'type': 'query'}],
                                  binary_body={'base64': base64.b64encode(jpg.read_bytes()).decode(), 'content_type': 'image/jpeg'})
        r = r.model_dump() if hasattr(r, 'model_dump') else dict(r)
        if int(r.get('status') or 0) >= 300: raise RuntimeError(json.dumps(r.get('data'), ensure_ascii=False)[:500])
        led.spend(COST['thumb']); log('  обложка (%d КБ)' % (jpg.stat().st_size // 1024)); return True
    except Exception as e:
        if is_quota(e): led.full()
        log('  ВНИМАНИЕ обложка, повторю позже:', str(e)[:300]); return False

def yt_caption(job, files, vid, c, led):
    acc, extra, fb = yt_accounts(job)
    run(C, 'YOUTUBE_UPLOAD_CAPTION_TRACK', {'videoId': vid, 'language': c['lang'],
        'name': c.get('name') or {'ru': 'Русский', 'en': 'English'}.get(c['lang'], c['lang']),
        'isDraft': False, 'file': path_of(files, c['file'])}, extra)
    led.spend(COST['caption']); log('  субтитры', c['lang'])


# ---------- Instagram (Reels) ----------
# У Instagram API нет отложки: публикуем, когда наступило время выхода (запуск publish около слотов).
# Задание: {"platform": "instagram", "account": "pomorin", "at": "...Z", "video": "S02.mp4", "cover": "S02 обложка.png",
#           "caption": "текст с хештегами", "share_to_feed": true}
# Аккаунт: accounts.json -> "instagram": {"pomorin": {"ca": "ca_...", "ig_user_id": "..."}} (ig_user_id найдём сами).
IG_EARLY = dt.timedelta(minutes=15)   # публикуем не раньше чем за 15 мин до времени выхода

def ig_account(job):
    a = ACC['instagram'][job['account']]
    if isinstance(a, str): a = {'ca': a}
    if not a.get('ig_user_id'):
        d = run(C, 'INSTAGRAM_GET_USER_INFO', {'fields': 'id,username'}, a['ca'])
        d = d.get('response_data', d)
        a['ig_user_id'] = str(d.get('id')); log('  Instagram:', d.get('username'), a['ig_user_id'])
    return a

def ig_publish(job, files):
    a = ig_account(job)
    args = {'ig_user_id': a['ig_user_id'], 'media_type': 'REELS', 'caption': job.get('caption', '')[:2200],
            'share_to_feed': job.get('share_to_feed', True), 'video_file': path_of(files, job['video'])}
    if job.get('cover'):
        try:
            cov = download(files[job['cover']]['id'], RAW)
            url = cov.get('s3url') if isinstance(cov, dict) else None
            if url: args['cover_url'] = url
            else: log('  ВНИМАНИЕ: нет публичной ссылки на обложку, Instagram возьмёт кадр')
        except Exception as e: log('  ВНИМАНИЕ обложка Instagram:', str(e)[:200])
    d = run(C, 'INSTAGRAM_POST_IG_USER_MEDIA', args, a['ca'])
    d = d.get('response_data', d)
    cid = d.get('id') or d.get('creation_id')
    if not cid: raise RuntimeError('Instagram не вернул контейнер: ' + json.dumps(d, ensure_ascii=False)[:400])
    log('  контейнер', cid)
    mid = None
    for attempt in range(3):   # Composio ждёт обработку не дольше 300 с; длинное видео может не успеть
        try:
            p = run(C, 'INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH', {'ig_user_id': a['ig_user_id'], 'creation_id': cid,
                    'max_wait_seconds': 300, 'poll_interval_seconds': 10}, a['ca'])
        except Exception as e:
            if attempt == 2: raise
            log('  контейнер ещё не готов, жду:', str(e)[:200]); time.sleep(30); continue
        p = p.get('response_data', p)
        mid = p.get('id')
        if mid: break
    if not mid: raise RuntimeError('Instagram не опубликовал: ' + json.dumps(p, ensure_ascii=False)[:400])
    log('  опубликовано в Instagram, media', mid)
    return str(mid)

IG_LATE = dt.timedelta(hours=2)   # опоздали сильнее: не публикуем задним числом, решает человек
IG_TRIES = 3

def ig_already(job, a, at):
    """id публикации с такой же подписью, вышедшей около этого слота. None = точно нет. Сбой проверки = исключение."""
    r = C.tools.proxy(endpoint='https://graph.instagram.com/v23.0/%s/media' % a['ig_user_id'], method='GET',
                      connected_account_id=a['ca'], user_id=ACC['user_id'],
                      parameters=[{'name': 'fields', 'value': 'id,caption,timestamp', 'type': 'query'}, {'name': 'limit', 'value': '15', 'type': 'query'}])
    r = r.model_dump() if hasattr(r, 'model_dump') else dict(r)
    d = r.get('data')
    if int(r.get('status') or 0) >= 300 or not isinstance(d, dict) or 'data' not in d: raise RuntimeError('не смог проверить ленту Instagram: %s' % str(d)[:300])
    norm = lambda t: ' '.join((t or '').split())
    for m in d['data']:
        when = dt.datetime.strptime(m['timestamp'], '%Y-%m-%dT%H:%M:%S%z')
        if norm(m.get('caption')) == norm(job.get('caption', '')[:2200]) and when > at - dt.timedelta(hours=1): return str(m['id'])
    return None

def instagram_pass(items, now):
    """job_ -> igtry1~ (ставим ДО публикации) -> done_ или, если сбой, igtry2~... -> fail_. Перед каждой попыткой смотрим ленту."""
    ok = err = 0
    if DRY:   # проверка подключений Instagram: аккаунт отвечает и известен ig_user_id
        for name in ACC['instagram']:
            try:
                a = ig_account({'account': name})
                ig_already({'caption': ''}, a, now + dt.timedelta(days=1))   # лента читается: иначе повтор после сбоя не защищён от дубля
                log('  Instagram %s: подключение и лента OK' % name)
            except Exception as e: err += 1; log('  Instagram %s: ОШИБКА подключения' % name, e)
    for at, folder, files, n, job in items:
        manual = n.startswith('fail_') and os.environ.get('IG_RETRY_FAILED') == '1'
        if job.get('platform') != 'instagram' or not (n.startswith(('job_', 'igtry')) or manual): continue
        if at - now > IG_EARLY: continue
        fid = files[n]['id']
        tries = int(n[5:].split('~')[0]) if n.startswith('igtry') else 0
        base = (n.split('~', 1)[1] if tries else n.split('_', 1)[1])[:-5]
        log('%s/%s: Instagram (выход %s, попыток было %d)' % (folder['name'], n, job['at'], tries))
        if DRY: continue
        done = lambda mid: rename(fid, 'done_%s~ig%s~%s.json' % (base, mid, at.astimezone(ZoneInfo('Europe/Kyiv')).date()))
        try:
            try: mid = ig_already(job, ig_account(job), at)   # и перед первой попыткой: ролик мог выйти другим путём (Business Suite)
            except Exception as e:
                if tries or manual: raise   # повтор без проверки ленты = риск дубля
                log('  лента не прочиталась, первая попытка идёт без сверки:', str(e)[:200]); mid = None
            if mid: log('  уже вышло, media', mid); done(mid); ok += 1; continue
            if not manual and (tries >= IG_TRIES or now - at > IG_LATE):
                log('  ОШИБКА: %s, публиковать не буду' % ('попытки кончились' if tries >= IG_TRIES else 'слот пропущен больше чем на 2 часа'))
                rename(fid, 'fail_%s.json' % base); err += 1; continue
            rename(fid, 'igtry%d~%s.json' % (tries + 1, base))
            done(ig_publish(job, files)); ok += 1
        except Exception as e:
            err += 1; log('  ОШИБКА, повтор при следующем запуске:', e); traceback.print_exc()
    return ok, err

def main():
    now = dt.datetime.now(dt.timezone.utc)
    roots = find_root()
    if not roots: log('Папки %s на Drive нет, публиковать нечего' % ROOT); return
    led = Ledger(sorted(roots)[0])
    folders = []
    for root in roots:
        queue = child(root, 'queue')
        if queue: folders += ls(queue['id'], " and mimeType = 'application/vnd.google-apps.folder'")
    log('Папок Publisher на Drive: %d, выпусков в очереди: %d' % (len(roots), len(folders)))
    kyiv = lambda t: t.astimezone(ZoneInfo('Europe/Kyiv')).date()
    release_days = set()   # дни выхода всех роликов (и готовых), чтобы понять «ближайший день»
    items = []   # (время выхода, папка, файлы, имя файла задания, задание)
    only = os.environ.get('ONLY_FOLDER')   # для тестов: обработать только одну папку выпуска
    for folder in folders:
        if only and folder['name'] != only: continue
        files = {f['name']: f for f in ls(folder['id'])}
        for n in files:
            if n.startswith('done_') and n.endswith('.json') and '~' in n:   # уже готовые: нужна только дата выхода
                p = n[:-5].split('~')
                try: release_days.add(dt.date.fromisoformat(p[2]) if len(p) >= 3 else kyiv(dt.datetime.fromisoformat(read_json(files[n]['id'])['at'].replace('Z', '+00:00'))))
                except Exception as e: log('  не понял дату', n, e)
                continue
            if n.endswith('.json') and (n.startswith(('job_', 'igtry')) or (n.startswith('fail_instagram') and os.environ.get('IG_RETRY_FAILED') == '1') or (n.startswith('up') and n.count('~') >= 2)):
                job = read_json(files[n]['id'])
                at = dt.datetime.fromisoformat(job['at'].replace('Z', '+00:00'))
                items.append((at, folder, files, n, job))
    items.sort(key=lambda x: x[0])
    ig_ok, ig_err = instagram_pass(items, now) if 'instagram' in ACC else (0, 0)
    try:   # Threads (официальный API, своим токеном); сбой здесь не должен мешать YouTube и Instagram
        import threads_pub
        th_ok, th_err = threads_pub.run_pass(items, now, DRY, log, rename, s3url)
        if th_ok or th_err: log('Threads: опубликовано %d, ошибок %d' % (th_ok, th_err))
        ig_err += th_err
    except Exception as e: ig_err += 1; log('ОШИБКА Threads:', e)
    try:   # X (официальный API); ключи и правила в x_pub.py
        import x_pub
        x_ok, x_err = x_pub.run_pass(items, now, DRY, log, rename, s3url)
        if x_ok or x_err: log('X: опубликовано %d, ошибок %d' % (x_ok, x_err))
        ig_err += x_err
    except Exception as e: ig_err += 1; log('ОШИБКА X:', e)
    if os.environ.get('IG_ONLY') == '1':   # частые запуски у слотов: только Instagram, квоту YouTube не трогаем
        log('Только Instagram: опубликовано %d, ошибок %d' % (ig_ok, ig_err))
        if ig_err: sys.exit(1)
        return
    items = [x for x in items if x[4].get('platform', 'youtube') == 'youtube']
    ok = err = wait = 0
    # Окно 09:00–10:00 Киев (правило Сергея 18.12): аналитика в 8:00 прошла, в 10:00 квота обнулится ->
    # весь остаток квоты на субтитры по очереди; видео и обложки ждут свежей квоты (запуск 10:15).
    kt = now.astimezone(ZoneInfo('Europe/Kyiv')).time()
    burn = dt.time(9, 0) <= kt < dt.time(10, 0) or os.environ.get('BURN') == '1'
    # 1) загрузить все новые видео (дёшево), ближайшие первыми
    for i, (at, folder, files, n, job) in enumerate(items):
        if not n.startswith('job_') or burn: continue
        if ok >= MAX_UPLOADS: log('  остальные видео загружу в следующий час'); break
        log('%s/%s: %s (выход %s)' % (folder['name'], n, job.get('title', '')[:60], job['at']))
        if job.get('platform', 'youtube') != 'youtube':
            log('  площадка пока не поддержана:', job.get('platform')); continue
        if DRY: continue
        try:
            vid, cover_ok = yt_upload(job, files, at, now, led)
            new = '%s0~%s~%s' % ('up' if cover_ok else 'upx', vid, n[4:])
            rename(files[n]['id'], new); files[new] = files[n]
            items[i] = (at, folder, files, new, job); ok += 1
        except (Quota, Exception) as e:
            if isinstance(e, Quota) or is_quota(e): log('  квота исчерпана, повтор в следующий час'); wait += 1; break
            err += 1; log('  ОШИБКА', e); traceback.print_exc(); rename(files[n]['id'], 'fail_' + n.split('_', 1)[1]) if not n.startswith('fail_') else None
        time.sleep(2)
    def state(n):
        k_s, vid, rest = n.split('~', 2)
        return vid, rest, not k_s.startswith('upx'), int(k_s.lstrip('upx'))
    def save(n, files, vid, rest, cover_ok, k, caps, job):
        new = ('done_%s~%s~%s.json' % (rest[:-5], vid, kyiv(dt.datetime.fromisoformat(job['at'].replace('Z', '+00:00'))))) if k >= len(caps) and cover_ok else '%s%d~%s~%s' % ('up' if cover_ok else 'upx', k, vid, rest)
        if new != n and not DRY: rename(files[n]['id'], new)
        if new.startswith('done_'): log('  %s: готово' % rest)
        return new
    ups = [i for i, x in enumerate(items) if x[3].startswith('up') and x[3].count('~') >= 2]
    left_jobs = sum(1 for x in items if x[3].startswith('job_') and x[4].get('platform', 'youtube') == 'youtube')
    # 2) обложки: только когда загружены все видео
    covers_left = 0
    for i in ups:
        at, folder, files, n, job = items[i]
        vid, rest, cover_ok, k = state(n)
        if cover_ok: continue
        urgent = at - now < dt.timedelta(hours=URGENT_H)
        if (left_jobs and not urgent) or (burn and not urgent) or led.left(True) < COST['thumb'] or DRY: covers_left += 1; continue
        log('%s/%s: обложка' % (folder['name'], rest))
        cover_ok = set_cover(job, files, vid, yt_accounts(job)[1], led)
        if not cover_ok: covers_left += 1
        items[i] = (at, folder, files, save(n, files, vid, rest, cover_ok, k, job.get('captions', []), job), job)
    # 3) субтитры: только ролики ближайшего дня выхода (и срочные), когда загружены все видео и обложки
    pend = [items[i] for i in ups if items[i][3].startswith('up') and state(items[i][3])[3] < len(items[i][4].get('captions', []))]
    today = kyiv(now)   # «ближайший день» = ближайший день выхода после сегодняшнего (сегодняшние уже готовы со вчера)
    day = min([d for d in release_days | {kyiv(x[0]) for x in items} if d > today], default=None)
    if day: log('Субтитры: ближайший день выхода %s%s' % (day, '' if not (left_jobs or covers_left) else ' (ждут загрузки видео/обложек)'))
    # Остаток сжигаем (субтитры дальше ближайшего дня, и резерв тоже) только в окне 08:30–10:00 Киев:
    # аналитика уже прошла, а в 10:00 квота всё равно обнулится. И только если новых видео/обложек не ждём.
    if burn: log('Окно 09:00–10:00: аналитика прошла, остаток квоты тратим на субтитры дальше по очереди')
    for at, folder, files, n, job in pend:
        vid, rest, cover_ok, k = state(n)
        caps = job.get('captions', [])
        urgent = (at - now < dt.timedelta(hours=URGENT_H)) or burn
        if not urgent and (left_jobs or covers_left or day is None or kyiv(at) > day): continue   # burn => urgent
        while k < len(caps):
            if led.left(urgent) < COST['caption']:
                log('  %s: субтитры подождут квоту (осталось %d)' % (rest, led.left(urgent))); break
            log('%s/%s: субтитры %s' % (folder['name'], rest, caps[k]['lang']))
            if DRY: k += 1; continue
            try: yt_caption(job, files, vid, caps[k], led); k += 1
            except Exception as e:
                if is_quota(e): led.full(); log('  квота YouTube исчерпана'); break
                log('  ВНИМАНИЕ субтитры %s пропущены: %s' % (caps[k]['lang'], e)); k += 1
        save(n, files, vid, rest, cover_ok, k, caps, job)
    log('Итог: загружено %d, ошибок %d, ждут квоту %d, квота %d/%d' % (ok, err, wait, led.used, QUOTA))
    if ig_ok or ig_err: log('Instagram: опубликовано %d, ошибок %d' % (ig_ok, ig_err))
    if err or ig_err: sys.exit(1)

if __name__ == '__main__':
    main()
