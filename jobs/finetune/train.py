import argparse
import hashlib
import importlib.metadata
import json
import math
import platform
import random
import shutil
import subprocess
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jobs.finetune.modeling import (
    DIMENSIONS,
    PROJECT_ROOT,
    hash_directory_contents,
    make_prompt,
    resolve_workspace_path,
    target_json,
)
from jobs.finetune.prepare_dataset import (
    MINIMUM_HUMAN_CHECKED_TEST_EXAMPLES,
    MINIMUM_TRAIN_EXAMPLES,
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


def _hardware_snapshot(device: str, torch: Any) -> dict[str, Any]:
    import psutil

    memory = psutil.virtual_memory()
    snapshot: dict[str, Any] = {
        "python_version": platform.python_version(),
        "system_ram_total_bytes": memory.total,
        "system_ram_available_bytes": memory.available,
        "disk_free_bytes": shutil.disk_usage(PROJECT_ROOT).free,
    }
    if device == "cuda":
        properties = torch.cuda.get_device_properties(0)
        driver = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=driver_version",
                "--format=csv,noheader",
                "--id=0",
            ],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        if not driver:
            raise RuntimeError("Could not record the NVIDIA driver version")
        free_bytes, _ = torch.cuda.mem_get_info()
        snapshot.update(
            gpu_name=properties.name,
            gpu_compute_capability=f"{properties.major}.{properties.minor}",
            gpu_total_memory_bytes=properties.total_memory,
            gpu_free_memory_before_model_load_bytes=free_bytes,
            nvidia_driver_version=driver,
            torch_cuda_version=torch.version.cuda,
        )
    return snapshot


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


@dataclass
class _PreparedTraining:
    source: Path
    examples: list[dict[str, Any]]
    manifest: dict[str, Any]
    manifest_path: Path
    fit_rows: list[dict[str, Any]]
    validation_rows: list[dict[str, Any]]
    fit_ideas: list[str]
    validation_ideas: list[str]


@dataclass
class _TrainingSetup:
    model: Any
    tokenizer: Any
    device: str
    hardware: dict[str, Any]
    base_model_commit: str | None
    train_rows: list[dict[str, list[int]]]
    eval_rows: list[dict[str, list[int]]]
    initial_adapter_weights: list[Any]


def _prepare_training_data(arguments: argparse.Namespace) -> _PreparedTraining:
    source = arguments.train_file.resolve()
    examples, manifest = _load_training_examples(source)
    if arguments.qlora_4bit and manifest.get("provisional") is True:
        raise ValueError("Official QLoRA training cannot use provisional data")
    if manifest.get("provisional") is not True and not arguments.model_revision:
        raise ValueError("Official training requires a pinned model revision")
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
    return _PreparedTraining(
        source=source,
        examples=examples,
        manifest=manifest,
        manifest_path=manifest_path,
        fit_rows=fit_rows,
        validation_rows=validation_rows,
        fit_ideas=fit_ideas,
        validation_ideas=validation_ideas,
    )


def _prepare_model_setup(
    arguments: argparse.Namespace,
    data: _PreparedTraining,
    torch: Any,
) -> _TrainingSetup:
    from peft import (
        LoraConfig,
        TaskType,
        get_peft_model,
    )
    from transformers import (
        AutoModelForCausalLM,
        AutoTokenizer,
        set_seed,
    )

    set_seed(arguments.seed)
    device = _training_device(arguments.device, torch)
    if arguments.qlora_4bit and device != "cuda":
        raise RuntimeError("4-bit QLoRA requires a compatible CUDA device")
    hardware = _hardware_snapshot(device, torch)
    tokenizer = AutoTokenizer.from_pretrained(
        arguments.model_name,
        use_fast=True,
        revision=arguments.model_revision,
    )
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token = tokenizer.eos_token
    train_rows = _encode_rows(
        data.fit_rows,
        tokenizer,
        max_length=arguments.max_length,
        max_target_tokens=arguments.max_target_tokens,
    )
    eval_rows = _encode_rows(
        data.validation_rows,
        tokenizer,
        max_length=arguments.max_length,
        max_target_tokens=arguments.max_target_tokens,
    )
    dtype = torch.float16 if device == "cuda" else torch.float32
    model_arguments = {
        "torch_dtype": dtype,
        "low_cpu_mem_usage": True,
        "use_safetensors": True,
        "revision": arguments.model_revision,
    }
    if arguments.qlora_4bit:
        from peft import prepare_model_for_kbit_training
        from transformers import BitsAndBytesConfig

        model_arguments["quantization_config"] = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=torch.float16,
        )
        model_arguments["device_map"] = {"": torch.cuda.current_device()}
    model = AutoModelForCausalLM.from_pretrained(
        arguments.model_name,
        **model_arguments,
    )
    base_model_commit = getattr(model.config, "_commit_hash", None)
    if (
        data.manifest.get("provisional") is not True
        and base_model_commit != arguments.model_revision
    ):
        raise RuntimeError(
            "Loaded base-model revision does not match the pinned official revision"
        )
    if device == "cuda" and not arguments.qlora_4bit:
        _check_cuda_memory(model, torch)
    model.config.use_cache = False
    if arguments.qlora_4bit:
        model = prepare_model_for_kbit_training(
            model,
            use_gradient_checkpointing=arguments.gradient_checkpointing,
            gradient_checkpointing_kwargs={"use_reentrant": False},
        )
    elif arguments.gradient_checkpointing:
        model.gradient_checkpointing_enable(
            gradient_checkpointing_kwargs={"use_reentrant": False}
        )
        model.enable_input_require_grads()
    model = get_peft_model(
        model,
        LoraConfig(
            task_type=TaskType.CAUSAL_LM,
            r=arguments.lora_rank,
            lora_alpha=arguments.lora_alpha,
            lora_dropout=arguments.lora_dropout,
            target_modules=[
                "q_proj",
                "k_proj",
                "v_proj",
                "o_proj",
                "gate_proj",
                "up_proj",
                "down_proj",
            ],
        ),
    )
    initial_adapter_weights = (
        [
            parameter.detach().clone()
            for parameter in model.parameters()
            if parameter.requires_grad
        ]
        if arguments.max_steps > 0
        else []
    )
    return _TrainingSetup(
        model=model,
        tokenizer=tokenizer,
        device=device,
        hardware=hardware,
        base_model_commit=base_model_commit,
        train_rows=train_rows,
        eval_rows=eval_rows,
        initial_adapter_weights=initial_adapter_weights,
    )


def _capture_source_state() -> tuple[str, bytes, str]:
    try:
        source_commit = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=PROJECT_ROOT,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        source_diff = subprocess.run(
            ["git", "diff", "--binary", "HEAD"],
            cwd=PROJECT_ROOT,
            check=True,
            capture_output=True,
        ).stdout
        source_status = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=no"],
            cwd=PROJECT_ROOT,
            check=True,
            capture_output=True,
            text=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError) as error:
        raise RuntimeError("Could not record the training source state") from error
    return source_commit, source_diff, source_status


def _build_trainer(
    arguments: argparse.Namespace,
    setup: _TrainingSetup,
    output_dir: Path,
) -> Any:
    from transformers import Trainer, TrainingArguments

    warmup_ratio = 0.0 if arguments.max_steps > 0 else 0.05
    training_args = TrainingArguments(
        output_dir=str(output_dir / "checkpoints"),
        num_train_epochs=arguments.epochs,
        max_steps=arguments.max_steps,
        per_device_train_batch_size=1,
        per_device_eval_batch_size=1,
        gradient_accumulation_steps=arguments.gradient_accumulation_steps,
        learning_rate=arguments.learning_rate,
        warmup_ratio=warmup_ratio,
        weight_decay=0.01,
        lr_scheduler_type="cosine",
        fp16=setup.device == "cuda",
        gradient_checkpointing=arguments.gradient_checkpointing,
        gradient_checkpointing_kwargs=(
            {"use_reentrant": False}
            if arguments.gradient_checkpointing
            else None
        ),
        eval_strategy="no" if arguments.max_steps > 0 else "epoch",
        save_strategy="no" if arguments.max_steps > 0 else "epoch",
        load_best_model_at_end=arguments.max_steps < 0,
        metric_for_best_model="eval_loss",
        greater_is_better=False,
        logging_steps=1,
        logging_first_step=True,
        save_total_limit=2,
        report_to="none",
        seed=arguments.seed,
        data_seed=arguments.seed,
        dataloader_pin_memory=setup.device == "cuda",
        optim="paged_adamw_8bit" if arguments.qlora_4bit else "adamw_torch",
    )
    return Trainer(
        model=setup.model,
        args=training_args,
        train_dataset=setup.train_rows,
        eval_dataset=setup.eval_rows,
        data_collator=_CausalCollator(setup.tokenizer),
    )


def _verify_feasibility_run(
    trainer: Any,
    setup: _TrainingSetup,
    arguments: argparse.Namespace,
    torch: Any,
    gradient_state: dict[str, bool],
) -> dict[str, Any]:
    losses = [row["loss"] for row in trainer.state.log_history if "loss" in row]
    updated_weights = [
        parameter
        for parameter in setup.model.parameters()
        if parameter.requires_grad
    ]
    if trainer.state.global_step != arguments.max_steps:
        raise RuntimeError(
            "Feasibility run did not complete its requested optimizer step"
        )
    if not losses or not all(math.isfinite(loss) for loss in losses):
        raise RuntimeError("Feasibility run did not produce finite training loss")
    if not gradient_state["seen"] or not gradient_state["finite"]:
        raise RuntimeError("Feasibility run did not produce finite gradients")
    if len(updated_weights) != len(setup.initial_adapter_weights) or not any(
        not torch.equal(parameter.detach(), initial)
        for parameter, initial in zip(
            updated_weights,
            setup.initial_adapter_weights,
            strict=True,
        )
    ):
        raise RuntimeError("Feasibility run did not update LoRA parameters")
    if not all(
        bool(torch.isfinite(parameter).all().item())
        for parameter in updated_weights
    ):
        raise RuntimeError("Feasibility run produced non-finite LoRA parameters")
    return {
        "optimizer_steps": trainer.state.global_step,
        "finite_loss": True,
        "finite_gradients": True,
        "adapter_parameters_updated": True,
        "finite_adapter_parameters": True,
    }


def _execute_training(
    trainer: Any,
    setup: _TrainingSetup,
    arguments: argparse.Namespace,
    torch: Any,
) -> dict[str, Any] | None:
    gradient_state = {"seen": False, "finite": True}
    if arguments.max_steps > 0:
        def verify_gradient(gradient: Any) -> Any:
            gradient_state["seen"] = True
            gradient_state["finite"] = (
                gradient_state["finite"]
                and bool(torch.isfinite(gradient).all().item())
            )
            return gradient

        for parameter in setup.model.parameters():
            if parameter.requires_grad:
                parameter.register_hook(verify_gradient)
    trainer.train()
    if arguments.max_steps > 0:
        return _verify_feasibility_run(
            trainer,
            setup,
            arguments,
            torch,
            gradient_state,
        )
    return None


def _persist_training_run(
    arguments: argparse.Namespace,
    data: _PreparedTraining,
    setup: _TrainingSetup,
    output_dir: Path,
    trainer: Any,
    source_state: tuple[str, bytes, str],
    feasibility_checks: dict[str, Any] | None,
    torch: Any,
) -> dict[str, Any]:
    source_commit, source_diff, source_status = source_state
    trainer.save_model(str(output_dir / "adapter"))
    setup.tokenizer.save_pretrained(output_dir / "adapter")
    trainer.save_state()

    adapter_dir = output_dir / "adapter"
    train_bytes = data.source.read_bytes()
    test_source = data.source.parent / "test.jsonl"
    test_bytes = test_source.read_bytes() if test_source.is_file() else b""
    dataset_source = PROJECT_ROOT / "eval" / "scorer-labelled-set.jsonl"
    dataset_bytes = dataset_source.read_bytes() if dataset_source.is_file() else b""

    if data.manifest.get("provisional") is True:
        training_mode = "provisional"
    elif arguments.max_steps > 0:
        training_mode = "feasibility"
    else:
        training_mode = "official"
    training_provenance = {
        "schema_version": 1,
        "training_run_id": uuid.uuid4().hex,
        "training_mode": training_mode,
        "source_commit": source_commit,
        "source_diff_sha256": hashlib.sha256(source_diff).hexdigest(),
        "source_worktree_dirty": bool(source_status.strip()),
        "base_model": arguments.model_name,
        "requested_model_revision": arguments.model_revision,
        "base_model_commit": setup.base_model_commit,
        "dataset_file": str(dataset_source),
        "dataset_sha256": (
            hashlib.sha256(dataset_bytes).hexdigest() if dataset_bytes else None
        ),
        "training_manifest_sha256": hashlib.sha256(
            data.manifest_path.read_bytes()
        ).hexdigest(),
        "training_data_sha256": hashlib.sha256(train_bytes).hexdigest(),
        "test_data_sha256": (
            hashlib.sha256(test_bytes).hexdigest() if test_bytes else None
        ),
        "prepared_splits_sha256": hashlib.sha256(
            train_bytes + b"\0" + test_bytes
        ).hexdigest(),
        "train_examples_before_validation_split": len(data.examples),
        "minimum_fit_examples": arguments.minimum_train_examples,
        "fit_examples": len(data.fit_rows),
        "validation_examples": len(data.validation_rows),
        "fit_idea_ids": data.fit_ideas,
        "validation_idea_ids": data.validation_ideas,
        "rubric_versions": sorted(
            {
                int(row["rubric_version"].rsplit("@v", maxsplit=1)[1])
                for row in data.fit_rows
            }
        ),
        "seed": arguments.seed,
        "validation_fraction_by_idea": arguments.validation_fraction,
        "device": setup.device,
        "gpu_name": torch.cuda.get_device_name(0) if setup.device == "cuda" else None,
        "hardware": setup.hardware,
        "torch_version": torch.__version__,
        "torch_cuda_version": torch.version.cuda,
        "transformers_version": importlib.metadata.version("transformers"),
        "peft_version": importlib.metadata.version("peft"),
        "accelerate_version": importlib.metadata.version("accelerate"),
        "bitsandbytes_version": (
            importlib.metadata.version("bitsandbytes")
            if arguments.qlora_4bit
            else None
        ),
        "quantization": (
            {
                "type": "bitsandbytes-nf4",
                "double_quant": True,
                "compute_dtype": "float16",
            }
            if arguments.qlora_4bit
            else None
        ),
        "epochs": arguments.epochs,
        "max_steps": arguments.max_steps,
        "learning_rate": arguments.learning_rate,
        "warmup_ratio": 0.0 if arguments.max_steps > 0 else 0.05,
        "batch_size": 1,
        "gradient_accumulation_steps": arguments.gradient_accumulation_steps,
        "max_length": arguments.max_length,
        "max_target_tokens": arguments.max_target_tokens,
        "gradient_checkpointing": arguments.gradient_checkpointing,
        "optimizer": "paged_adamw_8bit" if arguments.qlora_4bit else "adamw_torch",
        "lora_rank": arguments.lora_rank,
        "lora_alpha": arguments.lora_alpha,
        "lora_dropout": arguments.lora_dropout,
        "feasibility_checks": feasibility_checks,
        "training_log_history": trainer.state.log_history,
    }
    provenance_bytes = (
        json.dumps(training_provenance, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    (adapter_dir / "training_provenance.json").write_bytes(provenance_bytes)
    model_config = {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        **training_provenance,
        "adapter_path": "adapter",
        "source_patch_file": "source.patch",
        "training_data": str(data.source),
        "training_provenance_sha256": hashlib.sha256(provenance_bytes).hexdigest(),
        "adapter_sha256": hash_directory_contents(adapter_dir),
    }
    (output_dir / "training_config.json").write_text(
        json.dumps(model_config, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return model_config


def _train(arguments: argparse.Namespace) -> dict[str, Any]:
    if arguments.minimum_train_examples < MINIMUM_TRAIN_EXAMPLES:
        raise ValueError(
            f"minimum_train_examples must be at least {MINIMUM_TRAIN_EXAMPLES}"
        )
    if arguments.qlora_4bit and not arguments.model_revision:
        raise ValueError("4-bit QLoRA requires a pinned model revision")

    import torch
    data = _prepare_training_data(arguments)
    setup = _prepare_model_setup(arguments, data, torch)
    output_dir = resolve_workspace_path(
        arguments.output_dir,
        path_name="output_dir",
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    source_state = _capture_source_state()
    _, source_diff, _ = source_state
    (output_dir / "source.patch").write_bytes(source_diff)
    trainer = _build_trainer(arguments, setup, output_dir)
    feasibility_checks = _execute_training(trainer, setup, arguments, torch)
    return _persist_training_run(
        arguments,
        data,
        setup,
        output_dir,
        trainer,
        source_state,
        feasibility_checks,
        torch,
    )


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
    parser.add_argument("--qlora-4bit", action="store_true")
    parser.add_argument("--max-steps", type=int, default=-1)
    arguments = parser.parse_args()
    if arguments.minimum_train_examples < MINIMUM_TRAIN_EXAMPLES:
        parser.error(
            f"minimum-train-examples must be at least {MINIMUM_TRAIN_EXAMPLES}"
        )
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
    if arguments.max_steps == 0 or arguments.max_steps < -1:
        parser.error("max-steps must be -1 for a full run or a positive feasibility limit")
    if arguments.max_steps > 0 and not arguments.qlora_4bit:
        parser.error("short feasibility runs are only enabled for the QLoRA experiment")
    try:
        config = _train(arguments)
    except (OSError, ValueError, RuntimeError) as error:
        parser.error(str(error))
    print(json.dumps(config, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
