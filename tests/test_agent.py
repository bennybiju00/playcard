from google.genai import types

from playcards.agent import AgentFailed, Tool, ToolError, run_agent


def reply(*calls: tuple[str, dict]) -> types.GenerateContentResponse:
    parts = [types.Part(function_call=types.FunctionCall(name=n, args=a)) for n, a in calls]
    return types.GenerateContentResponse(
        candidates=[types.Candidate(content=types.Content(role="model", parts=parts))],
        usage_metadata=types.GenerateContentResponseUsageMetadata(
            prompt_token_count=10, candidates_token_count=5
        ),
    )


class FakeClient:
    """Plays back scripted model replies, so tests need no network or money."""

    def __init__(self, *replies):
        self.replies, self.seen = list(replies), []
        self.models = self

    def generate_content(self, model, contents, config):
        self.seen.append(list(contents))
        return self.replies.pop(0)


def check(value: int) -> str:
    if value < 0:
        raise ToolError("value must be positive")
    return "ok"


TOOLS = [
    Tool("check", "", {}, check),
    Tool("submit", "", {}, lambda answer: answer, final=True),
]


def test_tool_errors_go_back_to_the_model_and_it_recovers(tmp_path):
    client = FakeClient(reply(("check", {"value": -1})), reply(("check", {"value": 1})),
                        reply(("submit", {"answer": 42})))
    result = run_agent(client, "m", "t", "sys", "task", TOOLS, trace_dir=tmp_path)

    assert result.output == 42 and result.steps == 3 and result.input_tokens == 30
    error_reply = client.seen[1][-1].parts[0].function_response.response
    assert error_reply == {"error": "value must be positive"}


def test_step_limit_stops_a_runaway_agent(tmp_path):
    client = FakeClient(*[reply(("check", {"value": 1}))] * 3)
    try:
        run_agent(client, "m", "t", "sys", "task", TOOLS, max_steps=3, trace_dir=tmp_path)
        raise AssertionError("expected AgentFailed")
    except AgentFailed:
        pass
    assert len(list(tmp_path.iterdir())) == 1  # The trace is kept for debugging


def test_temporary_errors_are_retried(tmp_path, monkeypatch):
    from google.genai import errors

    import playcards.agent

    monkeypatch.setattr(playcards.agent.time, "sleep", lambda seconds: None)
    busy = errors.ServerError(503, {"error": {"message": "busy"}})
    client = FakeClient(busy, reply(("submit", {"answer": 1})))
    client.generate_content = lambda **kw: (
        (_ for _ in ()).throw(r) if isinstance(r := client.replies.pop(0), Exception) else r
    )
    assert run_agent(client, "m", "t", "sys", "task", TOOLS, trace_dir=tmp_path).output == 1
