"""Creating the Gemini client, with a fallback model when the main one is overloaded."""

import httpx

DEFAULT_MODEL = "gemini-3.5-flash-lite"
FALLBACK_MODEL = "gemini-3.5-flash"
REQUEST_TIMEOUT_MS = 120_000  # Never wait forever for one reply


def with_fallback(model: str, run):
    from google import genai
    from google.genai import errors, types

    from playcards.agent import is_temporary

    client = genai.Client(http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT_MS))
    try:
        return model, run(client, model)
    except (errors.APIError, httpx.TimeoutException) as error:
        if not is_temporary(error) or model == FALLBACK_MODEL:
            raise
        # Restart rather than switch mid-run: a model cannot always continue another's turn
        print(f"{model} unavailable ({getattr(error, 'code', error)}); running again with {FALLBACK_MODEL}")
        return FALLBACK_MODEL, run(client, FALLBACK_MODEL)
