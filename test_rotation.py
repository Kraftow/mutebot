import ast, asyncio, contextlib, contextvars, os, tempfile, time, types
src = open("mute_bot.py", encoding="utf-8").read()
tree = ast.parse(src)
want = {"sync_provider_keys", "prov_global_ready", "ai_key_attempts", "_ask_ai_once", "_ask_with_key", "auth_headers", "provider_slot"}
funcs = [ast.get_source_segment(src, n) for n in tree.body
         if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in want]
os.chdir(tempfile.mkdtemp())
from keypool import KeyPool, QUOTA_WORDS
import keypool
log = []
class Resp:
    def __init__(s, status, data): s.status, s._d = status, data
    async def json(s, content_type=None): return s._d
    async def __aenter__(s): return s
    async def __aexit__(s, *a): pass
SCRIPT = {}   # key -> (status, data)
class Sess:
    async def __aenter__(s): return s
    async def __aexit__(s, *a): pass
    def post(s, url, json=None, headers=None, timeout=None):
        k = headers["Authorization"].split()[-1]; log.append(k)
        return Resp(*SCRIPT[k])
aiohttp = types.SimpleNamespace(ClientSession=Sess, ClientTimeout=lambda total: None, ClientError=Exception)
ok = lambda t: (200, {"choices": [{"message": {"content": t}}], "usage": {"total_tokens": 42}})
AI_PROVIDERS = {"main": {"label": "G", "env": "AI_API_KEY", "url": "u", "key": "ENVKEY", "model": "m"},
                "opus": {"label": "O", "env": "OPUS_API_KEY", "url": "u", "key": None, "model": "m"}}
ENV_KEYS = {"main": "ENVKEY", "opus": None}
ADMIN_IDS = {1}
ai_choice = {}; ai_model_used = contextvars.ContextVar("m", default="")
_skip_pick = contextvars.ContextVar("s", default=False)
ai_last_status = contextvars.ContextVar("st", default=None); ai_last_tokens = contextvars.ContextVar("t", default=0)
KEY_RETRY_CODES = (401, 403, 429, 500, 502, 503, 504)
key_pool = KeyPool("kp.json")
g = dict(globals())
g.update(free_limit_error=lambda u: None, user_ai_pick=lambda u: None, ai_for=lambda t: ("main", dict(AI_PROVIDERS["main"])),
         has_full_ai=lambda u: False, is_panel_admin=lambda u: False, record_usage=lambda *a: None,
         opus_track=lambda *a: None, contextlib=contextlib, asyncio=asyncio)
exec("\n".join(funcs), g)
ask = g["_ask_ai_once"]
run = lambda uid=7: asyncio.run(ask([{"role": "user", "content": "hi"}], "sys", uid))

a = key_pool.add("main", "KEY-A-global", 1, "global"); b = key_pool.add("main", "KEY-B-global", 1, "global")
p = key_pool.add("main", "KEY-P-personal", 1, "personal")
g["sync_provider_keys"]()
# 1) обычный пользователь: A и B по очереди, личный не трогаем
SCRIPT.update({"KEY-A-global": (429, {"error": {"message": "Rate limit"}}), "KEY-B-global": ok("ответ от B"), "ENVKEY": ok("env")})
assert run(7) == "ответ от B" and log == ["KEY-A-global", "KEY-B-global"], log
assert key_pool.get(a["id"])["cool_until"] > time.time()      # A на паузе
# 2) следующий запрос сразу идёт на B, A пропускается
log.clear(); assert run(7) == "ответ от B" and log == ["KEY-B-global"], log
# 3) главный админ: личный ключ первым
log.clear(); SCRIPT["KEY-P-personal"] = ok("личный"); assert run(1) == "личный" and log == ["KEY-P-personal"], log
# 4) всё лимитит -> в конце ключ из Render
log.clear(); SCRIPT.update({"KEY-B-global": (429, {"error": "quota exceeded"}), "KEY-P-personal": (429, {"error": "x"})})
assert run(1) == "env" and log == ["KEY-P-personal", "KEY-B-global", "ENVKEY"], log
assert key_pool.get(b["id"])["cool_until"] - time.time() > 3600   # квота -> долгая пауза
# 5) 400 — ошибка не из-за ключа, дальше не идём
key_pool.reset_cooldowns(); log.clear()
SCRIPT["KEY-A-global"] = (400, {"error": {"message": "bad request"}}); SCRIPT["KEY-B-global"] = ok("B")
r = run(7); assert r.startswith("⚠️") and log == ["KEY-A-global"] and key_pool.get(a["id"])["cool_until"] == 0, (r, log)
# 6) 401 -> ключ отключён, остальные работают
log.clear(); SCRIPT["KEY-A-global"] = (401, {"error": "invalid key"}); assert run(7) == "B"
assert key_pool.get(a["id"])["enabled"] is False
# 7) всё мертво и ключа из Render нет -> понятное сообщение
ENV_KEYS["main"] = None; g["ENV_KEYS"]["main"] = None
for k in key_pool.keys: k["enabled"] = False
r = run(7); assert "Нет доступных API-ключей" in r, r
print("OK: ротация ключей работает")
