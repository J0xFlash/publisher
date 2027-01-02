"""X: публикация по расписанию через официальный X API v2, OAuth 2.0 (02.01.2027, Empires Edge, @beastsbattle). Зовёт publish.py.
Задание: {"platform": "x", "account": "empiresedge", "at": "...Z", "text": "...", "video": "video.mp4", "link": "ответ со ссылкой под постом", "reply_to": "id"}
Секреты репозитория: X_EE_CLIENT (client_id:client_secret), X_EE_SEED (первый refresh token), X_EE_KEY (ключ шифра, 32 байта base64).
X меняет refresh token при каждом продлении, поэтому последний лежит зашифрованным в ветке state (x_state.txt). Секреты кладёт ee\\social\\ee_x.py setup.
Имена файлов заданий как у Threads: job_ -> igtry1~ (до публикации) -> done_ | fail_. Каждый запрос платный, поэтому зря не ходим."""
import base64, datetime as dt, hashlib, json, os, time, traceback, urllib.error, urllib.parse, urllib.request, uuid
from zoneinfo import ZoneInfo
API = 'https://api.x.com/2/'
ACC = {'empiresedge': {'env': 'X_EE', 'username': ('beastsbattle', 'greenolorstudio')}}
EARLY, LATE, TRIES, PART = dt.timedelta(minutes=15), dt.timedelta(hours=2), 3, 4 * 1024 * 1024
norm = lambda t: ' '.join((t or '').split())

def http(method, url, headers, data=None, timeout=120):
    try: b = urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers, method=method), timeout=timeout).read()
    except urllib.error.HTTPError as e:
        raise RuntimeError('%s %s: HTTP %d %s' % (method, url.split('?')[0], e.code, e.read()[:400].decode('utf-8', 'replace'))) from None
    return json.loads(b) if b else {}

def call(method, path, token, body=None, **q):
    h = {'Authorization': 'Bearer ' + token, 'User-Agent': 'publisher'}
    if body is not None: h['Content-Type'] = 'application/json'
    return http(method, API + path + ('?' + urllib.parse.urlencode(q) if q else ''), h, None if body is None else json.dumps(body).encode())

# ---------- токен ----------
def box(env):
    from nacl.secret import SecretBox
    return SecretBox(base64.b64decode(os.environ[env + '_KEY']))
def gh(method, path, body=None):
    return http(method, 'https://api.github.com/repos/%s/contents/%s' % (os.environ['GITHUB_REPOSITORY'], path), {'Authorization': 'Bearer ' + os.environ['GITHUB_TOKEN'],
        'Accept': 'application/vnd.github+json', 'User-Agent': 'publisher'}, None if body is None else json.dumps(body).encode(), 30)
def load_state(env):
    seed = hashlib.sha256(os.environ[env + '_SEED'].encode()).hexdigest()   # новый seed после повторного setup важнее старого состояния
    try: f = gh('GET', 'x_state.txt?ref=state')
    except RuntimeError as e:
        if 'HTTP 404' in str(e): return {'seed': seed, 'refresh': os.environ[env + '_SEED']}, None
        raise
    try: s = json.loads(box(env).decrypt(base64.b64decode(base64.b64decode(f['content']))))
    except Exception: s = {}
    return (s if s.get('seed') == seed else {'seed': seed, 'refresh': os.environ[env + '_SEED']}), f['sha']
def save_state(env, s, sha):
    c = base64.b64encode(base64.b64encode(bytes(box(env).encrypt(json.dumps(s).encode())))).decode()
    return gh('PUT', 'x_state.txt', {'message': 'x state', 'branch': 'state', 'content': c, **({'sha': sha} if sha else {})})['content']['sha']
def renew(client, refresh):
    return http('POST', API + 'oauth2/token', {'Authorization': 'Basic ' + base64.b64encode(client.encode()).decode(), 'Content-Type': 'application/x-www-form-urlencoded',
        'User-Agent': 'publisher'}, urllib.parse.urlencode({'grant_type': 'refresh_token', 'refresh_token': refresh}).encode(), 60)
def account(name, log):
    a = ACC[name]; env = a['env']
    if not all(os.environ.get(env + k, '').strip() for k in ('_CLIENT', '_SEED', '_KEY')): return None
    s, sha = load_state(env)
    if s.get('exp', 0) < time.time() + 900:
        r = renew(os.environ[env + '_CLIENT'], s['refresh'])
        s.update(access=r['access_token'], exp=time.time() + r.get('expires_in', 7200), refresh=r.get('refresh_token', s['refresh']))
        for n in range(4):   # не сохранили: старый refresh уже мёртв, поэтому пробуем упорно и сразу, до публикации
            try: sha = save_state(env, s, sha); break
            except Exception as e:
                log('  состояние X не сохранилось, попытка %d: %s' % (n + 1, e)); time.sleep(5)
        else: log('  ОШИБКА: новый ключ X не сохранён, понадобится повторный вход (ee_x.bat setup)')
    if not s.get('uid'):
        me = call('GET', 'users/me', s['access'])['data']
        if me['username'].lower() not in a['username']: raise RuntimeError('ключ от чужого профиля: %s' % me['username'])
        s['uid'] = me['id']
        try: save_state(env, s, sha)
        except Exception as e: log('  id профиля не сохранился:', e)
    return s['uid'], s['access']

# ---------- публикация ----------
def upload(url, token, wait=5):
    data = urllib.request.urlopen(url, timeout=300).read()
    mid = call('POST', 'media/upload/initialize', token, {'media_type': 'video/mp4', 'total_bytes': len(data), 'media_category': 'tweet_video'})['data']['id']
    for i in range(0, len(data), PART):
        b = uuid.uuid4().hex.encode()
        body = (b'--' + b + b'\r\nContent-Disposition: form-data; name="segment_index"\r\n\r\n' + str(i // PART).encode() + b'\r\n--' + b +
                b'\r\nContent-Disposition: form-data; name="media"; filename="v.mp4"\r\nContent-Type: application/octet-stream\r\n\r\n' + data[i:i + PART] + b'\r\n--' + b + b'--\r\n')
        http('POST', API + 'media/upload/%s/append' % mid, {'Authorization': 'Bearer ' + token, 'User-Agent': 'publisher', 'Content-Type': 'multipart/form-data; boundary=' + b.decode()}, body, 300)
    st = call('POST', 'media/upload/%s/finalize' % mid, token)['data'].get('processing_info')
    for _ in range(60):
        if not st or st['state'] == 'succeeded': return mid
        if st['state'] == 'failed': raise RuntimeError('X не принял видео: %s' % st.get('error'))
        time.sleep(max(wait, st.get('check_after_secs', 0))); st = call('GET', 'media/upload', token, command='STATUS', media_id=mid)['data'].get('processing_info')
    raise RuntimeError('X не обработал видео вовремя')

def post(token, text, media=None, reply_to=None):
    b = {'text': text}
    if media: b['media'] = {'media_ids': [media]}
    if reply_to: b['reply'] = {'in_reply_to_tweet_id': str(reply_to)}
    return call('POST', 'tweets', token, b)['data']['id']

def already(text, uid, token, at):
    for m in call('GET', 'users/%s/tweets' % uid, token, max_results=10, **{'tweet.fields': 'created_at'}).get('data', []):
        t = norm(m['text'].rsplit('https://t.co/', 1)[0])   # X дописывает в конец ссылку на видео
        if t == norm(text) and dt.datetime.fromisoformat(m['created_at'].replace('Z', '+00:00')) > at - dt.timedelta(hours=1): return m['id']

def run_pass(items, now, dry, log, rename, s3url):
    ok = err = 0; accs = {}
    for at, folder, files, n, job in items:
        if job.get('platform') != 'x' or not n.startswith(('job_', 'igtry')) or (at - now > EARLY and not dry): continue
        fid = files[n]['id']; tries = int(n[5:].split('~')[0]) if n.startswith('igtry') else 0
        base = (n.split('~', 1)[1] if tries else n.split('_', 1)[1])[:-5]
        log('%s/%s: X (выход %s, попыток было %d)' % (folder['name'], n, job['at'], tries))
        try:
            name = job['account']
            if name not in accs: accs[name] = account(name, log)
            if not accs[name]: log('  нет ключей, пропускаю'); err += 1; continue
            uid, token = accs[name]; url = s3url(files[job['video']]['id']) if job.get('video') else None
            if dry:
                if url: urllib.request.urlopen(urllib.request.Request(url, headers={'Range': 'bytes=0-99'}), timeout=60).read()
                log('  проверка OK: ключ, видео и ссылка'); continue
            done = lambda mid, k='': rename(fid, 'done_%s~x%s%s~%s.json' % (base, mid, k, at.astimezone(ZoneInfo('Europe/Kyiv')).date()))
            mid = already(job['text'], uid, token, at) if tries else None
            if mid: log('  уже вышло', mid); done(mid); ok += 1; continue
            if tries >= TRIES or now - at > LATE:
                log('  ОШИБКА: попытки кончились или слот пропущен больше чем на 2 часа'); rename(fid, 'fail_%s.json' % base); err += 1; continue
            rename(fid, 'igtry%d~%s.json' % (tries + 1, base))
            mid = post(token, job['text'], upload(url, token) if url else None, job.get('reply_to'))
            log('  опубликовано в X', mid); ok += 1; k = ''
            if job.get('link'):
                try: post(token, job['link'], reply_to=mid)
                except Exception as e: k = '-nolink'; err += 1; log('  ОШИБКА: пост вышел, ответ со ссылкой нет:', e)
            done(mid, k)
        except Exception as e:
            err += 1; log('  ОШИБКА X, повтор при следующем запуске:', e); traceback.print_exc()
    return ok, err

# ---------- чтение упоминаний (workflow x_read) ----------
def pcbox(client):   # ключ, который есть и в облаке, и на ПК
    from nacl.secret import SecretBox
    return SecretBox(hashlib.sha256(('mentions' + client).encode()).digest())
def mentions(since, nonce, mode='', query=''):
    uid, token = account('empiresedge', print)
    f = {'tweet.fields': 'created_at,public_metrics'}
    if mode == 'own': r = call('GET', 'users/%s/tweets' % uid, token, max_results=20, exclude='replies,retweets', **f)   # цифры наших постов
    elif mode == 'search': r = call('GET', 'tweets/search/recent', token, query=query, max_results=50, sort_order='relevancy', expansions='author_id', **f, **{'user.fields': 'public_metrics'})   # чужие посты, до 25 центов
    else: r = call('GET', 'users/%s/mentions' % uid, token, max_results=25, expansions='author_id', **{'tweet.fields': 'created_at'}, **({'since_id': since} if since.isdigit() else {}))
    try: sha = gh('GET', 'x_mentions.txt?ref=state')['sha']
    except RuntimeError as e:
        if 'HTTP 404' not in str(e): raise
        sha = None
    c = base64.b64encode(base64.b64encode(bytes(pcbox(os.environ['X_EE_CLIENT']).encrypt(json.dumps({'nonce': nonce, 'data': r}).encode())))).decode()
    gh('PUT', 'x_mentions.txt', {'message': 'x mentions', 'branch': 'state', 'content': c, **({'sha': sha} if sha else {})})
    print('прочитано:', len(r.get('data', [])))

if __name__ == '__main__': mentions(*(os.environ.get(k, '') for k in ('SINCE', 'NONCE', 'MODE', 'QUERY')))
