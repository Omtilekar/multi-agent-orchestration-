"""
Prints what a model really answers as the email agent, for one made-up email. For models that give no usable answer.

    uv run python bench/look.py hf.co/mradermacher/turbo-ai-7b-GGUF:Q4_K_M
"""
import asyncio, os, sys
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import harness.agents.run as run_module
from harness.agents.flow import answer_question
from harness.connectors.gmail import FakeInbox
from harness.core.task_board import TaskBoard
from harness.llm import LlmSettings, LocalLlm
from harness.schemas import Email
from harness.storage import AuditRepository, Database, TaskRepository


class Loud(LocalLlm):
    async def generate_content_async(self, llm_request, stream=False):
        print(f"--- asked, tools: {sorted(llm_request.tools_dict)}, form: {bool(llm_request.config.response_schema)}")
        async for reply in super().generate_content_async(llm_request, stream):
            for part in (reply.content.parts if reply.content else None) or []:
                if part.function_call:
                    print(f"CALLS {part.function_call.name} {part.function_call.args}")
                elif part.text:
                    print(f"SAYS  {part.text[:600]!r}")
            print(f"      finish: {reply.finish_reason}, error: {reply.error_code}")
            yield reply


def main():
    run_module.LocalLlm = Loud
    now = datetime.now().astimezone()
    email = Email(id="0", received_at=now - timedelta(minutes=5), sender="Ana Ruiz <ana@ruiz.example>", subject="Keys",
                  unread=True, body="I left your keys with the neighbour. Can you pick them up by Friday? Ana")
    settings = LlmSettings.from_env({"HARNESS_MODEL": f"ollama_chat/{sys.argv[1]}", "OLLAMA_API_BASE": os.environ.get("OLLAMA_API_BASE", "")})
    with TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        database = Database(Path(folder) / "harness.db")
        run = run_module.Run(run_id="look", inbox=FakeInbox([email]), settings=settings, audit=AuditRepository(database),
                             board=TaskBoard(TaskRepository(database)), now=now)
        try:
            print("RESULT", asyncio.run(answer_question(run, "What is new in my email today?")))
        except Exception as error:
            print(f"FAILED {type(error).__name__}: {error}")


if __name__ == "__main__":
    main()
