"""
errors.py
~~~~~~~~~
Centralised HTTP error handlers.
Every error in the application returns a consistent JSON envelope:
    {"error": "<human-readable message>"}
"""

import logging
from flask import jsonify

logger = logging.getLogger(__name__)


def register_error_handlers(app) -> None:
    @app.errorhandler(400)
    def bad_request(exc):
        return jsonify({"error": str(exc.description)}), 400

    @app.errorhandler(404)
    def not_found(_exc):
        return jsonify({"error": "Resource not found."}), 404

    @app.errorhandler(413)
    def payload_too_large(_exc):
        return jsonify({"error": "Upload exceeds the maximum allowed size (50 MB)."}), 413

    @app.errorhandler(500)
    def internal_error(exc):
        logger.exception("Unhandled server error: %s", exc)
        return jsonify({"error": "An unexpected server error occurred."}), 500
