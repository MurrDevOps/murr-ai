"""Собирает обучающий датасет с Hugging Face и пишет data/train.jsonl + data/val.jsonl.

Источники:
  - Den4ikAI/russian_dialogues_2 (MIT)          — многотурновые разговоры с форумов, живой стиль
  - Den4ikAI/russian_dialogues (MIT)            — пары вопрос-ответ, фильтр по relevance
  - pavelfedortsov/russian-colloquial-sft-50k   — разговорные переформулировки (CC-BY-NC: личное использование)
  - IlyaGusev/saiga_scored                      — качественные инструкции (фильтр по opus_score, только русский)

Каждая строка результата: {"messages": [{"role": ..., "content": ...}, ...]}.
Все диалоги начинаются с системного промпта из config.SYSTEM_PROMPT.

Запуск:  .venv\\Scripts\\python prepare_data.py
"""
import hashlib
import json
import random
import re

from datasets import load_dataset

import config

random.seed(42)

# Сколько примеров брать из каждого источника
TARGETS = {
    "dialogues_2": 15000,
    "dialogues_v1": 10000,
    "colloquial": 6000,
    "saiga": 8000,
}
VAL_SIZE = 500

IDENTITY_RE = re.compile(r"claude|anthropic|chatgpt|openai|gpt-?3|gpt-?4|gemini|deepseek|qwen|оны? — ии|являешься", re.I)
URL_RE = re.compile(r"https?://|www\.|\[url|t\.me/", re.I)


def as_messages(v):
    """Поле messages иногда приходит JSON-строкой, иногда списком."""
    if isinstance(v, str):
        v = json.loads(v)
    return v


ROLE_MAP = {"bot": "assistant", "gpt": "assistant", "model": "assistant", "human": "user"}


def norm_roles(msgs):
    """Приводит варианты ролей (bot/human/...) к стандартным user/assistant."""
    for m in msgs:
        if isinstance(m, dict) and m.get("role") in ROLE_MAP:
            m["role"] = ROLE_MAP[m["role"]]
    return msgs


def clean_dialog_from_utterances(utterances):
    """Список реплик -> диалог user/assistant, начинающийся с user и кончающийся assistant."""
    utterances = [str(u).strip() for u in utterances]
    utterances = [u for u in utterances if u]
    if len(utterances) < 2:
        return None
    if len(utterances) % 2 != 0:
        utterances = utterances[:-1]
    if any(URL_RE.search(u) for u in utterances):
        return None
    if len(min(utterances, key=len)) < 2:
        return None
    roles = ["user", "assistant"] * (len(utterances) // 2)
    return [{"role": r, "content": u[:1000]} for r, u in zip(roles, utterances)]


def from_dialogues_2(target):
    """Многотурновые разговоры: поле sample — JSON-строка со списком реплик."""
    out, scanned = [], 0
    ds = load_dataset("Den4ikAI/russian_dialogues_2", split="train", streaming=True)
    for row in ds:
        scanned += 1
        if scanned > 400_000 or len(out) >= target:
            break
        try:
            utt = as_messages(row.get("sample"))
        except json.JSONDecodeError:
            continue
        if not isinstance(utt, list) or not (2 <= len(utt) <= 12):
            continue
        total = sum(len(str(u)) for u in utt)
        if not (40 <= total <= 3000):  # слишком короткие и слишком длинные не нужны
            continue
        dlg = clean_dialog_from_utterances(utt)
        if dlg:
            out.append(dlg)
    print(f"dialogues_2: {len(out)} диалогов из {scanned} строк")
    return out


def from_dialogues_v1(target):
    """Пары вопрос-ответ с фильтром relevance==1."""
    out, scanned = [], 0
    seen = set()
    ds = load_dataset("Den4ikAI/russian_dialogues", split="train", streaming=True)
    for row in ds:
        scanned += 1
        if scanned > 300_000 or len(out) >= target:
            break
        q, a = str(row.get("question") or "").strip(), str(row.get("answer") or "").strip()
        rel = row.get("relevance")
        rel = int(rel) if rel is not None and str(rel).isdigit() else 0
        if rel != 1:
            continue
        if not (5 <= len(q) <= 300 and 2 <= len(a) <= 600):
            continue
        if URL_RE.search(q) or URL_RE.search(a):
            continue
        key = hashlib.md5((q.lower() + "|" + a.lower()).encode()).hexdigest()
        if key in seen:
            continue
        seen.add(key)
        out.append([
            {"role": "user", "content": q},
            {"role": "assistant", "content": a},
        ])
    print(f"dialogues_v1: {len(out)} пар из {scanned} строк")
    return out


def from_colloquial(target):
    """Разговорные переформулировки: messages = [user, assistant]."""
    out = []
    ds = load_dataset(
        "json",
        data_files="hf://datasets/pavelfedortsov/russian-colloquial-sft-50k/russian_colloquial_sft.jsonl",
        split="train",
    )
    for row in ds:
        if len(out) >= target:
            break
        try:
            msgs = as_messages(row["messages"])
        except (KeyError, json.JSONDecodeError):
            continue
        if not isinstance(msgs, list) or len(msgs) < 2:
            continue
        if msgs[0].get("role") != "user" or msgs[1].get("role") != "assistant":
            continue
        u, a = msgs[0]["content"], msgs[1]["content"]
        if not (20 <= len(u) <= 800 and 10 <= len(a) <= 800):
            continue
        out.append([
            {"role": "user", "content": u},
            {"role": "assistant", "content": a},
        ])
    print(f"colloquial: {len(out)} примеров")
    return out


def from_saiga(target):
    """Качественные инструкции: только русский, opus_score>=8, без чужих «личностей»."""
    out = []
    ds = load_dataset("IlyaGusev/saiga_scored", split="train")
    for row in ds:
        if len(out) >= target:
            break
        lang = str(row.get("language") or "")
        score = str(row.get("opus_score") or "0")
        if not score.isdigit() or int(score) < 8:
            continue
        if "Russian" not in lang:
            continue
        if str(row.get("is_bad_by_regex")).lower() == "true":
            continue
        try:
            msgs = as_messages(row["messages"])
        except (KeyError, json.JSONDecodeError):
            continue
        if not isinstance(msgs, list) or len(msgs) < 2 or len(msgs) > 8:
            continue
        msgs = norm_roles(msgs)
        if any(IDENTITY_RE.search(str(m.get("content", ""))) for m in msgs):
            continue  # промпты вида «Ты — Claude» учат модель врать про себя
        roles = [m.get("role") for m in msgs]
        if roles[0] == "system":
            msgs = msgs[1:]
        if not msgs or msgs[0].get("role") != "user" or msgs[-1].get("role") != "assistant":
            continue
        out.append(msgs[:6])
    print(f"saiga: {len(out)} примеров")
    return out


def main():
    dialogs = []
    for dlg in from_dialogues_2(TARGETS["dialogues_2"]):
        dialogs.append(("dialogues_2", dlg))
    for dlg in from_dialogues_v1(TARGETS["dialogues_v1"]):
        dialogs.append(("dialogues_v1", dlg))
    for dlg in from_colloquial(TARGETS["colloquial"]):
        dialogs.append(("colloquial", dlg))
    for dlg in from_saiga(TARGETS["saiga"]):
        dialogs.append(("saiga", dlg))

    if not dialogs:
        raise SystemExit("Ни одного примера не собрано — проверьте интернет/доступ к HF")

    # Дедупликация по содержимому и вставка системного промпта
    seen, final = set(), []
    for source, dlg in dialogs:
        body = json.dumps(dlg, ensure_ascii=False)
        key = hashlib.md5(body.lower().encode()).hexdigest()
        if key in seen:
            continue
        seen.add(key)
        messages = [{"role": "system", "content": config.SYSTEM_PROMPT}] + dlg
        final.append({"source": source, "messages": messages})

    random.shuffle(final)
    val = final[:VAL_SIZE]
    train = final[VAL_SIZE:]

    config.DATA_DIR.mkdir(exist_ok=True)
    for name, rows in (("train.jsonl", train), ("val.jsonl", val)):
        with open(config.DATA_DIR / name, "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")

    counts = {}
    for r in final:
        counts[r["source"]] = counts.get(r["source"], 0) + 1
    print("\nИтого:", json.dumps(counts, ensure_ascii=False))
    print(f"train={len(train)}, val={len(val)} -> {config.DATA_DIR}")
    print("\nПример из train:")
    print(json.dumps(train[0], ensure_ascii=False, indent=1)[:1200])


if __name__ == "__main__":
    main()
