"""Starts the news MCP server and calls its two tools. Every call goes to the audit log."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import sys
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client
from pydantic import BaseModel

from harness.core.tracing import begin
from harness.schemas import (
    Article,
    HeadlineList,
    StepKind,
    StepStatus,
    ToolCallRecord,
    ToolCallStatus,
)
from harness.storage import AuditRepository

logger = logging.getLogger(__name__)

AGENT_NAME = "news"
_TIMEOUT_S = 90
# The server gets no other settings: only what it needs to reach the internet on a network with a proxy.
_PASSED_ON = ("HTTPS_PROXY", "https_proxy", "NO_PROXY", "no_proxy", "SSL_CERT_FILE")


class NewsError(Exception):
    """The news server failed. Holds only the name of the cause."""


class NewsClient:
    def __init__(self, client: Client, audit: AuditRepository, run_id: str) -> None:
        self._client = client
        self._audit = audit
        self._run_id = run_id

    async def list_headlines(self) -> HeadlineList:
        return await self._call("list_headlines", {}, HeadlineList)

    async def read_article(self, article_id: str) -> Article:
        return await self._call("read_article", {"article_id": article_id}, Article)

    async def _call[T: BaseModel](self, tool: str, args: dict[str, str], kind: type[T]) -> T:
        trace = begin(self._audit, self._run_id, StepKind.TOOL, tool, AGENT_NAME)
        started = time.perf_counter()
        status, error_type, digest = ToolCallStatus.ERROR, None, None
        try:
            reply = await self._client.call_tool(tool, args)
            if reply.is_error:
                error_type = "ErrorResult"
            else:
                result = kind.model_validate(reply.structured_content)
                digest = hashlib.sha256(result.model_dump_json().encode()).hexdigest()
                status = ToolCallStatus.OK
                return result
        except asyncio.CancelledError:
            status, error_type = ToolCallStatus.CANCELLED, "CancelledError"
            raise
        except Exception as error:
            error_type = type(error).__name__
        finally:
            trace.end(StepStatus(status), error_type)
            self._record(
                ToolCallRecord(
                    run_id=self._run_id,
                    agent=AGENT_NAME,
                    tool=tool,
                    status=status,
                    duration_s=time.perf_counter() - started,
                    args=json.dumps(args),
                    result_sha256=digest,
                    error_type=error_type,
                )
            )
        raise NewsError(f"{tool} failed: {error_type}")

    def _record(self, call: ToolCallRecord) -> None:
        """A broken audit log must not lose a good answer."""
        try:
            self._audit.record_tool_call(call)
        except Exception as error:
            logger.error("tool_call record failed: %s (run %s)", type(error).__name__, self._run_id)


@asynccontextmanager
async def open_news(
    audit: AuditRepository, run_id: str, fake_folder: Path | None = None
) -> AsyncIterator[NewsClient]:
    """Runs the server for as long as the block. `fake_folder` holds made-up news for tests."""
    fake = ["--fake", str(fake_folder)] if fake_folder else []
    server = StdioServerParameters(
        command=sys.executable,
        # -I: no modules from other folders.
        args=["-I", "-m", "harness.connectors.news.server", *fake],
        env={name: os.environ[name] for name in _PASSED_ON if name in os.environ},
    )
    with Path(os.devnull).open("w") as nowhere:  # its log lines would land between the headlines
        async with Client(
            stdio_client(server, errlog=nowhere), read_timeout_seconds=_TIMEOUT_S
        ) as client:
            yield NewsClient(client, audit, run_id)
