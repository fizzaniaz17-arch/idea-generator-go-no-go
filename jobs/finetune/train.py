import argparse
import hashlib
import json
import math
import random
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jobs.finetune.modeling import (
    DIMENSIONS,
    PROJECT_ROOT,
    make_prompt,
    resolve_workspace_path,
    target_json,
)
from jobs.finetune.prepare_dataset import (
    MINIMUM_HUMAN_CHECKED_TEST_EXAMPLES,
    load_examples,
)


def _idea_split(
    examples: list[dict[str, Any]],
    *,
    seed: int,
    validation_fraction: float,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str], list[str]]:
    if not 0 < validation_fraction < 1:
        raise ValueError("validation_fraction must be greater than 0 and less than 1")
    idea_ids = sorted({row["idea_id"] for row in examples})
    if len(idea_ids) < 2:
        raise ValueError("at least two distinct idea_id values are required for validation")
    random.Random(seed).shuffle(idea_ids)
    validation_count = min(
        len(idea_ids) - 1,
        max(1, math.ceil(len(idea_ids) * validation_fraction)),
    )
    validation_ids = sorted(idea_ids[:validation_count])
    training_ids = sorted(idea_ids[validation_count:])
    validation_set = set(validation_ids)
    fit_rows = [row for row in examples if row["idea_id"] not in validation_set]
    validation_rows = [row for row in examples if row["idea_id"] in validation_set]
    for split_name, split in (("fit", fit_rows), ("validation", validation_rows)):
        dimensions = {row["dimension"] for row in split}
        if dimensions != set(DIMENSIONS):
            raise ValueError(
                f"{split_name} split is missing dimensions: "
                + ", ".join(sorted(set(DIMENSIONS) - dimensions))
            )
    return fit_rows, validation_rows, training_ids, validation_ids


def _encode_rows(
    examples: list[dict[str, Any]],
    tokenizer: Any,
    *,
    max_length: int,
    max_target_tokens: int,
) -> list[dict[str, list[int]]]:
    tokenized: list[dict[str, list[int]]] = []
    for row in examples:
        prompt_ids = tokenizer(
            make_prompt(row),
            add_special_tokens=True,
            truncation=False,
        )["input_ids"]
        target_ids = tokenizer(
            target_json(row) + tokenizer.eos_token,
            add_special_tokens=False,
            truncation=False,
        )["input_ids"]
        if len(prompt_ids) > max_length - max_target_tokens:
            raise ValueError(
                f"Prompt for {row['example_id']} has {len(prompt_ids)} tokens; "
                f"the configured prompt budget is {max_length - max_target_tokens}"
            )
        if len(target_ids) > max_target_tokens:
            raise ValueError(
                f"Target for {row['example_id']} has {len(target_ids)} tokens; "
                f"the configured target budget is {max_target_tokens}"
            )
        if not target_ids:
            raise ValueError(f"Empty target for example {row['example_id']}")
        input_ids = prompt_ids + target_ids
        tokenized.append(
            {
                "input_ids": input_ids,
                "attention_mask": [1] * len(input_ids),
                "labels": [-100] * len(prompt_ids) + target_ids,
            }
        )
    return tokenized


def _load_training_examples(
    source: Path,
    *,
    workspace_root: Path = PROJECT_ROOT,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    source = resolve_workspace_path(
        source,
        workspace_root=workspace_root,
        path_name="train_file",
    )
    if source.name != "train.jsonl":
        raise ValueError("Training input must be the prepared train.jsonl, never test.jsonl")
    manifest_path = source.parent / "manifest.json"
    if not manifest_path.is_file():
        raise ValueError("Training input must have its prepare_dataset manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    examples = load_examples(source)
    if manifest.get("train_examples") != len(examples):
        raise ValueError("Training data row count does not match the split manifest")
    train_ideas = {row["idea_id"] for row in examples}
    if train_ideas != set(manifest.get("train_idea_ids", [])):
        raise ValueError("Training idea IDs do not match the split manifest")
    test_ideas = set(manifest.get("test_idea_ids", []))
    if not test_ideas or not train_ideas.isdisjoint(test_ideas):
        raise ValueError("Training and test idea IDs are missing or overlap in the manifest")
    if manifest.get("provisional") is not True:
        _validate_official_holdout(source.parent, manifest, test_ideas)
    return examples, manifest


def _validate_official_holdout(
    prepared_dir: Path,
    manifest: dict[str, Any],
    expected_idea_ids: set[str],
) -> None:
    test_source = prepared_dir / "test.jsonl"
    if not test_source.is_file():
        raise ValueError("Official training requires the prepared test.jsonl")
    test_examples = load_examples(test_source)
    if manifest.get("test_examples") != len(test_examples):
        raise ValueError("Test data row count does not match the split manifest")
    actual_idea_ids = {row["idea_id"] for row in test_examples}
    if actual_idea_ids != expected_idea_ids:
        raise ValueError("Test idea IDs do not match the split manifest")
    human_checked_test = sum(
        row["human_checked"] is True for row in test_examples
    )
    if manifest.get("human_checked_test_examples") != human_checked_test:
        raise ValueError("Reviewed test row count does not match the split manifest")
    if human_checked_test < MINIMUM_HUMAN_CHECKED_TEST_EXAMPLES:
        raise ValueError(
            f"Official training requires at least "
            f"{MINIMUM_HUMAN_CHECKED_TEST_EXAMPLES} human-checked test examples; "
            f"found {human_checked_test}"
        )


def _training_device(requested_device: str, torch: Any) -> str:
    device = (
        "cuda"
        if requested_device == "auto" and torch.cuda.is_available()
        else requested_device
    )
    if device == "auto":
        return "cpu"
    if device != "cuda":
        return device
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA requested but unavailable")
    capability = torch.cuda.get_device_capability()
    architecture = f"sm_{capability[0]}{capability[1]}"
    if architecture not in torch.cuda.get_arch_list():
        raise RuntimeError(
            f"PyTorch CUDA wheel does not include {architecture}; "
            "use --device cpu or install a compatible build"
        )
    return device


def _check_cuda_memory(model: Any, torch: Any) -> None:
    estimated_bytes = model.num_parameters() * 2
    free_bytes, _ = torch.cuda.mem_get_info()
    reserve_bytes = 768 * 1024 * 1024
    if estimated_bytes + reserve_bytes > free_bytes:
        raise RuntimeError(
            "Base-model weights plus a 768 MiB training reserve exceed free GPU "
            "memory; use --device cpu or a smaller supported model"
        )


class _CausalCollator:
    def __init__(self, tokenizer: Any):
        self.tokenizer = tokenizer

    def __call__(self, features: list[dict[str, list[int]]]) -> dict[str, Any]:
        import torch

        max_length = max(len(row["input_ids"]) for row in features)
        padded_length = (max_length + 7) // 8 * 8
        input_ids = []
        attention_masks = []
        labels = []
        for row in features:
            padding = padded_length - len(row["input_ids"])
            input_ids.append(
                row["input_ids"] + [self.tokenizer.pad_token_id] * padding
            )
            attention_masks.append(row["attention_mask"] + [0] * padding)
            labels.append(row["labels"] + [-100] * padding)
        return {
            "input_ids": torch.tensor(input_ids, dtype=torch.long),
            "attention_mask": torch.tensor(attention_masks, dtype=torch.long),
            "labels": torch.tensor(labels, dtype=torch.long),
        }


def _train(arguments: argparse.Namespace) -> dict[str, Any]:
    import torch
    from peft import LoraConfig, TaskType, get_peft_model
    from transformers import (
        AutoModelForCausalLM,
        AutoTokenizer,
        Trainer,
        TrainingArguments,
        set_seed,
    )

    source = arguments.train_file.resolve()
    examples, _ = _load_training_examples(source)
    manifest_path = source.parent / "manifest.json"
    if {row["dimension"] for row in examples} != set(DIMENSIONS):
        raise ValueError("Training split must contain all six rubric dimensions")

    fit_rows, validation_rows, fit_ideas, validation_ideas = _idea_split(
        examples,
        seed=arguments.seed,
        validation_fraction=arguments.validation_fraction,
    )
    if len(fit_rows) < arguments.minimum_train_examples:
        raise ValueError(
            f"Fit split has {len(fit_rows)} examples after holding out validation ideas; "
            f"at least {arguments.minimum_train_examples} are required"
        )
    set_seed(arguments.seed)
    device = _training_device(arguments.device, torch)

    tokenizer = AutoTokenizer.from_pretrained(
        arguments.model_name,
        use_fast=True,
        revision=arguments.model_revision,
    )
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token = tokenizer.eos_token
    dtype = torch.float16 if device == "cuda" else torch.float32
    model = AutoModelForCausalLM.from_pretrained(
        arguments.model_name,
        torch_dtype=dtype,
        low_cpu_mem_usage=True,
        use_safetensors=True,
        revision=arguments.model_revision,
    )
    if device == "cuda":
        _check_cuda_memory(model, torch)

    model.config.use_cache = False
    if arguments.gradient_checkpointing:
        model.gradient_checkpointing_enable(
            gradient_checkpointing_kwargs={"use_reentrant": False}
        )
        model.enable_input_require_grads()
    target_modules = [
        "q_proj",
        "k_proj",
        "v_proj",
        "o_proj",
        "gate_proj",
        "up_proj",
        "down_proj",
    ]
    model = get_peft_model(
        model,
        LoraConfig(
            task_type=TaskType.CAUSAL_LM,
            r=arguments.lora_rank,
            lora_alpha=arguments.lora_alpha,
            lora_dropout=arguments.lora_dropout,
            target_modules=target_modules,
        ),
    )
    train_rows = _encode_rows(
        fit_rows,
        tokenizer,
        max_length=arguments.max_length,
        max_target_tokens=arguments.max_target_tokens,
    )
    eval_rows = _encode_rows(
        validation_rows,
        tokenizer,
        max_length=arguments.max_length,
        max_target_tokens=arguments.max_target_tokens,
    )
    output_dir = resolve_workspace_path(
        arguments.output_dir,
        path_name="output_dir",
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    training_args = TrainingArguments(
        output_dir=str(output_dir / "checkpoints"),
        num_train_epochs=arguments.epochs,
        per_device_train_batch_size=1,
        per_device_eval_batch_size=1,
        gradient_accumulation_steps=arguments.gradient_accumulation_steps,
        learning_rate=arguments.learning_rate,
        warmup_ratio=0.05,
        weight_decay=0.01,
        lr_scheduler_type="cosine",
        fp16=device == "cuda",
        gradient_checkpointing=arguments.gradient_checkpointing,
        eval_strategy="epoch",
        save_strategy="epoch",
        load_best_model_at_end=True,
        metric_for_best_model="eval_loss",
        greater_is_better=False,
        logging_steps=1,
        logging_first_step=True,
        save_total_limit=2,
        report_to="none",
        seed=arguments.seed,
        data_seed=arguments.seed,
        dataloader_pin_memory=device == "cuda",
        optim="adamw_torch",
    )
    trainer = Trainer(
        model=model,
        args=training_args,
        train_dataset=train_rows,
        eval_dataset=eval_rows,
        data_collator=_CausalCollator(tokenizer),
    )
    trainer.train()
    trainer.save_model(str(output_dir / "adapter"))
    tokenizer.save_pretrained(output_dir / "adapter")
    trainer.save_state()

    model_config = {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "base_model": arguments.model_name,
        "requested_model_revision": arguments.model_revision,
        "base_model_commit": getattr(model.config, "_commit_hash", None),
        "adapter_path": "adapter",
        "training_data": str(source),
        "training_manifest_sha256": hashlib.sha256(
            manifest_path.read_bytes()
        ).hexdigest(),
        "training_data_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "train_examples_before_validation_split": len(examples),
        "minimum_fit_examples": arguments.minimum_train_examples,
        "fit_examples": len(fit_rows),
        "validation_examples": len(validation_rows),
        "fit_idea_ids": fit_ideas,
        "validation_idea_ids": validation_ideas,
        "seed": arguments.seed,
        "validation_fraction_by_idea": arguments.validation_fraction,
        "device": device,
        "gpu_name": torch.cuda.get_device_name(0) if device == "cuda" else None,
        "torch_version": torch.__version__,
        "torch_cuda_version": torch.version.cuda,
        "epochs": arguments.epochs,
        "learning_rate": arguments.learning_rate,
        "batch_size": 1,
        "gradient_accumulation_steps": arguments.gradient_accumulation_steps,
        "max_length": arguments.max_length,
        "max_target_tokens": arguments.max_target_tokens,
        "gradient_checkpointing": arguments.gradient_checkpointing,
        "lora_rank": arguments.lora_rank,
        "lora_alpha": arguments.lora_alpha,
        "lora_dropout": arguments.lora_dropout,
        "training_log_history": trainer.state.log_history,
    }
    (output_dir / "training_config.json").write_text(
        json.dumps(model_config, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return model_config


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Fine-tune a rubric scorer with LoRA using only the prepared training split."
    )
    parser.add_argument("--train-file", type=Path, default=PROJECT_ROOT / "jobs/finetune/prepared/train.jsonl")
    parser.add_argument("--output-dir", type=Path, default=PROJECT_ROOT / "jobs/finetune/runs/local")
    parser.add_argument("--model-name", default="TinyLlama/TinyLlama-1.1B-Chat-v1.0")
    parser.add_argument("--model-revision")
    parser.add_argument("--device", choices=("auto", "cuda", "cpu"), default="auto")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--epochs", type=float, default=3)
    parser.add_argument("--learning-rate", type=float, default=2e-4)
    parser.add_argument("--gradient-accumulation-steps", type=int, default=8)
    parser.add_argument("--validation-fraction", type=float, default=0.01)
    parser.add_argument("--minimum-train-examples", type=int, default=300)
    parser.add_argument("--max-length", type=int, default=512)
    parser.add_argument("--max-target-tokens", type=int, default=224)
    parser.add_argument("--gradient-checkpointing", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--lora-rank", type=int, default=8)
    parser.add_argument("--lora-alpha", type=int, default=16)
    parser.add_argument("--lora-dropout", type=float, default=0.05)
    arguments = parser.parse_args()
    if arguments.epochs <= 0 or arguments.learning_rate <= 0:
        parser.error("epochs and learning-rate must be positive")
    if arguments.gradient_accumulation_steps < 1:
        parser.error("gradient-accumulation-steps must be positive")
    if arguments.max_target_tokens < 1 or arguments.max_length <= arguments.max_target_tokens:
        parser.error("max-length must be greater than positive max-target-tokens")
    if arguments.lora_rank < 1 or arguments.lora_alpha < 1:
        parser.error("lora-rank and lora-alpha must be positive")
    if not 0 <= arguments.lora_dropout < 1:
        parser.error("lora-dropout must be at least 0 and less than 1")
    try:
        config = _train(arguments)
    except (OSError, ValueError, RuntimeError) as error:
        parser.error(str(error))
    print(json.dumps(config, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
