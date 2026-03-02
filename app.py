import asyncio
import os
from typing import Any

from dotenv import load_dotenv
from flask import Flask, jsonify, request
from flasgger import Swagger

from mcp_client import MCPGeminiClient, run_chat_sync


load_dotenv()

FLASK_HOST = os.getenv("FLASK_HOST", "127.0.0.1")
FLASK_PORT = int(os.getenv("FLASK_PORT", "8000"))
FLASK_DEBUG = os.getenv("FLASK_DEBUG", "true").strip().lower() == "true"


def format_error(exc: Exception) -> str:
    """Converte le eccezioni in testo leggibile, anche quando sono annidate."""
    if hasattr(exc, "exceptions") and getattr(exc, "exceptions"):
        nested = "; ".join(str(item) for item in exc.exceptions)
        return f"{exc} | details: {nested}"
    return str(exc)


def create_app() -> Flask:
    """Crea l'app Flask e registra gli endpoint REST."""
    app = Flask(__name__)
    Swagger(app)
    client = MCPGeminiClient()

    discovery_status = {"ok": False, "error": ""}
    try:
        asyncio.run(client.discover())
        discovery_status["ok"] = True
    except Exception as exc:
        discovery_status["error"] = format_error(exc)

    @app.get("/health")
    def health() -> Any:
        """Ritorna lo stato dell'API e della discovery iniziale MCP."""
        return jsonify({"status": "ok", "mcp_discovery": discovery_status})

    @app.post("/chat")
    def chat() -> Any:
        """Endpoint CHAT che usa Gemini + MCP.
        ---
        tags:
          - CHAT
        consumes:
          - application/json
        produces:
          - application/json
        parameters:
          - in: body
            name: body
            schema:
              type: object
              required:
                - message
              properties:
                message:
                  type: string
                history:
                  type: array
                  items:
                    type: object
                force_discovery:
                  type: boolean
                  default: false
        responses:
          200:
            description: Risposta chat
          400:
            description: Input non valido
          500:
            description: Errore interno
        """
        payload = request.get_json(silent=True) or {}
        message = payload.get("message", "")
        history = payload.get("history")
        force_discovery = bool(payload.get("force_discovery", False))

        try:
            result = run_chat_sync(
                client=client,
                message=message,
                history=history,
                force_discovery=force_discovery,
            )
            return jsonify(result), 200
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except Exception as exc:
            return jsonify({"error": f"Errore interno: {format_error(exc)}"}), 500

    return app


if __name__ == "__main__":
    application = create_app()
    application.run(host=FLASK_HOST, port=FLASK_PORT, debug=FLASK_DEBUG)
