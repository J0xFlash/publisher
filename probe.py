"""Разовая правка 18.12: обложки S1-S7 выпуска 123 не встали (больше 2 МБ). Помечаем задания как 'обложка ждёт' (upx),
publish.py сам поставит их сжатыми в следующий запуск."""
import publish as P
q = P.child(sorted(P.find_root())[0], 'queue')
for root in P.find_root():
    qq = P.child(root, 'queue')
    f = qq and P.child(qq['id'], 'bytindie_123')
    if not f: continue
    for x in P.ls(f['id']):
        n = x['name']
        if n.startswith('done_S') and '~' in n and n.split('~')[0][5:] in ('S1', 'S2', 'S3', 'S4', 'S5', 'S6'):
            stem, vid = n[5:-5].split('~'); new = 'upx2~%s~%s.json' % (vid, stem)
        elif n.startswith('up') and not n.startswith('upx') and n.endswith('~S7.json'):
            new = 'upx' + n[2:]
        else: continue
        P.rename(x['id'], new); print(n, '->', new)
