"""Environment setup for launching an external desktop application."""

import os
import sys


def external_process_environment() -> dict[str, str]:
    """Restore the host library search paths when running from PyInstaller."""
    env = os.environ.copy()
    for library_path in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH", "DYLD_FALLBACK_LIBRARY_PATH"):
        original_value = env.pop(f"{library_path}_ORIG", None)
        if original_value is not None:
            if original_value:
                env[library_path] = original_value
            else:
                env.pop(library_path, None)
        elif getattr(sys, "frozen", False):
            env.pop(library_path, None)
    return env
