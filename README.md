# Host/Client MCP - Versione Aula (Semplificata)

Struttura minima in 2 file:
- `app.py` -> API REST Flask + Swagger
- `mcp_client.py` -> logica MCP SSE + Gemini

## Cosa fa
- Discovery iniziale dei tool/prompt dal server MCP (Modulo 2)
- Selezione automatica del prompt MCP (non va configurato nell'env)
- Endpoint `POST /chat`
- Flusso semplice: Gemini decide se usare un tool (max 1 tool-call), poi risposta finale

## Setup (solo virtual environment)
```powershell
cd "C:\Users\principato\Desktop\Documenti Unipa\Materiale Lezioni\Codice\Docenza Master - Modulo 3 - Host-Client MCP"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

## Configurazione `.env`
- `FLASK_HOST=127.0.0.1`
- `FLASK_PORT=8000`
- `FLASK_DEBUG=true`
- `MCP_SERVER_URL=http://127.0.0.1:5000/sse`
- `GEMINI_API_KEY=...`
- `GEMINI_MODEL=gemini-2.5-flash`

## Avvio
```powershell
.\.venv\Scripts\python.exe .\app.py
```

## Test
- Swagger: `http://127.0.0.1:8000/apidocs`
- Health: `http://127.0.0.1:8000/health`
- Chat: `POST http://127.0.0.1:8000/chat`

Body esempio:
```json
{
  "message": "Quali sono i punti principali del regolamento?",
  "history": [],
  "force_discovery": false
}
```
