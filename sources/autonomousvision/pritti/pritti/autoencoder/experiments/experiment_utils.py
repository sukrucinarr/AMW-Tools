from pathlib import Path


def replace_cache_root(file_path: Path, new_root: Path) -> Path:

    frame_id = file_path.name
    split = file_path.parent.name
    sequence = file_path.parent.parent.name

    return new_root / sequence / split / frame_id
