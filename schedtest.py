"""Проверка отложки: тестовое задание в _selftest на +3 дня (public -> private+publishAt), прогон publish.py только по _selftest,
проверка статуса, затем снятие даты (ролик остаётся приватным, удалить в Studio)."""
import os, json, subprocess, datetime as dt
s = open('selftest.py', encoding='utf-8').read()
at = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=3)).replace(microsecond=0).strftime('%Y-%m-%dT%H:%M:%SZ')
s = s.replace("now = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')", "now = %r" % at).replace("'privacy': 'private'", "'privacy': 'public'")
s = s.replace("'title': 'selftest (удалить)'", "'title': 'schedtest (удалить)'")
exec(compile(s, 'selftest_mod', 'exec'))
subprocess.run(['python', 'publish.py'], env={**os.environ, 'ONLY_FOLDER': '_selftest'}, check=True)
import publish as P
q = P.child(P.child(sorted(P.find_root())[0], 'queue')['id'], '_selftest') or {}
names = [f['name'] for f in P.ls(q['id'])] if q else []
print('файлы _selftest:', names)
vids = [n.split('~')[1] if n.startswith('up') else n.rsplit('~', 1)[1][:-5] for n in names if n.startswith('up') or (n.startswith('done_') and '~' in n)]
acc = P.ACC['youtube']['bytindie']['extras']
for vid in vids:
    d = P.run(P.C, 'YOUTUBE_GET_VIDEO_DETAILS_BATCH', {'id': [vid], 'parts': ['status']}, acc)
    print('СТАТУС', vid, json.dumps([i.get('status') for i in d.get('items', [])], ensure_ascii=False))
    P.yt_status(vid, acc, {'privacyStatus': 'private', 'selfDeclaredMadeForKids': False}); print('дата снята, ролик приватный', vid)
