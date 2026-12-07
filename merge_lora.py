"""Сливает LoRA-адаптер с базовой моделью в одну обычную модель (fp16).

Результат — папка outputs/model: обычная модель без peft/bitsandbytes, которую можно
открыть в transformers, конвертировать в GGUF для llama.cpp / LM Studio / Ollama.

Запуск:  .venv\\Scripts\\python merge_lora.py
"""
import config
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer


def main():
    adapter_dir = config.OUTPUT_DIR / "lora"
    out_dir = config.OUTPUT_DIR / "model"
    print(f"Загружаю базу {config.BASE_MODEL} на CPU...")
    model = AutoModelForCausalLM.from_pretrained(config.BASE_MODEL, dtype="float16", device_map="cpu")
    print(f"Применяю адаптер {adapter_dir}...")
    model = PeftModel.from_pretrained(model, str(adapter_dir))
    model = model.merge_and_unload()
    model.save_pretrained(str(out_dir), safe_serialization=True)
    AutoTokenizer.from_pretrained(config.BASE_MODEL).save_pretrained(str(out_dir))
    print(f"Готово: {out_dir}")


if __name__ == "__main__":
    main()
