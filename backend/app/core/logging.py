import logging
import sys
from typing import Any, MutableMapping
import structlog

SENSITIVE_PATTERNS = (
    "password",
    "pass",
    "token",
    "secret",
    "auth",
    "api_key",
    "cookie",
    "credential",
    "raw_key",
)


def is_sensitive_key(key: str) -> bool:
    k = key.lower()
    return any(pat in k for pat in SENSITIVE_PATTERNS)


def redact_sensitive_data(val: Any) -> Any:
    if isinstance(val, dict):
        return {k: ("[REDACTED]" if is_sensitive_key(k) else redact_sensitive_data(v)) for k, v in val.items()}
    if isinstance(val, list):
        return [redact_sensitive_data(v) for v in val]
    return val


def redaction_processor(
    logger: logging.Logger, method_name: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    for key in list(event_dict.keys()):
        if is_sensitive_key(key):
            event_dict[key] = "[REDACTED]"
        else:
            event_dict[key] = redact_sensitive_data(event_dict[key])
    return event_dict


RedactionProcessor = redaction_processor


def setup_logging(log_level: str = "INFO") -> None:
    level = getattr(logging, log_level.upper(), logging.INFO)
    logging.basicConfig(format="%(message)s", stream=sys.stdout, level=level)

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.stdlib.filter_by_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.stdlib.add_logger_name,
            structlog.stdlib.add_log_level,
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            redaction_processor,
            structlog.processors.JSONRenderer(),
        ],
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    return structlog.get_logger(name)
