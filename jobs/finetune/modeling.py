import hashlib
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
_RUBRIC_CACHE: dict[tuple[str, int], dict[str, Any]] = {}
_IDEA_FIELDS = {
    "competition": (
        "direct_competitor_count",
        "market_saturated",
        "unaddressed_gap",
        "underserved_segment",
    ),
    "demand_pain": ("target_segment",),
    "differentiation": (
        "direct_competitor_count",
        "differentiators",
        "market_saturated",
        "target_segment",
        "unaddressed_gap",
        "underserved_segment",
    ),
    "feasibility": ("estimated_hours",),
    "learning": ("skills_to_learn",),
    "risk": ("mitigations", "risk_blocker", "risk_flags"),
}
_PROFILE_FIELDS = {
    "competition": (),
    "demand_pain": (),
    "differentiation": (),
    "feasibility": ("available_technology", "hours_per_week", "team_size", "weeks_available"),
    "learning": ("learning_priorities", "skill_levels", "skills"),
    "risk": (),
}


def hash_directory_contents(directory: str | Path) -> str:
    supplied = Path(directory)
    if supplied.is_symlink() or not supplied.is_dir():
        raise ValueError("Adapter artifact must be a non-symlink directory")
    root = supplied.resolve()
    entries = sorted(root.rglob("*"), key=lambda entry: entry.relative_to(root).as_posix())
    if any(entry.is_symlink() for entry in entries):
        raise ValueError("Adapter artifact must not contain symlinks")
    files = [entry for entry in entries if entry.is_file()]
    if not files:
        raise ValueError("Adapter artifact directory is empty")

    digest = hashlib.sha256()
    for path in files:
        relative_path = path.relative_to(root).as_posix().encode("utf-8")
        digest.update(len(relative_path).to_bytes(8, "big"))
        digest.update(relative_path)
        digest.update(path.stat().st_size.to_bytes(8, "big"))
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
    return digest.hexdigest()


def resolve_workspace_path(
    path: str | Path,
    *,
    workspace_root: str | Path = PROJECT_ROOT,
    path_name: str = "path",
) -> Path:
    root = Path(workspace_root).resolve()
    supplied = Path(path)
    resolved = (root / supplied).resolve() if not supplied.is_absolute() else supplied.resolve()
    try:
        resolved.relative_to(root)
    except ValueError as error:
        raise ValueError(f"{path_name} must resolve inside the workspace root") from error
    return resolved


def load_rubric(dimension: str, version: int = 3) -> dict[str, Any]:
    if dimension not in DIMENSIONS:
        raise ValueError(f"Unknown scoring dimension: {dimension}")
    if version not in {3, 4}:
        raise ValueError(f"Unsupported rubric version: {version}")
    cache_key = (dimension, version)
    if cache_key not in _RUBRIC_CACHE:
        import yaml

        rubric_path = (
            PROJECT_ROOT / "rubrics" / f"{dimension}.yaml"
            if version == 3
            else PROJECT_ROOT / "rubrics" / f"v{version}" / f"{dimension}.yaml"
        )
        rubric = yaml.safe_load(rubric_path.read_text(encoding="utf-8"))
        if (
            rubric.get("dimension") != dimension
            or rubric.get("version") != version
            or rubric.get("scale") != "0-5"
        ):
            raise ValueError(f"{rubric_path} is not the expected v{version} rubric")
        if version == 4:
            expected_scores = set(range(6))
            anchors = rubric.get("anchors")
            examples = rubric.get("worked_examples")
            if (
                not isinstance(anchors, dict)
                or set(anchors) != expected_scores
                or not all(isinstance(value, str) and value.strip() for value in anchors.values())
                or not isinstance(examples, dict)
                or set(examples) != expected_scores
            ):
                raise ValueError(f"{rubric_path} must define anchors and examples for scores 0-5")
            for score, example in examples.items():
                if not isinstance(example, dict) or not all(
                    isinstance(example.get(field), str) and example[field].strip()
                    for field in ("idea", "evidence", "rationale")
                ):
                    raise ValueError(
                        f"{rubric_path} needs a complete worked example for score {score}"
                    )
        _RUBRIC_CACHE[cache_key] = rubric
    return _RUBRIC_CACHE[cache_key]


def make_prompt(example: dict[str, Any]) -> str:
    dimension = example["dimension"]
    rubric_version_value = example.get("rubric_version", f"{dimension}@v3")
    prefix = f"{dimension}@v"
    if (
        not isinstance(rubric_version_value, str)
        or not rubric_version_value.startswith(prefix)
        or not rubric_version_value.removeprefix(prefix).isdigit()
    ):
        raise ValueError("rubric_version must use the form '<dimension>@v<number>'")
    rubric_version = int(rubric_version_value.removeprefix(prefix))
    rubric = load_rubric(dimension, rubric_version)
    idea = example["idea"]
    profile = example.get("profile", {})
    idea_fields = (
        ("problem",)
        if dimension == "demand_pain"
        else ("title", "problem", *_IDEA_FIELDS[dimension])
    )
    profile_fields = _PROFILE_FIELDS[dimension]
    context = {
        "idea": {
            key: idea[key]
            for key in idea_fields
            if key in idea and idea[key] is not None
        },
        "profile": {
            key: profile[key]
            for key in profile_fields
            if key in profile and profile[key] is not None
        },
        "evidence": _prompt_evidence(example),
    }
    anchors = json.dumps(rubric["anchors"], ensure_ascii=False, separators=(",", ":"))
    payload = json.dumps(context, ensure_ascii=False, separators=(",", ":"))
    worked_examples = (
        "Worked examples (fictional illustrations, not market evidence): "
        + json.dumps(
            rubric["worked_examples"],
            ensure_ascii=False,
            separators=(",", ":"),
        )
        + "\n"
        if rubric_version >= 4
        else ""
    )
    return (
        f"{dimension} v{rubric_version}. Score from facts only; do not infer missing data. "
        "No real-world claims. Return JSON with score, reason, and evidence_ids "
        "from listed IDs; expand any shared prefix exactly.\n"
        f"Score anchors: {anchors}\n"
        f"{worked_examples}"
        f"Input: {payload}\nJSON:"
    )


def _prompt_evidence(example: dict[str, Any]) -> Any:
    dimension = example["dimension"]
    evidence = example["evidence"]
    if example.get("scenario_type") == "synthetic_student_scenario":
        selected_ids = [
            item["evidence_id"]
            for item in evidence
            if (
                dimension == "demand_pain"
                and "#demand-" in item["evidence_id"]
            )
            or (
                dimension != "demand_pain"
                and item["evidence_id"].endswith("#scenario")
            )
        ]
        if dimension == "demand_pain":
            prefix = f"{example['idea_id']}#demand-"
            if selected_ids and all(item.startswith(prefix) for item in selected_ids):
                return {
                    "id_prefix": prefix,
                    "id_suffixes": [item[len(prefix) :] for item in selected_ids],
                }
        return {"evidence_ids": selected_ids}
    selected = [
        item
        for item in evidence
        if item["evidence_id"].endswith("#scenario")
    ]
    if dimension == "demand_pain":
        selected.extend(
            item for item in evidence if "#demand-" in item["evidence_id"]
        )
    elif dimension in {"competition", "differentiation"}:
        selected.extend(
            item
            for item in evidence
            if item.get("source_type") == "market_reference"
        )
        selected = selected[:3]
    if not selected:
        selected = [
            item for item in evidence if item.get("source_type") != "market_reference"
        ][:3]
    return [
        {
            "evidence_id": item["evidence_id"],
            "text": item.get("text", "")[:120],
        }
        for item in selected
    ]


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
    quantization: str | None = None,
) -> tuple[Any, Any, Any]:
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    if quantization not in {None, "bnb-nf4"}:
        raise ValueError(f"Unsupported model quantization: {quantization}")
    if device == "auto":
        device = "cuda" if torch.cuda.is_available() else "cpu"
    if device == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("CUDA was requested but is not available in this PyTorch build")
    if quantization == "bnb-nf4" and device != "cuda":
        raise ValueError("NF4 quantization requires a CUDA device")

    tokenizer = AutoTokenizer.from_pretrained(
        model_name,
        use_fast=True,
        revision=revision,
    )
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token = tokenizer.eos_token
    dtype = torch.float16 if device == "cuda" else torch.float32
    model_arguments = {
        "torch_dtype": dtype,
        "low_cpu_mem_usage": True,
        "use_safetensors": True,
        "revision": revision,
    }
    if quantization == "bnb-nf4":
        from transformers import BitsAndBytesConfig

        model_arguments["quantization_config"] = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=torch.float16,
        )
        model_arguments["device_map"] = {"": torch.cuda.current_device()}
    model = AutoModelForCausalLM.from_pretrained(model_name, **model_arguments)
    if adapter_path is not None:
        from peft import PeftModel

        model = PeftModel.from_pretrained(model, adapter_path)
    if quantization is None:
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
