from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


def resolve_review_input(
    path: str | Path,
    *,
    repository_root: str | Path | None = None,
) -> Path:
    root = Path(repository_root or REPOSITORY_ROOT).resolve()
    supplied = Path(path)
    candidate = supplied if supplied.is_absolute() else root / supplied
    try:
        resolved = candidate.resolve(strict=True)
    except OSError as error:
        raise ValueError("Review input must be an existing file in the repository") from error
    try:
        resolved.relative_to(root)
    except ValueError as error:
        raise ValueError("Review input must be inside the repository root") from error
    if not resolved.is_file():
        raise ValueError("Review input must be a regular file")
    return resolved


def resolve_review_output(
    path: str | Path,
    *,
    repository_root: str | Path | None = None,
) -> Path:
    root = Path(repository_root or REPOSITORY_ROOT).resolve()
    supplied = Path(path)
    candidate = supplied if supplied.is_absolute() else root / supplied
    try:
        resolved = candidate.resolve(strict=False)
    except OSError as error:
        raise ValueError("Review output must be inside the repository") from error
    try:
        resolved.relative_to(root)
    except ValueError as error:
        raise ValueError("Review output must be inside the repository root") from error
    if resolved.exists() and not resolved.is_file():
        raise ValueError("Review output must be a file path")
    return resolved
