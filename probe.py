"""Проверка выхода по отложке: статус, субтитры, обложка."""
import os, json
from composio import Composio
ACC = json.load(open('accounts.json')); acc = ACC['youtube']['bytindie']['extras']
C = Composio(api_key=os.environ['COMPOSIO_API_KEY'], toolkit_versions={'youtube': '20261211_00'})
ids = os.environ.get('VIDS', 'TWxpplardQg,12zO2tnMTmA,dGVp1Ph9DyI,JWf1dfhN808').split(',')
r = C.tools.execute('YOUTUBE_GET_VIDEO_DETAILS_BATCH', {'id': ids, 'parts': ['status', 'snippet', 'contentDetails']}, connected_account_id=acc, user_id=ACC['user_id'])
r = r if isinstance(r, dict) else r.model_dump()
for it in (r.get('data') or {}).get('items', []):
    print('VIDEO', it['id'], it['status'].get('privacyStatus'), it['status'].get('publishAt'), 'caption=', it.get('contentDetails', {}).get('caption'),
          'thumb=', sorted((it['snippet'].get('thumbnails') or {}).keys()), it['snippet']['thumbnails'].get('maxres', it['snippet']['thumbnails'].get('high', {})).get('url'), flush=True)
for v in ids[:1]:
    c = C.tools.execute('YOUTUBE_LIST_CAPTION_TRACK', {'video_id': v, 'part': 'snippet'}, connected_account_id=acc, user_id=ACC['user_id'])
    c = c if isinstance(c, dict) else c.model_dump()
    print('CAPS', v, [(x['snippet']['language'], x['snippet'].get('trackKind'), x['snippet'].get('name')) for x in (c.get('data') or {}).get('items', [])], flush=True)
