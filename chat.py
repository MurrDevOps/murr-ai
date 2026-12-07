"""Чат с дообученной моделью в терминале.

Запуск:
    .venv\\Scripts\\python chat.py                      # базовая модель + адаптер из outputs/lora
    .venv\\Scripts\\python chat.py --no-adapter         # для сравнения: чистая базовая модель
    .venv\\Scripts\\python chat.py --merged outputs/model   # слитая модель после merge_lora.py

Команды в чате: /reset — начать диалог заново, /exit — выход.
"""
import argparse
from pathlib import Path

import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

import config


def load_model(model_dir, adapter_dir=None):
    kwargs = dict(dtype=torch.float16, device_map={"": 0})
    if config.CHAT_IN_4BIT:
        kwargs["quantization_config"] = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=torch.float16,
        )
    try:
        model = AutoModelForCausalLM.from_pretrained(model_dir, attn_implementation="sdpa", **kwargs)
    except Exception:
        model = AutoModelForCausalLM.from_pretrained(model_dir, **kwargs)
    if adapter_dir:
        model = PeftModel.from_pretrained(model, str(adapter_dir))
    model.eval()
    return model


def trim_history(messages, max_messages):
    """Оставляем system-сообщение и последние N реплик, чтобы влезать в контекст."""
    system = [m for m in messages if m["role"] == "system"]
    rest = [m for m in messages if m["role"] != "system"]
    return system + rest[-max_messages:]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--adapter", default=str(config.OUTPUT_DIR / "lora"), help="папка с LoRA-адаптером")
    parser.add_argument("--no-adapter", action="store_true", help="без адаптера (чистая база)")
    parser.add_argument("--merged", default=None, help="папка со слитой моделью вместо базы + адаптера")
    parser.add_argument("--system", default=config.SYSTEM_PROMPT, help="системный промпт ('' — без него)")
    parser.add_argument("--max-new-tokens", type=int, default=256)
    parser.add_argument("--history", type=int, default=12, help="сколько последних реплик помнить")
    args = parser.parse_args()

    tokenizer = AutoTokenizer.from_pretrained(args.merged or config.BASE_MODEL)
    if args.merged:
        model = load_model(args.merged)
    else:
        model = load_model(config.BASE_MODEL, None if args.no_adapter else Path(args.adapter))

    messages = []
    if args.system:
        messages.append({"role": "system", "content": args.system})
    print("Модель загружена. Пишите сообщение, /reset — новый диалог, /exit — выход.\n")

    while True:
        try:
            user = input("Вы: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not user:
            continue
        if user.lower() in ("/exit", "/quit", "выход"):
            break
        if user.lower() == "/reset":
            messages = [{"role": "system", "content": args.system}] if args.system else []
            print("* новый диалог *\n")
            continue

        messages.append({"role": "user", "content": user})
        history = trim_history(messages, args.history + 1)  # +1 под system
        prompt = tokenizer.apply_chat_template(
            history, tokenize=True, add_generation_prompt=True,
            enable_thinking=config.ENABLE_THINKING, return_dict=True, return_tensors="pt",
        ).to(model.device)

        with torch.no_grad():
            output = model.generate(
                **prompt,
                max_new_tokens=args.max_new_tokens,
                do_sample=True,
                temperature=0.8,
                top_p=0.9,
                repetition_penalty=1.1,
                pad_token_id=tokenizer.pad_token_id,
            )
        answer = tokenizer.decode(output[0][prompt["input_ids"].shape[1]:], skip_special_tokens=True).strip()
        messages.append({"role": "assistant", "content": answer})
        print(f"Модель: {answer}\n")


if __name__ == "__main__":
    main()
