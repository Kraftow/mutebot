import ast, asyncio, os, tempfile, types
src = open("mute_bot.py", encoding="utf-8").read()
tree = ast.parse(src)
want = {"_cc_keys_payload", "_cc_key_probe", "_cc_keyact"}
segs = [ast.get_source_segment(src, n) for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in want]
segs.append("PROBE_TEXT = " + ast.get_source_segment(src, next(n for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "PROBE_TEXT").value))
os.chdir(tempfile.mkdtemp())
from keypool import KeyPool
class Sess:
    async def __aenter__(s): return s
    async def __aexit__(s, *a): pass
aiohttp = types.SimpleNamespace(ClientSession=Sess)
PROBE = {}
async def probe_model(sess, cfg, pid, model): return PROBE.get(cfg["key"], "ok")
AI_PROVIDERS = {"gemini": {"label": "G", "model": "gm", "key": None}, "main": {"label": "Groq", "model": "m", "key": "E"}}
ENV_KEYS = {"gemini": None, "main": "E"}
key_pool = KeyPool("kp.json")
g = dict(globals()); exec("\n".join(segs), g)
act = lambda uid, a, **b: asyncio.run(g["_cc_keyact"](uid, a, b))

r = act(1, "key_add", pid="gemini", key="AIza-aaaaaaaa", label="основной"); assert r["ok"] and len(r["keys"]) == 1, r
gid = r["added"]
r = act(1, "key_add", pid="gemini", key="AIza-bbbbbbbb", scope="personal", label="мой"); pid1 = r["added"]
r = act(2, "key_add", pid="gemini", key="AIza-cccccccc", scope="personal"); pid2 = r["added"]
# приватность: админ 1 не видит личный ключ админа 2 и не может его трогать
v = g["_cc_keys_payload"](1)["keys"]; assert len(v) == 2 and all(k["id"] != pid2 for k in v)
assert not act(1, "key_del", id=pid2)["ok"] and not act(1, "key_toggle", id=pid2, enabled=False)["ok"]
# общий ключ может менять любой главный
assert act(2, "key_toggle", id=gid, enabled=False)["ok"] and key_pool.get(gid)["enabled"] is False
# ключ целиком никогда не уходит в ответ
assert "AIza-aaaaaaaa" not in str(act(1, "key_edit", id=gid, label="новый", model="gm-pro"))
assert key_pool.get(gid)["label"] == "новый" and key_pool.get(gid)["model"] == "gm-pro"
# невалидный ключ и неверный провайдер
PROBE["AIza-badbadbad"] = "auth"
assert "не принял" in act(1, "key_add", pid="gemini", key="AIza-badbadbad")["error"]
assert not act(1, "key_add", pid="zzz", key="AIza-ddddddd")["ok"]
assert not act(1, "key_add", pid="gemini", key="short")["ok"]
assert not act(1, "key_add", pid="gemini", key="AIza-aaaaaaaa")["ok"]            # дубликат
# проверка: auth -> ключ отключается, ok -> работает
PROBE["AIza-bbbbbbbb"] = "auth"; assert "не принят" in act(1, "key_test", id=pid1)["msg"] and key_pool.get(pid1)["enabled"] is False
PROBE["AIza-bbbbbbbb"] = "bad"; assert "лимит" in act(1, "key_test", id=pid1)["msg"]
# предупреждение при "bad" на добавлении, ключ всё равно добавляется
PROBE["AIza-eeeeeeee"] = "bad"; assert "не отвечает" in act(1, "key_add", pid="gemini", key="AIza-eeeeeeee")["msg"]
# сброс пауз и удаление
key_pool.mark_fail(gid, 429, "rate"); assert "1" in act(1, "key_reset")["msg"]
assert act(1, "key_del", id=gid)["ok"] and key_pool.get(gid) is None
assert [p["pid"] for p in g["_cc_keys_payload"](1)["providers"]] == ["gemini", "main"]
print("OK: API ключей работает")
