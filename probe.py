"""Отладка: отложка через proxy videos.update (status.publishAt) на тестовом ролике, затем отмена."""
import os, json, datetime as dt
from composio import Composio
ACC = json.load(open('accounts.json')); acc = ACC['youtube']['bytindie']['upload']
C = Composio(api_key=os.environ['COMPOSIO_API_KEY'])
vid = os.environ.get('VID', 'tBx3tRd2hAk')
def upd(status):
    r = C.tools.proxy(endpoint='https://www.googleapis.com/youtube/v3/videos', method='PUT', connected_account_id=acc, user_id=ACC['user_id'],
                      parameters=[{'name': 'part', 'value': 'status', 'type': 'query'}], body={'id': vid, 'status': status})
    print(json.dumps(r.model_dump() if hasattr(r, 'model_dump') else r, ensure_ascii=False, default=str)[:1500], flush=True)
at = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=3)).replace(microsecond=0).strftime('%Y-%m-%dT%H:%M:%SZ')
upd({'privacyStatus': 'private', 'publishAt': at, 'selfDeclaredMadeForKids': False})
upd({'privacyStatus': 'private', 'selfDeclaredMadeForKids': False})
