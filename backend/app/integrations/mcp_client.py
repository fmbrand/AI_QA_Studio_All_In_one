"""A minimal Model Context Protocol client over stdio (JSON-RPC 2.0, one message per line).

Only what the explore agent needs: initialize, tools/list, tools/call. The server is Playwright MCP running
inside a sandbox container, so the process we talk to is the container engine's `run -i`."""

import json
import queue
import subprocess
import threading
from typing import Any

PROTOCOL_VERSION = "2025-06-18"


class MCPError(Exception):
    pass


class MCPClient:
    def __init__(self, command: list[str], env: dict[str, str], timeout: float = 90.0) -> None:
        self.timeout = timeout
        self._next_id = 0
        self._messages: queue.Queue[dict[str, Any] | None] = queue.Queue()
        self._stderr: list[str] = []
        try:
            self._proc = subprocess.Popen(  # noqa: S603 - argument list from settings, no shell
                command,
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
        except FileNotFoundError as exc:
            raise MCPError(f"Cannot start the MCP server: {command[0]} is not installed") from exc
        # Windows pipes cannot be polled, so readers run on threads.
        threading.Thread(target=self._read_stdout, daemon=True).start()
        threading.Thread(target=self._read_stderr, daemon=True).start()

    def _read_stdout(self) -> None:
        assert self._proc.stdout is not None
        for line in self._proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                self._messages.put(json.loads(line))
            except json.JSONDecodeError:
                continue  # servers sometimes log to stdout; ignore non-protocol lines
        self._messages.put(None)

    def _read_stderr(self) -> None:
        assert self._proc.stderr is not None
        for line in self._proc.stderr:
            self._stderr = [*self._stderr[-40:], line.rstrip()]

    def _send(self, message: dict[str, Any]) -> None:
        assert self._proc.stdin is not None
        try:
            self._proc.stdin.write(json.dumps(message) + "\n")
            self._proc.stdin.flush()
        except (BrokenPipeError, OSError) as exc:
            raise MCPError("The MCP server stopped. " + " ".join(self._stderr[-5:])) from exc

    def request(self, method: str, params: dict[str, Any] | None = None, timeout: float | None = None) -> Any:
        self._next_id += 1
        rid = self._next_id
        self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}})
        while True:
            try:
                msg = self._messages.get(timeout=timeout or self.timeout)
            except queue.Empty as exc:
                raise MCPError(f"No answer from the MCP server to {method}") from exc
            if msg is None:
                raise MCPError("The MCP server exited. " + " ".join(self._stderr[-5:]))
            if "method" in msg and "id" in msg:  # a request from the server: we offer no client features
                self._send({"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": "Not supported"}})
                continue
            if msg.get("id") != rid:
                continue  # notifications and stale replies
            if "error" in msg:
                raise MCPError(str(msg["error"].get("message", msg["error"])))
            return msg.get("result")

    def initialize(self) -> dict[str, Any]:
        result = self.request(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "ai-qa-studio", "version": "1"},
            },
            timeout=max(self.timeout, 120),
        )
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return result

    def list_tools(self) -> list[dict[str, Any]]:
        return self.request("tools/list").get("tools", [])

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return self.request("tools/call", {"name": name, "arguments": arguments})

    def close(self) -> None:
        try:
            if self._proc.stdin:
                self._proc.stdin.close()
            self._proc.wait(timeout=15)
        except (OSError, subprocess.TimeoutExpired):
            self._proc.kill()

    def __enter__(self) -> "MCPClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def text_of(result: dict[str, Any]) -> str:
    """The text parts of a tools/call result."""
    return "\n".join(c.get("text", "") for c in result.get("content", []) if c.get("type") == "text")
