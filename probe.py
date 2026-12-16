"""Отладка одного вызова: схема и ответ YOUTUBE_UPLOAD_CAPTION_TRACK на тестовом ролике (selftest)."""
import os, json, tempfile
from pathlib import Path
from composio import Composio
W = Path(tempfile.mkdtemp()); ACC = json.load(open('accounts.json'))
C = Composio(api_key=os.environ['COMPOSIO_API_KEY'], toolkit_versions={'youtube': '20261211_00'},
             dangerously_allow_auto_upload_download_files=True, file_upload_dirs=[str(W)], file_download_dir=str(W))
for s in ('YOUTUBE_UPLOAD_CAPTION_TRACK', 'YOUTUBE_UPDATE_THUMBNAIL'):
    print(s, json.dumps(C.tools.get_raw_composio_tool_by_slug(s).input_parameters, ensure_ascii=False)[:2500], flush=True)
srt = W / 'test.srt'; srt.write_text('1\n00:00:00,000 --> 00:00:02,500\nПроверка субтитров\n', encoding='utf-8')
for name in ('Русский', ''):
    r = C.tools.execute('YOUTUBE_UPLOAD_CAPTION_TRACK', {'videoId': os.environ.get('VID', 'VMPJy3HG5XI'), 'language': 'ru', 'name': name,
                        'isDraft': False, 'file': str(srt)}, connected_account_id=ACC['youtube']['bytindie'], user_id=ACC['user_id'])
    print('caption name=%r' % name, json.dumps(r if isinstance(r, dict) else r.model_dump(), ensure_ascii=False)[:1500], flush=True)
    if (r if isinstance(r, dict) else r.model_dump()).get('successful'): break
