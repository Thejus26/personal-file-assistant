# LLM Provider Decision: Groq (`openai/gpt-oss-*`)

Recorded for spec `context/specs/13-llm-client.md` (Milestone M1, subtask 4.1.1).

## Chosen provider and models

- **Provider:** Groq (OpenAI-compatible Chat Completions API via direct `httpx`, no provider SDK)
- **Model family:** OpenAI GPT-OSS open-weight models hosted on Groq:
  - `openai/gpt-oss-120b` (117B total / 5.1B active MoE, 131,072 context, stronger reasoning and tool use)
  - `openai/gpt-oss-20b` (21B total / 3.6B active MoE, 131,072 context, lower latency)
- **Model configuration:** supplied via `MODEL_NAME` in `.env` (no hardcoded model name in `llm.py`).
- **Endpoint constant:** `https://api.groq.com/openai/v1/chat/completions` (kept as a constant in `src/assistant/llm.py`; no `LLM_BASE_URL` added to `Settings`).

## Authentication

- Header: `Authorization: Bearer <LLM_API_KEY>`
- Content type: `Content-Type: application/json`
- API key is read only from `Settings.llm_api_key` (`repr=False`) and never logged or included in error messages.

## Request format

`POST https://api.groq.com/openai/v1/chat/completions`

- `model`: `settings.model_name`
- `messages`:
  - System prompt (when non-empty): `{"role": "system", "content": "<system>"}`
  - User message: `{"role": "user", "content": "<text>"}`
  - Assistant message without tool requests: `{"role": "assistant", "content": "<text>"}`
  - Assistant message with tool requests:
    ```json
    {
      "role": "assistant",
      "content": "<text or null when empty>",
      "tool_calls": [
        {
          "id": "<req.id>",
          "type": "function",
          "function": {
            "name": "<req.name>",
            "arguments": "<JSON string>"
          }
        }
      ]
    }
    ```
    When `req.arguments` is a `dict`, it is serialized with `json.dumps`. When it is already a `str` (e.g., invalid JSON from a prior reply), it is passed through verbatim.
  - Tool result message:
    ```json
    {
      "role": "tool",
      "tool_call_id": "<msg.tool_call_id>",
      "content": "<msg.content>"
    }
    ```
- `tools` (included when `tools` is non-empty, along with `"tool_choice": "auto"`):
  ```json
  [
    {
      "type": "function",
      "function": {
        "name": "<schema.name>",
        "description": "<schema.description>",
        "parameters": "<schema.parameters>"
      }
    }
  ]
  ```

## Reply format

Standard OpenAI Chat Completions JSON object:

```json
{
  "choices": [
    {
      "message": {
        "role": "assistant",
        "content": "optional text or null",
        "tool_calls": [
          {
            "id": "call_123",
            "type": "function",
            "function": {
              "name": "read_file",
              "arguments": "{\"path\": \"notes.txt\"}"
            }
          }
        ]
      }
    }
  ]
}
```

Parsing rules in `src/assistant/llm.py`:

- Response size is checked against the 5 MB limit (`5 * 1024 * 1024` bytes) before JSON parsing.
- Extra fields (such as `reasoning` emitted by `gpt-oss` models, `usage`, or `finish_reason`) are ignored.
- `choices` must be a non-empty list; `choices[0]["message"]` must be an object.
- `message.content` may be a `str`, `None`, or omitted (`""`). Any other type raises `APIError("malformed reply from the model API")`.
- `message.tool_calls` may be omitted, `None`, or a list of objects each containing a non-empty string `id`, a `function` object with a non-empty string `name`, and string `arguments`.
- `function.arguments` is parsed with `json.loads`; if it is not valid JSON or parses to something other than a JSON object (`dict`), the raw string is preserved in `ToolRequest.arguments`.
- Duplicate `id` values in one reply raise `APIError("duplicate tool call ids")`.
- If both `text` and `tool_requests` are empty, raises `APIError("the model returned an empty reply")`.
- When both `text` and `tool_requests` are present, both are preserved in `LLMResponse`.

## Error and rate-limit behavior

- Groq returns JSON errors in `{"error": {"message": ..., "type": ..., "code": ...}}` format; error bodies are never echoed in exceptions or logs.
- HTTP `429` and `5xx` replies may include a `Retry-After` header (seconds); both are honored, integer/float seconds values up to 10 s, HTTP dates are ignored and fall back to exponential backoff `min(2 ** (n - 1), 10)`.
- Only `httpx.TimeoutException`, HTTP `429`, and HTTP `5xx` are retried, up to `settings.llm_max_retries` extra attempts.
- HTTP `401` and `403` raise `APIError("authentication failed")` without retrying.
- Other non-2xx statuses raise `APIError(f"the model API returned HTTP {status}")` without retrying.
- Transport errors (DNS, TLS, connect) raise `APIError("could not reach the model API")` without retrying.
