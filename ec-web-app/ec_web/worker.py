from __future__ import annotations

import json
import os
import signal
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from .clients import CoreEngineClient, DocProcessorClient
from .models import ActivityLog, AnalysisJob, ArticleHistory, User, db
from .observability import bind_trace, configure_logging

JOB_QUEUE_KEY = "ec:jobs:queue"


def job_channel(job_id: str) -> str:
    return f"ec:job:{job_id}"


class RedisQueueBackend:
    def __init__(self, redis_client: Any, key: str = JOB_QUEUE_KEY) -> None:
        self.redis = redis_client
        self.key = key

    def enqueue(self, item: dict[str, Any]) -> None:
        self.redis.rpush(self.key, json.dumps(item, ensure_ascii=False))

    def position(self, job_id: str) -> int | None:
        try:
            items = self.redis.lrange(self.key, 0, -1)
        except Exception:
            return None
        for idx, raw in enumerate(items or (), 1):
            try:
                text = raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)
                parsed = json.loads(text)
                if isinstance(parsed, dict) and str(parsed.get("job_id") or "") == str(job_id):
                    return idx
            except Exception:
                continue
        return None

    def dequeue(self, timeout: int = 1) -> dict[str, Any] | None:
        try:
            popped = self.redis.blpop(self.key, timeout=timeout)
        except Exception as exc:
            if "Timeout" in type(exc).__name__ or "timeout" in str(exc).lower():
                return None
            time.sleep(1)
            return None
        if not popped:
            return None
        _, raw = popped
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        return json.loads(raw)


class RedisPubSubBackend:
    def __init__(self, redis_client: Any) -> None:
        self.redis = redis_client

    def publish(self, channel: str, event: dict[str, Any]) -> None:
        self.redis.publish(channel, json.dumps(event, ensure_ascii=False))

    def subscribe(self, channel: str):
        pubsub = self.redis.pubsub(ignore_subscribe_messages=True)
        pubsub.subscribe(channel)
        return pubsub


def _sanitize_result_payload(result: dict[str, Any]) -> dict[str, Any]:
    cleaned = dict(result)
    cleaned.pop("original_file_base64", None)
    return cleaned


def process_job(
    app: Any,
    job_id: str,
    payload: dict[str, Any] | None = None,
    *,
    core_client: CoreEngineClient | None = None,
    doc_client: DocProcessorClient | None = None,
    pubsub_backend: Any = None,
) -> bool:
    logger = configure_logging("worker", log_dir=app.config.get("LOG_DIR"))
    core = core_client or app.extensions["core_client"]
    docs = doc_client or app.extensions["doc_client"]
    pubsub = pubsub_backend if pubsub_backend is not None else app.extensions.get("pubsub_backend")
    job_payload = payload or {}
    request_id = str(job_payload.get("request_id") or uuid.uuid4().hex)

    def _emit(event: dict[str, Any]) -> None:
        if pubsub is not None:
            try:
                pubsub.publish(job_channel(job_id), event)
            except Exception:
                logger.warning("Failed to publish job progress event")

    with app.app_context():
        job = db.session.get(AnalysisJob, job_id)
        if job is None:
            logger.error("Job not found", extra={"event": "job_missing", "job_id": job_id})
            return False

        user = db.session.get(User, job.user_id)
        with bind_trace(request_id=request_id, job_id=job_id, user_id=job.user_id):
            started = time.monotonic()
            logger.info("Worker started job", extra={"event": "job_started"})
            try:
                job.status = "processing"
                job.step_status = "extracting"
                job.progress = 5
                job.message = "Чтение документа..."
                job.updated_at = datetime.now()
                db.session.commit()
                _emit({"type": "progress", "status": "processing", "progress": 5, "message": job.message})

                text = str(job_payload.get("extracted_text") or "")
                page_count = int(job_payload.get("page_count") or 1)
                if not text:
                    stored = Path(job.stored_file_path)
                    if not stored.is_file():
                        raise FileNotFoundError("Stored article file missing")
                    extracted = docs.extract(
                        stored.read_bytes(),
                        job.filename or stored.name,
                        request_id=request_id,
                        job_id=job_id,
                    )
                    text = str(extracted.get("text") or "")
                    page_count = int(extracted.get("page_count") or 1)

                if not text.strip():
                    raise ValueError("Файл не содержит извлекаемого текстового слоя")

                options = dict(job_payload.get("options") or {})
                doc_meta = {
                    "filename": job.filename,
                    "page_count": page_count,
                }
                if job_payload.get("author_cert_title"):
                    doc_meta["title"] = job_payload["author_cert_title"]
                if job_payload.get("author_cert_authors"):
                    doc_meta["authors"] = job_payload["author_cert_authors"]
                if job_payload.get("author_cert_affiliation"):
                    doc_meta["affiliation"] = job_payload["author_cert_affiliation"]

                core_req = {
                    "text": text,
                    "document_metadata": doc_meta,
                    "options": options,
                }

                final_result: dict[str, Any] | None = None
                for event in core.analyze_stream(
                    core_req,
                    request_id=request_id,
                    job_id=job_id,
                    user_id=job.user_id,
                ):
                    ev_type = event.get("type")
                    if ev_type == "progress":
                        prog = int(event.get("progress") or job.progress)
                        msg = str(event.get("message") or "")
                        step_st = str(event.get("status") or "processing")
                        job.progress = max(job.progress, min(prog, 99))
                        job.step_status = step_st
                        job.message = msg
                        job.updated_at = datetime.now()
                        db.session.commit()
                        _emit({
                            "type": "progress",
                            "status": "processing",
                            "step_status": step_st,
                            "progress": job.progress,
                            "message": msg,
                        })
                    elif ev_type == "error":
                        raise RuntimeError(str(event.get("error") or "analysis_failed"))
                    elif ev_type == "result":
                        raw_res = event.get("result")
                        if isinstance(raw_res, dict):
                            final_result = raw_res

                if final_result is None:
                    raise RuntimeError("Empty result from ec-core-engine")

                cleaned = _sanitize_result_payload(final_result)
                ext = Path(job.filename or job.stored_file_path).suffix.lower()
                acct_fio = (getattr(user, "full_name", "") or "").strip() if user else ""
                op_fio = str(job_payload.get("operator_fio") or "").strip()
                user_email = (getattr(user, "email", "") or "") if user else ""
                analyzed_by = (acct_fio or op_fio or user_email).strip()[:256]

                cleaned["original_filename"] = job.filename
                cleaned["original_extension"] = ext
                cleaned["stored_file_path"] = job.stored_file_path
                cleaned["job_id"] = job.id
                cleaned["analyzed_by"] = analyzed_by
                cleaned["model"] = options.get("model") or cleaned.get("model") or ""
                cleaned["software_tech_mode"] = bool(options.get("software_tech_mode"))
                if options.get("manual_keywords") is not None:
                    cleaned["manual_keywords"] = list(options.get("manual_keywords") or [])
                if job_payload.get("author_cert_title"):
                    cleaned["title"] = job_payload["author_cert_title"]
                if job_payload.get("author_cert_affiliation"):
                    cleaned["affiliation"] = job_payload["author_cert_affiliation"]
                if job_payload.get("author_cert_authors") and not cleaned.get("authors"):
                    cleaned["authors"] = job_payload["author_cert_authors"]

                title = str(cleaned.get("title") or job.filename or "Без названия").strip()[:512]
                raw_authors = cleaned.get("authors")
                if isinstance(raw_authors, list):
                    authors = ", ".join(str(a).strip() for a in raw_authors if str(a).strip())[:512]
                    cleaned["authors_list"] = list(raw_authors)
                    cleaned["authors"] = authors
                else:
                    authors = str(raw_authors or "").strip()[:512]
                result_str = json.dumps(cleaned, ensure_ascii=False)

                ArticleHistory.query.filter_by(user_id=job.user_id, title=title).delete()
                hist = ArticleHistory(
                    user_id=job.user_id,
                    title=title,
                    authors=authors,
                    analyzed_by=analyzed_by,
                    original_filename=job.filename,
                    stored_file_path=job.stored_file_path,
                    result_json=result_str,
                    created_at=datetime.now(),
                )
                db.session.add(hist)
                db.session.flush()
                cleaned["history_id"] = hist.id
                hist.result_json = json.dumps(cleaned, ensure_ascii=False)

                if user is not None:
                    user.last_use = datetime.now()
                db.session.add(ActivityLog(user_id=job.user_id, action_type="ai_process", timestamp=datetime.now()))

                job.status = "completed"
                job.step_status = "done"
                job.progress = 100
                job.message = "Готово!"
                job.result_json = hist.result_json
                job.error_message = None
                job.updated_at = datetime.now()
                db.session.commit()

                _emit({
                    "type": "result",
                    "status": "completed",
                    "progress": 100,
                    "message": "Готово!",
                    "result": cleaned,
                })
                duration_ms = round((time.monotonic() - started) * 1000, 2)
                logger.info(
                    "Worker completed job",
                    extra={"event": "job_completed", "duration_ms": duration_ms, "status": "completed"},
                )
                return True

            except Exception:
                db.session.rollback()
                duration_ms = round((time.monotonic() - started) * 1000, 2)
                logger.exception(
                    "Worker job failed",
                    extra={"event": "job_failed", "duration_ms": duration_ms, "status": "failed"},
                )
                job_err = db.session.get(AnalysisJob, job_id)
                if job_err is not None:
                    job_err.status = "failed"
                    job_err.step_status = "error"
                    job_err.message = "Ошибка выполнения анализа"
                    job_err.error_message = "Ошибка выполнения анализа"
                    job_err.updated_at = datetime.now()
                    db.session.commit()
                _emit({
                    "type": "error",
                    "status": "failed",
                    "error": "Ошибка выполнения анализа",
                })
                return False


class RedisJobWorker:
    def __init__(
        self,
        *,
        app: Any,
        queue_backend: Any = None,
        pubsub_backend: Any = None,
        core_client: CoreEngineClient | None = None,
        doc_client: DocProcessorClient | None = None,
    ) -> None:
        self.app = app
        self.queue = queue_backend if queue_backend is not None else app.extensions.get("queue_backend")
        self.pubsub = pubsub_backend if pubsub_backend is not None else app.extensions.get("pubsub_backend")
        self.core_client = core_client or app.extensions["core_client"]
        self.doc_client = doc_client or app.extensions["doc_client"]
        self._stop = False

    def stop(self) -> None:
        self._stop = True

    def run_once(self, timeout: int = 1) -> str | None:
        if self.queue is None:
            return None
        item = self.queue.dequeue(timeout=timeout)
        if not item:
            return None
        job_id = str(item.get("job_id") or "")
        if not job_id:
            return None
        process_job(
            self.app,
            job_id,
            item,
            core_client=self.core_client,
            doc_client=self.doc_client,
            pubsub_backend=self.pubsub,
        )
        return job_id

    def run_forever(self, poll_timeout: int = 5) -> None:
        while not self._stop:
            self.run_once(timeout=poll_timeout)


def main() -> None:
    from .app_factory import create_app

    application = create_app({"SERVICE_ROLE": "worker"})
    configure_logging("worker", log_dir=application.config.get("LOG_DIR"))
    worker = RedisJobWorker(app=application)

    def _handle_sig(_signum, _frame):
        worker.stop()

    signal.signal(signal.SIGTERM, _handle_sig)
    signal.signal(signal.SIGINT, _handle_sig)
    concurrency = max(1, int(os.getenv("EC_WORKER_CONCURRENCY", "1") or "1"))
    if concurrency == 1:
        worker.run_forever()
    else:
        from concurrent.futures import ThreadPoolExecutor

        def _loop():
            worker.run_forever()

        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            futures = [pool.submit(_loop) for _ in range(concurrency)]
            for fut in futures:
                fut.result()


if __name__ == "__main__":
    main()

