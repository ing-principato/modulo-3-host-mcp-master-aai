import asyncio
import json
import os
from contextlib import asynccontextmanager
from typing import Any

import requests
from dotenv import load_dotenv
from mcp import ClientSession
from mcp.client.sse import sse_client


load_dotenv()

MCP_SERVER_URL = os.getenv("MCP_SERVER_URL", "http://127.0.0.1:5000/sse")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")


class MCPGeminiClient:
    """Client che integra discovery MCP, chiamate tool e richieste Gemini."""

    def __init__(self) -> None:
        """Inizializza la cache in memoria usata per la discovery di tool e prompt."""
        self.discovery_cache: dict[str, Any] | None = None

    def _choose_prompt_name(self, prompts: list[dict[str, Any]]) -> str | None:
        """Sceglie automaticamente il prompt MCP migliore da usare, se presente."""
        if not prompts:
            return None

        for prompt in prompts:
            name = (prompt.get("name") or "").lower()
            description = (prompt.get("description") or "").lower()
            if "usage" in name or "instruction" in name or "usage" in description:
                return prompt.get("name")

        return prompts[0].get("name")

    @asynccontextmanager
    async def _session(self):
        """Apre una sessione MCP in SSE verso il server configurato nel file .env."""
        async with sse_client(MCP_SERVER_URL) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                yield session

    def _gemini_text(self, prompt: str) -> str:
        """Invia un prompt a Gemini e restituisce il testo della risposta."""
        if not GEMINI_API_KEY:
            raise ValueError("GEMINI_API_KEY non configurata nel file .env")

        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{GEMINI_MODEL}:generateContent?key={GEMINI_API_KEY}"
        )
        payload = {"contents": [{"role": "user", "parts": [{"text": prompt}]}]}
        response = requests.post(url, json=payload, timeout=60)
        data = response.json()

        if response.status_code >= 400:
            message = data.get("error", {}).get("message", response.text)
            raise RuntimeError(f"Errore Gemini HTTP {response.status_code}: {message}")

        parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        text = "\n".join(p.get("text", "") for p in parts if "text" in p).strip()
        if not text:
            raise RuntimeError("Gemini non ha restituito testo.")
        return text

    async def discover(self, force: bool = False) -> dict[str, Any]:
        """Esegue la discovery MCP (tool e prompt) e la salva in cache per riuso."""
        if self.discovery_cache is not None and not force:
            return self.discovery_cache

        async with self._session() as session:
            tools = [t.model_dump() for t in (await session.list_tools()).tools]
            prompts = [p.model_dump() for p in (await session.list_prompts()).prompts]

            prompt_text = ""
            selected_prompt_name = self._choose_prompt_name(prompts)
            if selected_prompt_name:
                prompt_result = await session.get_prompt(selected_prompt_name, {})
                texts: list[str] = []
                for msg in prompt_result.messages:
                    content = getattr(msg, "content", None)
                    if content is not None and getattr(content, "type", "") == "text":
                        texts.append(getattr(content, "text", ""))
                prompt_text = "\n".join(t for t in texts if t).strip()

        self.discovery_cache = {
            "tools": tools,
            "prompts": prompts,
            "prompt_text": prompt_text,
            "selected_prompt_name": selected_prompt_name,
        }
        return self.discovery_cache

    async def _call_tool(self, tool_name: str, arguments: dict[str, Any]) -> str:
        """Chiama un singolo tool MCP e converte il risultato in testo semplice."""
        async with self._session() as session:
            result = await session.call_tool(name=tool_name, arguments=arguments)
            texts: list[str] = []
            for block in result.content:
                if getattr(block, "type", "") == "text":
                    texts.append(getattr(block, "text", ""))
            return "\n".join(t for t in texts if t).strip()

    async def chat(
        self,
        message: str,
        history: list[dict[str, str]] | None = None,
        force_discovery: bool = False,
    ) -> dict[str, Any]:
        """Gestisce una chat semplice: decisione tool (max 1 chiamata) e risposta finale."""
        if not message or not message.strip():
            raise ValueError("Il campo 'message' e' obbligatorio.")

        data = await self.discover(force=force_discovery)
        tools = data["tools"]
        prompt_text = data["prompt_text"] or "Usa i tool MCP solo quando servono."
        history_text = json.dumps(history or [], ensure_ascii=False)

        decision_prompt = (
            f"{prompt_text}\n\n"
            "Decidi se usare un tool MCP per rispondere all'utente.\n"
            "Rispondi SOLO con JSON valido:\n"
            '{"action":"tool","tool_name":"nome_tool","arguments":{...}} oppure '
            '{"action":"final","answer":"..."}\n\n'
            f"Tool disponibili:\n{json.dumps(tools, ensure_ascii=False)}\n\n"
            f"History: {history_text}\n"
            f"User: {message}"
        )

        decision_text = self._gemini_text(decision_prompt)
        try:
            decision = json.loads(decision_text)
        except json.JSONDecodeError:
            return {
                "answer": decision_text,
                "model": GEMINI_MODEL,
                "mcp_server_url": MCP_SERVER_URL,
                "tool_used": None,
            }

        if decision.get("action") == "final":
            return {
                "answer": decision.get("answer", ""),
                "model": GEMINI_MODEL,
                "mcp_server_url": MCP_SERVER_URL,
                "tool_used": None,
            }

        if decision.get("action") == "tool":
            tool_name = decision.get("tool_name", "")
            arguments = decision.get("arguments", {})
            if not tool_name:
                raise RuntimeError("Gemini ha richiesto un tool senza nome.")
            if not isinstance(arguments, dict):
                raise RuntimeError("Gli argomenti del tool devono essere un oggetto JSON.")

            tool_output = await self._call_tool(tool_name, arguments)
            final_prompt = (
                f"{prompt_text}\n\n"
                "Rispondi in italiano usando il risultato del tool.\n"
                f"Domanda utente: {message}\n"
                f"Tool usato: {tool_name}\n"
                f"Output tool:\n{tool_output}"
            )
            final_answer = self._gemini_text(final_prompt)
            return {
                "answer": final_answer,
                "model": GEMINI_MODEL,
                "mcp_server_url": MCP_SERVER_URL,
                "tool_used": {"name": tool_name, "arguments": arguments, "output": tool_output},
            }

        raise RuntimeError("Risposta JSON di Gemini non valida (action mancante o non supportata).")


def run_chat_sync(
    client: MCPGeminiClient,
    message: str,
    history: list[dict[str, str]] | None = None,
    force_discovery: bool = False,
) -> dict[str, Any]:
    """Wrapper sincrono per usare la chat asincrona dentro endpoint Flask standard."""
    return asyncio.run(client.chat(message=message, history=history, force_discovery=force_discovery))
