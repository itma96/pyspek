# pyspek

Acoustic spectrum analyzer that receives audio files or streams, applies various signal processing algorithms and offers real-time visualizations

Run locally:

- start api: uvicorn src.pyspek.api.main:app --reload
- start celery worker: celery -A src.pyspek.worker.celery_app worker --loglevel=info