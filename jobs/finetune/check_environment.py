import argparse
import importlib.metadata
import json
import platform
import sys
from pathlib import Path
from typing import Any

from jobs.finetune.modeling import resolve_workspace_path


def collect_environment() -> dict[str, Any]:
    result: dict[str, Any] = {
        "python": sys.version,
        "platform": platform.platform(),
        "packages": {},
        "torch_installed": False,
        "cuda_available": False,
    }
    for package in ("torch", "transformers", "peft", "accelerate", "pydantic", "PyYAML"):
        try:
            result["packages"][package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            result["packages"][package] = None

    try:
        import torch
    except ImportError as error:
        result["torch_import_error"] = str(error)
        return result

    result["torch_installed"] = True
    result["torch_cuda_version"] = torch.version.cuda
    result["cuda_available"] = torch.cuda.is_available()
    result["cuda_arch_list"] = torch.cuda.get_arch_list()
    if result["cuda_available"]:
        capability = torch.cuda.get_device_capability()
        architecture = f"sm_{capability[0]}{capability[1]}"
        device = torch.device("cuda")
        smoke_result = torch.ones((16, 16), device=device) @ torch.ones((16, 16), device=device)
        torch.cuda.synchronize(device)
        result.update(
            {
                "gpu_name": torch.cuda.get_device_name(0),
                "gpu_compute_capability": list(capability),
                "gpu_architecture_in_torch_build": architecture
                in result["cuda_arch_list"],
                "gpu_memory_total_bytes": torch.cuda.get_device_properties(0).total_memory,
                "gpu_memory_free_bytes": torch.cuda.mem_get_info()[0],
                "qlora_4bit_compute_supported": capability >= (6, 0),
                "gpu_smoke_test_sum": float(smoke_result.sum().item()),
            }
        )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Record the local fine-tuning environment.")
    parser.add_argument("--output", type=Path)
    arguments = parser.parse_args()
    report = collect_environment()
    output = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if arguments.output:
        destination = resolve_workspace_path(arguments.output, path_name="output")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(output, encoding="utf-8")
    print(output, end="")


if __name__ == "__main__":
    main()
