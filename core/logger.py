from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

from config.settings import LOG_FILE, LOG_LEVEL

_LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def setup_logging(
    log_file: Optional[Path] = None,
    level: Optional[str] = None,
) -> logging.Logger:
    """Configure and return the application root logger for Zssfalcon."""
    target_file = Path(log_file) if log_file is not None else LOG_FILE
    target_file.parent.mkdir(parents=True, exist_ok=True)

    resolved_level_name = (level or LOG_LEVEL).upper()
    resolved_level = getattr(logging, resolved_level_name, logging.INFO)

    logger = logging.getLogger("zssfalcon")
    logger.setLevel(resolved_level)
    logger.propagate = False

    # Replace existing file handlers only when target_file is explicitly changed
    # or no handlers exist yet, preventing duplicate log lines.
    target_resolved = str(target_file.resolve())
    has_matching_handler = any(
        isinstance(h, logging.FileHandler)
        and getattr(h, "baseFilename", None) == target_resolved
        for h in logger.handlers
    )

    if not has_matching_handler:
        for handler in list(logger.handlers):
            handler.close()
            logger.removeHandler(handler)

        file_handler = logging.FileHandler(target_file, encoding="utf-8")
        file_handler.setLevel(resolved_level)
        file_handler.setFormatter(logging.Formatter(_LOG_FORMAT, datefmt=_DATE_FORMAT))
        logger.addHandler(file_handler)

    return logger


def get_logger(name: Optional[str] = None) -> logging.Logger:
    """Return a namespaced logger under the 'zssfalcon' hierarchy."""
    root = logging.getLogger("zssfalcon")
    if not root.handlers:
        root = setup_logging()
    if not name or name == "zssfalcon":
        return root
    child_name = name if name.startswith("zssfalcon.") else f"zssfalcon.{name}"
    return logging.getLogger(child_name)
