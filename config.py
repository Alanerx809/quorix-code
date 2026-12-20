"""Konfiguracja QuorixCode: ścieżki, ustawienia domyślne, zapis do quorix_config.json."""
import copy
import json
import os
from pathlib import Path

VERSION = "2.0.0"
ROOT = Path(__file__).resolve().parent
BASE_DIR = str(ROOT / "agent-space")          # workspace (piaskownica agenta)
SKILLS_DIR = ROOT / "skills"                  # skille .md
CHATS_DIR = ROOT / "chats"                    # zapisane czaty (.json)
CONFIG_PATH = ROOT / "quorix_config.json"
HISTORY_FILE = ROOT / ".quorix_history"

PRESETS = {
    "Precyzyjny (kod)": {"temperature": 0.1, "top_p": 0.8, "top_k": 20, "repeat_penalty": 1.05},
    "Zbalansowany":     {"temperature": 0.4, "top_p": 0.9, "top_k": 40, "repeat_penalty": 1.1},
    "Kreatywny":        {"temperature": 0.8, "top_p": 0.95, "top_k": 60, "repeat_penalty": 1.1},
}

DEFAULTS = {
    "provider": "ollama",
    "models": {"ollama": "qwen2.5-coder:7b"},
    "default_mode": "PLAN",
    "think": False,            # tryb myślenia (natywny albo przez <think>)
    "show_thinking": True,     # pokazuj tok myślenia w konsoli
    "web_enabled": True,       # narzędzia [WEB] i [FETCH]
    "auto_safe_cmds": True,    # bezpieczne komendy (dir, type, git status...) bez pytania
    "cmd_timeout": 60,
    "max_steps": 12,           # max. kroków narzędziowych na jedną wiadomość
    "remote_ctx": 32000,       # budżet kontekstu dla providerów zdalnych (tokeny)
    "remote_temperature": 0.2,
    "preset": "Precyzyjny (kod)",
    "ollama_options": {"num_ctx": 12288, "temperature": 0.2, "top_p": 0.8, "top_k": 20, "repeat_penalty": 1.05},
    "ollama_keep_alive": "10m",
    "active_skills": [],
    "providers": {},           # nadpisania: {"openai": {"api_key": "...", "base_url": "..."}}
}

CFG = {}


def _merge(base, over):
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config():
    data = {}
    if CONFIG_PATH.exists():
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    CFG.clear()
    CFG.update(_merge(DEFAULTS, data))
    for d in (BASE_DIR, SKILLS_DIR, CHATS_DIR):
        os.makedirs(d, exist_ok=True)


def save_config():
    try:
        CONFIG_PATH.write_text(json.dumps(CFG, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def apply_preset(name):
    if name in PRESETS:
        CFG["ollama_options"].update(PRESETS[name])
        CFG["preset"] = name
        save_config()


load_config()
