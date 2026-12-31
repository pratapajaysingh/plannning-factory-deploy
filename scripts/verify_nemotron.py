
import os
import json
import time
from pathlib import Path
from dotenv import load_dotenv
from openai import OpenAI

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

API_KEY = os.getenv("NVIDIA_NIM_API_KEY")
BASE_URL = "https://integrate.api.nvidia.com/v1"
MODEL = "nvidia/nemotron-3.5-super-vl-120b-a12b"

if not API_KEY:
    raise SystemExit("ERROR: NVIDIA_NIM_API_KEY not found in .env")

client = OpenAI(
    api_key=API_KEY,
    base_url=BASE_URL,
    timeout=120,
    max_retries=0
)

print("Testing NVIDIA NIM API")
print(f"Model: {MODEL}")
print(f"Endpoint: {BASE_URL}")
print("API key loaded: Yes")

start = time.perf_counter()

try:
    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {
                "role": "system",
                "content": "Return only valid JSON."
            },
            {
                "role": "user",
                "content": (
                    'Return this JSON object: '
                    '{"status": "ok", "message": "Nemotron is responding"}'
                )
            }
        ],
        temperature=0.1,
        max_tokens=2048,
        stream=False
    )

    elapsed = time.perf_counter() - start
    message = response.choices[0].message

    print("\nAPI CONNECTION: PASS")
    print(f"Response time: {elapsed:.2f} seconds")
    print(f"Finish reason: {response.choices[0].finish_reason}")
    print(f"\nResponse:\n{message.content}")

    try:
        parsed = json.loads(message.content or "")
        print("\nJSON PARSING: PASS")
        print(json.dumps(parsed, indent=2))
    except json.JSONDecodeError:
        print("\nJSON PARSING: FAIL")

    if response.usage:
        print("\nToken usage:")
        print(f"Input: {response.usage.prompt_tokens}")
        print(f"Output: {response.usage.completion_tokens}")
        print(f"Total: {response.usage.total_tokens}")

    print("Cost: Unavailable without verified provider pricing")

except Exception as e:
    print("\nAPI CONNECTION: FAIL")
    print(f"Error type: {type(e).__name__}")
    print(f"HTTP status: {getattr(e, 'status_code', None)}")

    status = getattr(e, "status_code", None)

    explanations = {
        400: "Invalid request or unsupported parameters.",
        401: "Invalid API key.",
        403: "Access denied.",
        404: "Model or endpoint not found.",
        429: "Rate limit or quota exceeded.",
        500: "Provider internal error.",
        503: "Model temporarily unavailable."
    }

    print(explanations.get(
        status,
        "Check network connectivity, DNS and timeout."
    ))
    raise SystemExit(1)
