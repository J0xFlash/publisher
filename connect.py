"""Начать подключение аккаунта в Composio: печатает ссылку, по которой нужно войти и дать доступ.
Вход: TK (toolkit: youtube / instagram), AUTH (id auth config; пусто = взять существующий или создать managed).
Запуск: Actions -> connect -> Run workflow. Ничего не удаляет."""
import os, json
from composio import Composio

c = Composio(api_key=os.environ['COMPOSIO_API_KEY'])
USER = json.load(open('accounts.json', encoding='utf-8'))['user_id']
tk = os.environ['TK'].strip()
auth = (os.environ.get('AUTH') or '').strip()

def dump(x): return x.model_dump() if hasattr(x, 'model_dump') else (x if isinstance(x, dict) else vars(x))

print('## auth configs', tk)
items = dump(c.auth_configs.list(toolkit_slug=tk)).get('items', [])
for a in items:
    print('-', a.get('id'), a.get('name'), a.get('auth_scheme'), 'managed' if a.get('is_composio_managed') else 'custom', a.get('status'))
if not auth:
    if items: auth = items[0]['id']
    else:
        a = dump(c.auth_configs.create(toolkit=tk, options={'type': 'use_composio_managed_auth'}))
        auth = a.get('id'); print('создан managed auth config', auth)
r = dump(c.connected_accounts.initiate(user_id=USER, auth_config_id=auth, allow_multiple=True))
print('\n## auth config', auth)
print('connected account (будет активен после входа):', r.get('id'))
print('LINK:', r.get('redirect_url') or r.get('redirectUrl'))
