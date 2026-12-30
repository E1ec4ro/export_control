from __future__ import annotations

import base64
import binascii
import hmac
import io
import json
import os
import uuid
from typing import Any

from docx import Document
from flask import Flask, Response, g, jsonify, request, send_file

from ec_docs.author_certificate import parse_author_certificate
from ec_docs.documents import (
    UploadValidationError,
    apply_highlight_to_docx_bytes,
    apply_highlight_to_pdf_bytes,
    convert_doc_bytes_to_docx_bytes,
    extract_document_text,
    validate_uploaded_bytes,
)
from ec_docs.exporters import (
    OPENPYXL_OK,
    render_excel_conclusion,
    render_fstec_check_docx,
    render_report_docx,
    render_voo_docx,
)
from ec_docs.observability import bind_trace, get_logger

MAX_BODY_BYTES = 60 * 1024 * 1024
DEFAULT_PORT = 8766


def _extract_upload_from_request() -> tuple[bytes, str]:
    if "file" in request.files:
        file_obj = request.files["file"]
        filename = (file_obj.filename or "").strip()
        if not filename:
            raise UploadValidationError("Пустое имя файла")
        return file_obj.read(), filename

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        raise UploadValidationError("Ожидается multipart/form-data или JSON с base64")
    filename = str(payload.get("filename") or payload.get("original_filename") or "").strip()
    b64_data = (
        payload.get("content_base64")
        or payload.get("file_base64")
        or payload.get("original_file_base64")
        or ""
    )
    if not filename or not b64_data:
        raise UploadValidationError("Отсутствует filename или content_base64")
    try:
        raw_bytes = base64.b64decode(b64_data, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise UploadValidationError(f"Некорректный base64: {exc}") from exc
    return raw_bytes, filename


def _is_authorized() -> bool:
    expected = (os.environ.get("EC_DOCS_API_TOKEN") or "").strip()
    if not expected:
        return False
    auth_header = request.headers.get("Authorization") or ""
    if not auth_header.startswith("Bearer "):
        return False
    provided = auth_header[len("Bearer ") :].strip()
    return bool(provided) and hmac.compare_digest(provided, expected)


def create_app() -> Flask:
    flask_app = Flask(__name__)
    flask_app.config["MAX_CONTENT_LENGTH"] = MAX_BODY_BYTES
    logger = get_logger("ec_docs.api")

    @flask_app.before_request
    def _before_request() -> Response | tuple[Response, int] | None:
        req_id = (request.headers.get("X-Request-ID") or "").strip() or uuid.uuid4().hex
        job_id = (request.headers.get("X-Job-ID") or "").strip() or None
        g._trace_binding = bind_trace(request_id=req_id, job_id=job_id)
        g.request_id = req_id
        g.job_id = job_id

        content_len = request.content_length
        if content_len is not None and content_len > MAX_BODY_BYTES:
            return jsonify({"error": "Превышен максимальный размер запроса (60 МБ)"}), 413

        if request.path != "/v1/health":
            if not _is_authorized():
                logger.warning("Unauthorized request", extra={"path": request.path, "method": request.method})
                return jsonify({"error": "Unauthorized"}), 401
        return None

    @flask_app.after_request
    def _after_request(response: Response) -> Response:
        req_id = getattr(g, "request_id", None)
        job_id = getattr(g, "job_id", None)
        if req_id:
            response.headers["X-Request-ID"] = req_id
        if job_id:
            response.headers["X-Job-ID"] = job_id
        logger.info(
            "Request completed",
            extra={"path": request.path, "method": request.method, "status_code": response.status_code},
        )
        binding = getattr(g, "_trace_binding", None)
        if binding is not None:
            binding.__exit__(None, None, None)
            g._trace_binding = None
        return response

    @flask_app.errorhandler(413)
    def _handle_413(_err: Any) -> tuple[Response, int]:
        return jsonify({"error": "Превышен максимальный размер запроса (60 МБ)"}), 413

    @flask_app.get("/v1/health")
    def health() -> tuple[Response, int]:
        return jsonify({"status": "ok", "service": "ec-doc-processor"}), 200

    @flask_app.post("/v1/extract")
    def extract() -> tuple[Response, int]:
        try:
            raw_bytes, filename = _extract_upload_from_request()
            result = extract_document_text(raw_bytes, filename)
            return jsonify(result), 200
        except UploadValidationError as exc:
            return jsonify({"error": str(exc)}), 400
        except Exception:
            logger.exception("Document extraction failed")
            return jsonify({"error": "Ошибка извлечения текста"}), 500

    @flask_app.post("/v1/parse_author_certificate")
    def api_parse_author_certificate() -> tuple[Response, int]:
        try:
            raw_bytes, filename = _extract_upload_from_request()
            validate_uploaded_bytes(raw_bytes, filename)
            result = parse_author_certificate(raw_bytes, filename)
            return jsonify(result), 200
        except UploadValidationError as exc:
            return jsonify({"success": False, "error": str(exc)}), 400
        except Exception:
            logger.exception("Author certificate parsing failed")
            return jsonify({"success": False, "error": "Ошибка разбора авторской справки"}), 500

    @flask_app.post("/v1/export/excel")
    def export_excel() -> Response | tuple[Response, int]:
        if not OPENPYXL_OK:
            return jsonify({"error": "Библиотека openpyxl не установлена"}), 500
        try:
            payload = request.get_json(silent=True) or {}
            excel_bytes, download_name = render_excel_conclusion(payload)
            return send_file(
                io.BytesIO(excel_bytes),
                as_attachment=True,
                download_name=download_name,
                mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        except Exception:
            logger.exception("Excel export failed")
            return jsonify({"error": "Ошибка генерации Excel"}), 500

    @flask_app.post("/v1/export/docx")
    def export_docx() -> Response | tuple[Response, int]:
        try:
            payload = request.get_json(silent=True) or {}
            if payload.get("report_type") == "fstec_check" or "evidence_entries" in payload:
                doc_bytes = render_fstec_check_docx(payload, payload.get("evidence_entries") or [])
                download_name = "fstec_check.docx"
            else:
                doc_bytes = render_report_docx(payload)
                download_name = "report.docx"
            return send_file(
                io.BytesIO(doc_bytes),
                as_attachment=True,
                download_name=download_name,
                mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        except Exception:
            logger.exception("DOCX export failed")
            return jsonify({"error": "Ошибка генерации DOCX"}), 500

    @flask_app.post("/v1/export/voo")
    def export_voo() -> Response | tuple[Response, int]:
        try:
            payload = request.get_json(silent=True) or {}
            doc_bytes, download_name = render_voo_docx(payload)
            return send_file(
                io.BytesIO(doc_bytes),
                as_attachment=True,
                download_name=download_name,
                mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        except Exception:
            logger.exception("VOO DOCX export failed")
            return jsonify({"error": "Ошибка генерации акта ВОО"}), 500

    @flask_app.post("/v1/highlight")
    def highlight() -> Response | tuple[Response, int]:
        try:
            if "file" in request.files:
                file_obj = request.files["file"]
                original_filename = (file_obj.filename or "document").strip()
                original_bytes = file_obj.read()
                raw_meta = request.form.get("payload") or request.form.get("analysis") or "{}"
                data = json.loads(raw_meta) if raw_meta else {}
                ext = validate_uploaded_bytes(original_bytes, original_filename)
            else:
                data = request.get_json(silent=True) or {}
                file_b64 = data.get("original_file_base64") or data.get("content_base64") or ""
                original_filename = (data.get("original_filename") or data.get("filename") or "document").strip()
                ext_hint = (data.get("original_extension") or os.path.splitext(original_filename)[1] or "").lower()
                if not file_b64:
                    return jsonify({"error": "Оригинальный файл не найден в данных запроса."}), 400
                try:
                    original_bytes = base64.b64decode(file_b64, validate=True)
                except (binascii.Error, ValueError):
                    return jsonify({"error": "Некорректный base64 исходного файла."}), 400
                filename_for_validation = (
                    original_filename if os.path.splitext(original_filename)[1] else f"{original_filename}{ext_hint}"
                )
                ext = validate_uploaded_bytes(original_bytes, filename_for_validation)

            fstec = data.get("fstec_analysis") or []
            export_control = data.get("export_control") or []
            locations = data.get("locations") or []

            combined_analysis = []
            for item in fstec:
                if isinstance(item, dict):
                    combined_analysis.append(item)
            for item in export_control:
                if isinstance(item, dict):
                    combined_analysis.append(item)
            for item in locations:
                loc_name = ""
                if isinstance(item, str):
                    loc_name = item.strip()
                elif isinstance(item, dict) and item.get("name"):
                    loc_name = str(item.get("name")).strip()
                if loc_name:
                    combined_analysis.append({"term": loc_name, "status": "controlled"})

            base_name = os.path.splitext(os.path.basename(original_filename))[0] or "document"

            if ext == ".docx":
                highlighted = apply_highlight_to_docx_bytes(original_bytes, combined_analysis)
                return send_file(
                    io.BytesIO(highlighted),
                    as_attachment=True,
                    download_name=f"{base_name}_highlighted.docx",
                    mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )

            if ext == ".doc":
                converted_docx = convert_doc_bytes_to_docx_bytes(original_bytes)
                if not converted_docx:
                    return jsonify({"error": "Не удалось конвертировать .doc в .docx для подсветки."}), 500
                highlighted = apply_highlight_to_docx_bytes(converted_docx, combined_analysis)
                return send_file(
                    io.BytesIO(highlighted),
                    as_attachment=True,
                    download_name=f"{base_name}_highlighted.docx",
                    mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )

            if ext == ".pdf":
                highlighted_pdf = apply_highlight_to_pdf_bytes(original_bytes, combined_analysis)
                return send_file(
                    io.BytesIO(highlighted_pdf),
                    as_attachment=True,
                    download_name=f"{base_name}_highlighted.pdf",
                    mimetype="application/pdf",
                )

            fallback_text = data.get("full_text_original") or extract_document_text(original_bytes, original_filename).get("text", "")
            fallback_doc = Document()
            fallback_doc.add_heading(data.get("title", "Документ"), 0)
            for line in str(fallback_text).split("\n"):
                fallback_doc.add_paragraph(line)
            out = io.BytesIO()
            fallback_doc.save(out)
            out.seek(0)
            highlighted = apply_highlight_to_docx_bytes(out.getvalue(), combined_analysis)
            return send_file(
                io.BytesIO(highlighted),
                as_attachment=True,
                download_name=f"{base_name}_highlighted.docx",
                mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        except UploadValidationError as exc:
            return jsonify({"error": str(exc)}), 400
        except Exception as exc:
            logger.exception("Highlight failed")
            return jsonify({"error": f"Ошибка подсветки документа: {exc}"}), 500

    return flask_app


app = create_app()


if __name__ == "__main__":
    host = os.environ.get("EC_DOCS_HOST", "0.0.0.0")
    port = int(os.environ.get("EC_DOCS_PORT", str(DEFAULT_PORT)))
    app.run(host=host, port=port, debug=False, use_reloader=False)
