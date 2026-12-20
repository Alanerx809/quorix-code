"""Zapis i odczyt czatów (JSON w folderze chats/)."""
import json
import time

from config import CHATS_DIR

KEYS = ("id", "title", "mode", "project_path", "history", "created")


def new_id():
    return time.strftime("%Y%m%d-%H%M%S")


def save(chat):
    if not chat.get("id") or not chat.get("history"):
        return
    data = {k: chat.get(k) for k in KEYS}
    data["updated"] = time.time()
    try:
        (CHATS_DIR / f"{chat['id']}.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


def list_chats():
    items = []
    for p in CHATS_DIR.glob("*.json"):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            items.append({"id": d["id"], "title": d.get("title") or "(bez tytułu)",
                          "mode": d.get("mode", "?"), "project": d.get("project_path"),
                          "updated": d.get("updated", 0), "messages": len(d.get("history", []))})
        except Exception:
            continue
    return sorted(items, key=lambda x: x["updated"], reverse=True)


def load(chat_id):
    return json.loads((CHATS_DIR / f"{chat_id}.json").read_text(encoding="utf-8"))


def delete(chat_id):
    try:
        (CHATS_DIR / f"{chat_id}.json").unlink()
    except Exception:
        pass
