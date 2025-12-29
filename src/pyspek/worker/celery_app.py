import os
import logging
from celery import Celery
from pyspek.logging.handlers import TCPLogstashHandler


ENV = os.getenv("ENV", "local")
REDIS_URL = os.getenv("REDIS_URL", "redis://redis.dev.proxmox.homelab:6379/0")

app = Celery("pyspek", broker=REDIS_URL)

app.conf.update(
    task_track_started=True,
    task_serializer="json",
    include=['pyspek.worker.tasks'],
)
