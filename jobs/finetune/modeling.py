import json
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DIMENSIONS = (
    "demand_pain",
    "competition",
    "differentiation",
    "feasibility",
    "risk",
    "learning",
)
_RUBRIC_CACHE: dict[str, dict[str, Any]] = {}


def resolve_workspace_path(
    path: str | Path,
    *,
    workspace_root: str | Path = PROJECT_ROOT,
    path_name: str = "path",
) -> Path:
    root = Path(workspace_root).resolve()
    supplied = Path(path)
    resolved = (root / supplied).resolve() if not supplied.is_absolute() else supplied.resolve()
    if not resolved.is_relative_to(root):
        raise ValueError(f"{path_name} must resolve inside the workspace root")
    return resolved


def load_rubric(dimension: str) -> dict[str, Any]:
    if dimension not in DIMENSIONS:
        raise ValueError(f"Unknown scoring dimension: {dimension}")
    if dimension not in _RUBRIC_CACHE:
        import yaml

        rubric_path = PROJECT_ROOT / "rubrics" / f"{dimension}.yaml"
        rubric = yaml.safe_load(rubric_path.read_text(encoding="utf-8"))
        if (
            rubric.get("dimension") != dimension
            or rubric.get("version") != 3
            or rubric.get("scale") != "0-5"
        ):
            raise ValueError(f"{rubric_path} is not the expected v3 rubric")
        _RUBRIC_CACHE[dimension] = rubric
    return _RUBRIC_CACHE[dimension]


def make_prompt(example: dict[str, Any]) -> str:
    rubric = load_rubric(example["dimension"])
    context = {
        "idea": example["idea"],
        "profile": example.get("profile", {}),
        "evidence": example["evidence"],
    }
    anchors = json.dumps(rubric["anchors"], ensure_ascii=False, sort_keys=True)
    payload = json.dumps(context, ensure_ascii=False, sort_keys=True)
    return (
        "You are a careful startup idea scorer. Score only the requested dimension "
        "using the supplied evidence and rubric. Do not invent evidence IDs. "
        "Return exactly one JSON object with numeric score from 0 to 5, a concise "
        "reason, and evidence_ids containing only supplied IDs that support the score.\n"
        f"Dimension: {example['dimension']} (rubric v3)\n"
        f"Score anchors: {anchors}\n"
        f"Input: {payload}\n"
        "JSON response:"
    )


def target_json(example: dict[str, Any]) -> str:
    return json.dumps(
        example["label"],
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def parse_prediction(text: str) -> dict[str, Any] | None:
    candidate = text.strip()
    if candidate.startswith("```"):
        candidate = candidate[3:].lstrip()
        if candidate[:4].casefold() == "json":
            candidate = candidate[4:].lstrip()
        if candidate.endswith("```"):
            candidate = candidate[:-3].rstrip()
    start = candidate.find("{")
    end = candidate.rfind("}")
    if start < 0 or end < start:
        return None
    try:
        result = json.loads(candidate[start : end + 1])
    except json.JSONDecodeError:
        return None
    if not isinstance(result, dict):
        return None
    score = result.get("score")
    reason = result.get("reason")
    evidence_ids = result.get("evidence_ids")
    if (
        isinstance(score, bool)
        or not isinstance(score, (int, float))
        or not 0 <= score <= 5
        or not isinstance(reason, str)
        or not reason.strip()
        or not isinstance(evidence_ids, list)
        or not all(isinstance(item, str) and item.strip() for item in evidence_ids)
    ):
        return None
    return {
        "score": float(score),
        "reason": reason.strip(),
        "evidence_ids": [item.strip() for item in evidence_ids],
    }


def load_model_and_tokenizer(
    model_name: str,
    *,
    adapter_path: str | Path | None = None,
    device: str = "auto",
    revision: str | None = None,
) -> tuple[Any, Any, Any]:
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    if device == "auto":
        device = "cuda" if torch.cuda.is_available() else "cpu"
    if device == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("CUDA was requested but is not available in this PyTorch build")

    tokenizer = AutoTokenizer.from_pretrained(
        model_name,
        use_fast=True,
        revision=revision,
    )
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token = tokenizer.eos_token
    dtype = torch.float16 if device == "cuda" else torch.float32
    model = AutoModelForCausalLM.from_pretrained(
        model_name,
        torch_dtype=dtype,
        low_cpu_mem_usage=True,
        use_safetensors=True,
        revision=revision,
    )
    if adapter_path is not None:
        from peft import PeftModel

        model = PeftModel.from_pretrained(model, adapter_path)
    model.to(device)
    model.eval()
    return model, tokenizer, torch.device(device)


def generate_prediction(
    model: Any,
    tokenizer: Any,
    device: Any,
    example: dict[str, Any],
    *,
    max_input_tokens: int = 768,
    max_new_tokens: int = 128,
) -> tuple[str, float]:
    import time
    import torch

    encoded = tokenizer(
        make_prompt(example),
        return_tensors="pt",
        truncation=True,
        max_length=max_input_tokens,
    )
    encoded = {key: value.to(device) for key, value in encoded.items()}
    started = time.perf_counter()
    with torch.inference_mode():
        generated = model.generate(
            **encoded,
            do_sample=False,
            max_new_tokens=max_new_tokens,
            pad_token_id=tokenizer.pad_token_id,
            eos_token_id=tokenizer.eos_token_id,
        )
    if device.type == "cuda":
        torch.cuda.synchronize(device)
    elapsed = time.perf_counter() - started
    prompt_length = encoded["input_ids"].shape[1]
    decoded = tokenizer.decode(generated[0, prompt_length:], skip_special_tokens=True)
    return decoded, elapsed
