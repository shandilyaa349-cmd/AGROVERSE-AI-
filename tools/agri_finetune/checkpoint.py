"""Local checkpoint publication and validation for the LoRA trainer."""
import hashlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def directory_hash(path: Path) -> str:
    """Identify the exact local model files, including tokenizer and weights."""
    digest = hashlib.sha256()
    for item in sorted(p for p in path.rglob("*") if p.is_file()):
        digest.update(item.relative_to(path).as_posix().encode("utf-8") + b"\0")
        digest.update(file_hash(item).encode("ascii"))
    return digest.hexdigest()


def begin_publication(destination: Path) -> Path:
    """Reserve a destination for cooperating writers and create a sibling staging dir."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    lock = destination.with_name(destination.name + ".lock")
    fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    os.close(fd)
    try:
        if os.path.lexists(destination):
            raise FileExistsError(f"Destination already exists: {destination}")
        return Path(tempfile.mkdtemp(prefix=destination.name + ".partial-", dir=destination.parent))
    except BaseException:
        lock.unlink()
        raise


def finish_publication(staging: Path, destination: Path) -> None:
    if os.path.lexists(destination):
        raise FileExistsError(f"Destination already exists: {destination}")
    if sys.platform.startswith("linux"):
        # rename() may replace an empty directory on POSIX. Use the kernel's
        # no-replace operation so even non-cooperating writers are protected.
        import ctypes
        libc = ctypes.CDLL(None, use_errno=True)
        rename = getattr(libc, "renameat2", None)
        if rename is None:
            raise OSError("Atomic no-replace directory rename is unavailable.")
        if rename(-100, os.fsencode(staging), -100, os.fsencode(destination), 1) != 0:
            error = ctypes.get_errno()
            raise OSError(error, os.strerror(error), str(destination))
    elif os.name == "nt":
        staging.rename(destination)
    else:
        raise OSError("Atomic no-replace directory rename is unsupported on this platform.")
    destination.with_name(destination.name + ".lock").unlink()


def abort_publication(staging: Path, destination: Path) -> None:
    # Only call with the staging directory returned by begin_publication.
    if staging.exists():
        shutil.rmtree(staging)
    destination.with_name(destination.name + ".lock").unlink(missing_ok=True)


def write_manifest(directory: Path, state: dict) -> None:
    files = {p.relative_to(directory).as_posix(): file_hash(p)
             for p in sorted(directory.rglob("*")) if p.is_file()}
    (directory / "manifest.json").write_text(
        json.dumps({"format": 1, "state": state, "files": files}, indent=2), encoding="utf-8"
    )


def read_manifest(directory: Path) -> dict:
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("format") != 1 or not isinstance(manifest.get("state"), dict):
        raise ValueError("Unsupported checkpoint manifest.")
    actual = {p.relative_to(directory).as_posix(): file_hash(p)
              for p in sorted(directory.rglob("*")) if p.is_file() and p != directory / "manifest.json"}
    if not actual or actual != manifest.get("files"):
        raise ValueError("Checkpoint files are missing, changed or unexpected.")
    return manifest["state"]


def main_process_call(accelerator, function):
    """Propagate main-process filesystem errors to every worker."""
    from accelerate.utils import broadcast_object_list

    result = [None]
    if accelerator.is_main_process:
        try:
            result[0] = (True, function())
        except Exception as exc:
            result[0] = (False, f"{type(exc).__name__}: {exc}")
    broadcast_object_list(result, from_process=0)
    if not result[0][0]:
        raise RuntimeError(result[0][1])
    return result[0][1]


def publish(accelerator, destination: Path, write, finalize=None):
    """Publish a shared-filesystem directory after all workers finish writing."""
    from accelerate.utils import gather_object

    staging = Path(main_process_call(accelerator, lambda: str(begin_publication(destination))))
    try:
        error = None
        try:
            write(staging)
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
        errors = gather_object([error])
        if any(errors):
            raise RuntimeError(f"Checkpoint write failed: {next(e for e in errors if e)}")

        def commit():
            if finalize is not None:
                finalize(staging)
            finish_publication(staging, destination)

        main_process_call(accelerator, commit)
    except BaseException:
        if accelerator.is_main_process:
            abort_publication(staging, destination)
        raise


def register_adapter_hooks(accelerator):
    """Save only LoRA weights; Accelerate still saves optimizer, scaler and RNG."""
    def save_hook(models, weights, output_dir):
        if len(models) != 1 or len(weights) != 1:
            raise ValueError("Expected one PEFT model.")
        weights.pop()
        if accelerator.is_main_process:
            accelerator.unwrap_model(models[0]).save_pretrained(
                Path(output_dir) / "adapter", safe_serialization=True, save_embedding_layers=False
            )

    def load_hook(models, input_dir):
        from peft import set_peft_model_state_dict
        from peft.utils.save_and_load import load_peft_weights

        if len(models) != 1:
            raise ValueError("Expected one PEFT model.")
        model = accelerator.unwrap_model(models.pop())
        weights = load_peft_weights(str(Path(input_dir) / "adapter"), device="cpu", local_files_only=True)
        result = set_peft_model_state_dict(model, weights)
        if result.unexpected_keys:
            raise ValueError(f"Unexpected adapter keys: {result.unexpected_keys}")

    accelerator.register_save_state_pre_hook(save_hook)
    accelerator.register_load_state_pre_hook(load_hook)
