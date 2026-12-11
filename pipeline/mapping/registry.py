"""backend profile 解析（path 相对化）：委托 contracts.backend_profile。

源：`bringup/agt_mapping_bringup/backend_registry.py` 的 resolve_backend
（commit 5f5b815）。新项目默认 profile 目录为 `<repo>/configs/backends`，
默认后端 fast_livo2_lio；其余选择策略与源保持一致（实验后端需显式 opt-in）。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from contracts.backend_profile import (  # noqa: F401  re-export
    BACKEND_IDS,
    DEFAULT_BACKEND_ID,
    DEFAULT_PROFILE_DIR,
    ProfileError,
    resolve_backend as _resolve_backend,
    sha256_file,
    validate_profile,
    verify_profile_provenance,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
PROFILE_DIR = DEFAULT_PROFILE_DIR


def resolve_backend(backend_id: str | None = None, *,
                    profile_path: str | Path | None = None,
                    profile_dir: str | Path = PROFILE_DIR,
                    check_sources: bool = True,
                    allow_experimental_backend: bool = False) -> dict[str, Any]:
    return _resolve_backend(backend_id, profile_path=profile_path, profile_dir=profile_dir,
                            check_sources=check_sources,
                            allow_experimental_backend=allow_experimental_backend)
