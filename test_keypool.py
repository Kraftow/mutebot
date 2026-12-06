import os, tempfile, time
from keypool import KeyPool, mask
p = os.path.join(tempfile.mkdtemp(), "kp.json")
changes = []
kp = KeyPool(p, on_change=lambda: changes.append(1))
a = kp.add("gemini", "AIza-global-111111", 1, "global", "общий 1")
b = kp.add("gemini", "AIza-global-222222", 1, "global", "общий 2")
c = kp.add("gemini", "AIza-personal-3333", 1, "personal", "мой")
d = kp.add("gemini", "AIza-model-only-444", 1, "global", "только pro", model="gemini-pro")
assert len(changes) == 4
# дубликат
try: kp.add("gemini", "AIza-global-111111", 1, "global"); assert 0
except ValueError: pass
# очередь: админ видит личный первым, чужой — нет
q = kp.candidates("gemini", 1, "gemini-flash", is_main=True)
assert [k["id"] for k in q][0] == c["id"] and d["id"] not in [k["id"] for k in q]
q2 = kp.candidates("gemini", 2, "gemini-flash", is_main=False)
assert c["id"] not in [k["id"] for k in q2] and len(q2) == 2
# ключ под модель идёт первым для своей модели
assert kp.candidates("gemini", 5, "gemini-pro")[0]["id"] == d["id"]
# 429 -> охлаждение, следующий ключ
assert kp.mark_fail(c["id"], 429, "Rate limit") == "rate"
assert c["id"] not in [k["id"] for k in kp.candidates("gemini", 1, "x", True)]
# квота -> долгое охлаждение
assert kp.mark_fail(a["id"], 429, "You exceeded your current quota") == "quota"
assert kp.get(a["id"])["cool_until"] - time.time() > 3600
# 401 -> отключён
assert kp.mark_fail(b["id"], 401, "invalid api key") == "dead" and not kp.get(b["id"])["enabled"]
# 403 с quota — не «мёртвый»
assert kp.mark_fail(d["id"], 403, "billing quota") == "quota" and kp.get(d["id"])["enabled"]
assert kp.candidates("gemini", 1, "x", True) == []
# ручное включение снимает блок
kp.update(b["id"], enabled=True); assert len(kp.candidates("gemini", 1, "x", True)) == 1
assert kp.reset_cooldowns("gemini") >= 1 and len(kp.candidates("gemini", 1, "x", True)) >= 3
# round-robin: после успеха ключ уходит в конец
first = kp.candidates("gemini", 9, "x")[0]; kp.mark_ok(first["id"], 100)
assert kp.candidates("gemini", 9, "x")[-1]["id"] == first["id"]
# перезагрузка с диска и права файла
kp2 = KeyPool(p); assert len(kp2.keys) == 4 and oct(os.stat(p).st_mode)[-3:] == "600"
# UI: маскировка и приватность
v = kp.view(2, False); assert v == [] 
v = kp.view(1, True); assert all("global-" not in x["key"] for x in v) and len(v) == 4
assert mask("AIza-global-111111") == "AIza…1111"
# восстановление из копии — только недостающее
kp3 = KeyPool(os.path.join(tempfile.mkdtemp(), "x.json")); kp3.import_state(kp.export())
assert len(kp3.keys) == 4 and not kp3.import_state(kp.export())
print("OK: все тесты пула прошли")
