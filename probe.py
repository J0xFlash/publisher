"""Отладка: схемы инструментов YouTube для отложенной публикации."""
import os, json
from composio import Composio
C = Composio(api_key=os.environ['COMPOSIO_API_KEY'], toolkit_versions={'youtube': '20261211_00'})
for t in C.tools.get_raw_composio_tools(toolkits=['youtube'], limit=300):
    if any(k in t.slug for k in ('UPLOAD_VIDEO', 'UPDATE_VIDEO', 'VIDEO_METADATA', 'CAPTION')):
        print('##', t.slug, json.dumps(t.input_parameters, ensure_ascii=False)[:3500], flush=True)
