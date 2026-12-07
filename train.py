"""Дообучение чат-модели методом QLoRA (LoRA поверх 4-битной базы).

Формат данных — data/train.jsonl и data/val.jsonl, каждая строка:
    {"messages": [{"role": "system"|"user"|"assistant", "content": "..."}, ...]}

Запуск:
    .venv\\Scripts\\python train.py                 # полное обучение
    .venv\\Scripts\\python train.py --smoke         # проверка на 64 примерах (~5 минут)
    .venv\\Scripts\\python train.py --max-examples 2000
"""
import argparse
import json

import torch
from datasets import Dataset
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
from transformers import (
    AutoModelForCausalLM,
    AutoTokenizer,
    BitsAndBytesConfig,
    DataCollatorForSeq2Seq,
    Trainer,
    TrainingArguments,
)

import config


def load_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def tokenize_dialog(messages, tokenizer, max_len):
    """Собирает input_ids диалога и labels: -100 везде, кроме ответов ассистента.

    Каждое сообщение токенизуется через chat_template модели, поэтому код работает
    с любой моделью, у которой есть chat_template (Qwen, Llama, Gemma, ...).
    """
    while messages and messages[-1]["role"] != "assistant":
        messages = messages[:-1]  # незаконченный хвост диалога не нужен

    segments = []  # (токены сообщения, это ответ ассистента?)
    for i, msg in enumerate(messages):
        is_assistant = msg["role"] == "assistant"
        if i == 0:
            prefix = []  # перед первым сообщением ничего нет (в transformers 5 пустой шаблон запрещён)
        else:
            prefix = tokenizer.apply_chat_template(
                messages[:i], tokenize=True,
                add_generation_prompt=is_assistant,
                enable_thinking=config.ENABLE_THINKING,
                return_dict=True,
            )["input_ids"]
        full = tokenizer.apply_chat_template(
            messages[:i + 1], tokenize=True, add_generation_prompt=False,
            enable_thinking=config.ENABLE_THINKING,
            return_dict=True,
        )["input_ids"]
        segments.append((full[len(prefix):], is_assistant))

    # Слишком длинный диалог режем с конца, оставляя хотя бы один ответ ассистента.
    while len(segments) > 1 and (
        sum(len(seg) for seg, _ in segments) > max_len or not any(a for _, a in segments)
    ):
        segments.pop()
    if not any(a for _, a in segments):
        return None

    ids, labels = [], []
    for seg, is_assistant in segments:
        ids.extend(seg)
        labels.extend(seg if is_assistant else [-100] * len(seg))
    if len(ids) > max_len:
        return None
    return {"input_ids": ids, "labels": labels, "length": len(ids)}


def build_dataset(path, tokenizer, max_len, max_examples=None):
    rows = load_jsonl(path)
    if max_examples:
        rows = rows[:max_examples]
    examples = []
    for row in rows:
        example = tokenize_dialog(row["messages"], tokenizer, max_len)
        if example:
            examples.append(example)
    return Dataset.from_list(examples)


def load_model_and_tokenizer():
    tokenizer = AutoTokenizer.from_pretrained(config.BASE_MODEL)
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token = tokenizer.eos_token

    kwargs = dict(dtype=torch.float16, device_map={"": 0})
    if config.LOAD_IN_4BIT:
        kwargs["quantization_config"] = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=torch.float16,
        )
    try:
        model = AutoModelForCausalLM.from_pretrained(config.BASE_MODEL, attn_implementation="sdpa", **kwargs)
    except Exception:  # на старых драйверах sdpa может не собраться — падаем на обычное внимание
        model = AutoModelForCausalLM.from_pretrained(config.BASE_MODEL, **kwargs)
    return model, tokenizer


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-examples", type=int, default=None, help="взять только первые N примеров")
    parser.add_argument("--epochs", type=float, default=config.EPOCHS)
    parser.add_argument("--smoke", action="store_true", help="быстрая проверка пайплайна на 64 примерах")
    args = parser.parse_args()

    model, tokenizer = load_model_and_tokenizer()
    if config.LOAD_IN_4BIT:
        gc_kwargs = {"use_reentrant": False} if config.GRADIENT_CHECKPOINTING else None
        model = prepare_model_for_kbit_training(
            model,
            use_gradient_checkpointing=config.GRADIENT_CHECKPOINTING,
            gradient_checkpointing_kwargs=gc_kwargs,
        )
    elif config.GRADIENT_CHECKPOINTING:
        model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    model.config.use_cache = False

    model = get_peft_model(model, LoraConfig(
        task_type="CAUSAL_LM",
        r=config.LORA_R,
        lora_alpha=config.LORA_ALPHA,
        lora_dropout=config.LORA_DROPOUT,
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
    ))
    model.print_trainable_parameters()

    max_examples = 64 if args.smoke else args.max_examples
    train_ds = build_dataset(config.DATA_DIR / "train.jsonl", tokenizer, config.MAX_LEN, max_examples)
    val_ds = build_dataset(config.DATA_DIR / "val.jsonl", tokenizer, config.MAX_LEN, 40)
    print(f"Примеров: train={len(train_ds)}, val={len(val_ds)}")

    # Контроль: показываем, какие именно токены пойдут в loss для первого примера
    first = train_ds[0]
    target = [t for t in first["labels"] if t != -100]
    print("--- Первый пример, что учится предсказывать модель ---")
    print(tokenizer.decode(target))

    steps_per_epoch = max(1, len(train_ds) // (config.BATCH_SIZE * config.GRAD_ACCUM))
    total_steps = max(1, int(steps_per_epoch * args.epochs))
    warmup_steps = max(5, int(total_steps * 0.03))
    training_args = TrainingArguments(
        output_dir=str(config.OUTPUT_DIR / "runs"),
        per_device_train_batch_size=config.BATCH_SIZE,
        gradient_accumulation_steps=config.GRAD_ACCUM,
        num_train_epochs=args.epochs,
        learning_rate=config.LR,
        lr_scheduler_type="cosine",
        warmup_steps=warmup_steps,
        weight_decay=0.0,
        logging_steps=10,
        fp16=True,
        gradient_checkpointing=config.GRADIENT_CHECKPOINTING,
        gradient_checkpointing_kwargs={"use_reentrant": False} if config.GRADIENT_CHECKPOINTING else None,
        eval_strategy="steps",
        eval_steps=200,
        prediction_loss_only=True,
        per_device_eval_batch_size=1,
        save_strategy="steps",
        save_steps=100,
        save_total_limit=2,
        dataloader_num_workers=0,
        report_to="none",
        seed=42,
    )

    trainer = Trainer(
        model=model,
        args=training_args,
        train_dataset=train_ds,
        eval_dataset=val_ds,
        data_collator=DataCollatorForSeq2Seq(tokenizer, padding=True, label_pad_token_id=-100, pad_to_multiple_of=8),
        processing_class=tokenizer,
    )
    trainer.train()

    adapter_dir = config.OUTPUT_DIR / "lora"
    trainer.save_model(str(adapter_dir))
    tokenizer.save_pretrained(str(adapter_dir))
    print(f"\nГотово. Адаптер сохранён в {adapter_dir}. Чат: .venv\\Scripts\\python chat.py")


if __name__ == "__main__":
    main()
