import os
import logging

from pyspek.logging.formatter import LogstashFormatter
from pyspek.logging.handlers import TCPLogstashHandler

ENV = os.getenv("ENV", "dev")
LOGSTASH_HOST = os.getenv("LOGSTASH_HOST", "logstash.dev.proxmox.homelab")
LOGSTASH_PORT = int(os.getenv("LOGSTASH_PORT", "5000"))

FORMAT = '%(asctime)s %(levelname)s %(name)s: %(message)s'


def get_logger(name: str, request_id: str = None, correlation_id: str = None) -> logging.Logger:

    logger = logging.getLogger(name)

    if ENV == "local":
        logger.setLevel(logging.DEBUG)
    else:
        logger.setLevel(logging.INFO)

    # Add console handler
    if not any(isinstance(h, logging.StreamHandler) for h in logger.handlers):
        handler = logging.StreamHandler()
        formatter = logging.Formatter(FORMAT, datefmt='%b %d %H:%M:%S')
        handler.setFormatter(formatter)
        logger.addHandler(handler)

    # Add Logstash handler
    if ENV in ["dev", "prod"]:
        if not any(isinstance(h, TCPLogstashHandler) for h in logger.handlers):
            tag = f"pyspek_{ENV}"
            handler = TCPLogstashHandler(LOGSTASH_HOST, LOGSTASH_PORT, tag)
            formatter = LogstashFormatter(
                fmt=FORMAT, datefmt='%b %d %H:%M:%S', tag=tag)
            handler.setFormatter(formatter)
            logger.addHandler(handler)

    # Add request and correlation ID (optional)
    extra = {}
    if request_id:
        extra["request_id"] = request_id
    if correlation_id:
        extra["correlation_id"] = correlation_id
    if extra:
        logger = logging.LoggerAdapter(logger, extra)

    return logger
