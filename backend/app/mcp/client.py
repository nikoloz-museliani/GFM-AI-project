"""Minimal MCP stdio client with a local in-process fallback.

The real transport spawns `python -m app.mcp.server` as a separate process. If
the environment cannot spawn it (e.g. locked-down sandbox), we fall back to the
same tool dispatcher and record that honestly in the agent run.
"""
from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

from ..agents.tools import dispatch, tool_list
from ..config import BACKEND_DIR, settings
from ..db import SessionLocal
from . import server as mcp_server


class MCPError(RuntimeError):
    pass


class MCPClient:
    transport = "stdio"

    def __init__(self, family_id: str, user_id: str, actor: str = "agent"):
        self.family_id = family_id
        self.user_id = user_id
        self.actor = actor
        self._process: subprocess.Popen | None = None
        self._queue: queue.Queue = queue.Queue()
        self._stderr_tail: list[str] = []
        self._next_id = 0

    # ---- lifecycle ----
    def __enter__(self) -> "MCPClient":
        self.start()
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def start(self) -> None:
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        env["PYTHONPATH"] = str(BACKEND_DIR) + os.pathsep + env.get("PYTHONPATH", "")
        self._process = subprocess.Popen(
            [
                sys.executable,
                "-u",
                "-m",
                "app.mcp.server",
                "--family-id",
                self.family_id,
                "--user-id",
                self.user_id,
                "--actor",
                self.actor,
            ],
            cwd=str(BACKEND_DIR),
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            bufsize=1,
        )
        threading.Thread(target=self._read_stdout, daemon=True).start()
        threading.Thread(target=self._read_stderr, daemon=True).start()
        init = self.request("initialize", {"protocolVersion": mcp_server.PROTOCOL_VERSION, "capabilities": {}, "clientInfo": {"name": "family-ai-backend", "version": "1.0"}})
        if "serverInfo" not in init:
            raise MCPError("MCP initialize failed")
        self.notify("notifications/initialized", {})

    def _read_stdout(self) -> None:
        assert self._process and self._process.stdout
        for line in self._process.stdout:
            self._queue.put(line)
        self._queue.put(None)

    def _read_stderr(self) -> None:
        assert self._process and self._process.stderr
        for line in self._process.stderr:
            self._stderr_tail.append(line.rstrip())
            self._stderr_tail = self._stderr_tail[-20:]

    def close(self) -> None:
        if self._process:
            try:
                self._process.stdin and self._process.stdin.close()
                self._process.terminate()
                self._process.wait(timeout=5)
            except Exception:
                try:
                    self._process.kill()
                except Exception:
                    pass
            self._process = None

    # ---- protocol ----
    def _write(self, payload: dict[str, Any]) -> None:
        if not self._process or not self._process.stdin:
            raise MCPError("MCP process is not running")
        try:
            self._process.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
            self._process.stdin.flush()
        except (BrokenPipeError, OSError) as exc:
            raise MCPError("MCP process pipe closed") from exc

    def notify(self, method: str, params: dict[str, Any]) -> None:
        self._write({"jsonrpc": "2.0", "method": method, "params": params})

    def request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        self._next_id += 1
        request_id = self._next_id
        self._write({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params})
        deadline = settings.mcp_timeout_seconds
        try:
            line = self._queue.get(timeout=deadline)
        except queue.Empty as exc:
            raise MCPError(f"MCP timeout after {deadline}s on {method}") from exc
        if line is None:
            raise MCPError(f"MCP process exited. stderr: {' | '.join(self._stderr_tail[-5:])}")
        payload = json.loads(line)
        if payload.get("id") != request_id:
            raise MCPError(f"Unexpected MCP response id: {payload.get('id')}")
        if "error" in payload:
            raise MCPError(str(payload["error"]))
        return payload.get("result") or {}

    def list_tools(self) -> list[dict[str, Any]]:
        return self.request("tools/list", {}).get("tools", [])

    def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        result = self.request("tools/call", {"name": name, "arguments": arguments})
        content = result.get("content") or []
        if not content:
            return {}
        text = content[0].get("text", "{}")
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return {"raw": text}


class LocalMCPClient:
    """In-process fallback implementing the same interface. Clearly reported."""

    transport = "local-fallback"

    def __init__(self, family_id: str, user_id: str, actor: str = "agent"):
        self.ctx = {"family_id": family_id, "user_id": user_id, "actor": actor}

    def __enter__(self) -> "LocalMCPClient":
        return self

    def __exit__(self, *exc) -> None:
        return None

    def start(self) -> None:
        return None

    def list_tools(self) -> list[dict[str, Any]]:
        return tool_list()

    def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        db = SessionLocal()
        try:
            return dispatch(db, name, arguments, self.ctx)
        finally:
            db.close()

    def close(self) -> None:
        return None


def open_client(family_id: str, user_id: str, actor: str = "agent") -> tuple[Any, str | None]:
    """Returns (client, fallback_reason). Never raises for transport problems."""
    if settings.mcp_transport == "local":
        return LocalMCPClient(family_id, user_id, actor), "configured local transport"
    client = MCPClient(family_id, user_id, actor)
    try:
        client.start()
        return client, None
    except Exception as exc:
        client.close()
        return LocalMCPClient(family_id, user_id, actor), f"stdio MCP unavailable ({exc})"
