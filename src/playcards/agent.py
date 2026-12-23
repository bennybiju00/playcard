"""A minimal agent loop, written by hand so every step is visible.

An agent is a loop: the model looks at the conversation, either answers or
asks for a tool, we run the tool, add the result, and go round again.
"""

import json
import time

import httpx
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from google.genai import errors, types

RETRY_WAITS = [5, 20]  # Seconds. Each wait is longer: give a busy server room


@dataclass
class Tool:
    name: str
    description: str  # The model reads this to decide when to use the tool
    parameters: dict  # JSON Schema for the arguments
    run: Callable[..., Any]
    final: bool = False  # Calling a final tool ends the loop with its result


class ToolError(Exception):
    """A problem the model can fix, such as a bad argument. Sent back to it."""


@dataclass
class AgentResult:
    output: Any
    steps: int
    input_tokens: int
    output_tokens: int
    seconds: float


class AgentFailed(Exception):
    pass


def is_temporary(error: Exception) -> bool:
    """429 = rate limited, 5xx = server trouble, or no reply in time. Waiting may help. 400s never will."""
    if isinstance(error, httpx.TimeoutException):
        return True
    return isinstance(error, errors.APIError) and (error.code == 429 or error.code >= 500)


def call_model(client, model, contents, config, log):
    for attempt, wait in enumerate([*RETRY_WAITS, None], start=1):
        try:
            return client.models.generate_content(model=model, contents=contents, config=config)
        except (errors.APIError, httpx.TimeoutException) as error:
            if wait is None or not is_temporary(error):
                raise
            log("retry", attempt=attempt, error=getattr(error, "code", type(error).__name__), wait=wait)
            time.sleep(wait)


def run_agent(
    client,
    model: str,
    name: str,
    system: str,
    task: str,
    tools: list[Tool],
    max_steps: int = 10,
    trace_dir: Path = Path("traces"),
) -> AgentResult:
    by_name = {tool.name: tool for tool in tools}
    config = types.GenerateContentConfig(
        system_instruction=system,
        tools=[
            types.Tool(
                function_declarations=[
                    types.FunctionDeclaration(
                        name=t.name, description=t.description, parameters_json_schema=t.parameters
                    )
                    for t in tools
                ]
            )
        ],
        # We run the loop ourselves, so turn off the SDK's automatic tool calling
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )
    contents = [types.Content(role="user", parts=[types.Part(text=task)])]

    trace_dir.mkdir(parents=True, exist_ok=True)
    trace_path = trace_dir / f"{time.strftime('%Y%m%d-%H%M%S')}-{name}.jsonl"
    start = time.monotonic()
    input_tokens = output_tokens = 0

    # buffering=1 writes each line at once, so you can watch a run live and keep it if it crashes
    with trace_path.open("w", encoding="utf-8", buffering=1) as trace:

        def log(event: str, **data):
            record = {"t": round(time.monotonic() - start, 2), "agent": name, "event": event, **data}
            trace.write(json.dumps(record, default=str) + "\n")

        log("start", model=model, task=task)
        for step in range(1, max_steps + 1):
            # 1. Think: send the whole conversation, get the next move
            response = call_model(client, model, contents, config, log)
            usage = response.usage_metadata
            step_in = usage.prompt_token_count or 0
            step_out = (usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0)
            input_tokens, output_tokens = input_tokens + step_in, output_tokens + step_out
            calls = response.function_calls or []
            log("model", step=step, input_tokens=step_in, output_tokens=step_out,
                text=response.text if not calls else None,
                calls=[{"name": c.name, "args": c.args} for c in calls])

            if not calls:
                # The model answered in text instead of using a tool: remind it
                contents.append(response.candidates[0].content)
                contents.append(types.Content(role="user", parts=[types.Part(
                    text="Use one of your tools. When done, call the final submit tool.")]))
                continue

            # Keep the model's own turn: newer Gemini models need it to continue
            contents.append(response.candidates[0].content)

            # 2. Act: run every requested tool. 3. Observe: send back the results
            results = []
            for call in calls:
                tool = by_name.get(call.name)
                try:
                    if tool is None:
                        raise ToolError(f"Unknown tool {call.name}")
                    output = tool.run(**(call.args or {}))
                    if tool.final:
                        log("finish", output=output)
                        return AgentResult(output, step, input_tokens, output_tokens,
                                           round(time.monotonic() - start, 1))
                    reply = {"result": output}
                except (ToolError, TypeError) as error:
                    reply = {"error": str(error)}  # Feedback the model can act on
                log("tool", name=call.name, reply=str(reply)[:500])
                results.append(types.Part.from_function_response(name=call.name, response=reply))
            contents.append(types.Content(role="user", parts=results))

        log("failed", reason="step limit")
    raise AgentFailed(f"{name} did not finish within {max_steps} steps; see {trace_path}")
