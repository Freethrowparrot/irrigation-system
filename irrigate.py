#!/usr/bin/env python3
"""
AI-powered irrigation controller.
Claude decides when and how long to water based on your instructions and weather data.

Usage:
  python irrigate.py "water the front garden for 10 minutes"
  python irrigate.py "check if it rained today and water if needed"
  python irrigate.py  # interactive mode
"""

import os
import sys
import json
import requests
from datetime import date, timedelta
from dotenv import load_dotenv
import tinytuya
import anthropic

load_dotenv()

TUYA_ACCESS_ID = os.getenv("TUYA_ACCESS_ID")
TUYA_ACCESS_SECRET = os.getenv("TUYA_ACCESS_SECRET")
TUYA_DEVICE_ID = os.getenv("TUYA_DEVICE_ID")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")

# Amsterdam, Netherlands
LATITUDE = 52.3676
LONGITUDE = 4.9041


def _tuya_cloud():
    return tinytuya.Cloud(
        apiRegion="eu",
        apiKey=TUYA_ACCESS_ID,
        apiSecret=TUYA_ACCESS_SECRET,
    )


def turn_on_sprinkler(duration_minutes: int) -> dict:
    """Turn on the sprinkler for the given number of minutes."""
    if not TUYA_DEVICE_ID:
        return {"error": "TUYA_DEVICE_ID not set in .env — run discover.py first"}
    try:
        cloud = _tuya_cloud()
        countdown_seconds = int(duration_minutes) * 60
        result = cloud.sendcommand(
            TUYA_DEVICE_ID,
            [
                {"code": "switch_1", "value": True},
                {"code": "countdown_1", "value": countdown_seconds},
            ],
        )
        return {"status": "on", "duration_minutes": duration_minutes, "result": result}
    except Exception as e:
        return {"error": str(e)}


def turn_off_sprinkler() -> dict:
    """Turn off the sprinkler immediately."""
    if not TUYA_DEVICE_ID:
        return {"error": "TUYA_DEVICE_ID not set in .env — run discover.py first"}
    try:
        cloud = _tuya_cloud()
        result = cloud.sendcommand(
            TUYA_DEVICE_ID,
            [{"code": "switch_1", "value": False}],
        )
        return {"status": "off", "result": result}
    except Exception as e:
        return {"error": str(e)}


def get_sprinkler_status() -> dict:
    """Get the current status of the sprinkler."""
    if not TUYA_DEVICE_ID:
        return {"error": "TUYA_DEVICE_ID not set in .env — run discover.py first"}
    try:
        cloud = _tuya_cloud()
        status = cloud.getstatus(TUYA_DEVICE_ID)
        if status and "result" in status:
            dps = {dp["code"]: dp["value"] for dp in status["result"]}
            return {
                "on": dps.get("switch_1", False),
                "countdown_seconds": dps.get("countdown_1", 0),
                "raw": dps,
            }
        return {"error": "No status returned", "raw": status}
    except Exception as e:
        return {"error": str(e)}


def get_weather(days: int = 3) -> dict:
    """Get precipitation data for the past N days (default 3) from Open-Meteo."""
    days = max(1, min(int(days), 7))
    end = date.today()
    start = end - timedelta(days=days - 1)
    url = (
        "https://api.open-meteo.com/v1/forecast"
        f"?latitude={LATITUDE}&longitude={LONGITUDE}"
        f"&daily=precipitation_sum"
        f"&start_date={start}&end_date={end}"
        "&timezone=Europe%2FAmsterdam"
    )
    try:
        resp = requests.get(url, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        daily = data.get("daily", {})
        days_data = [
            {"date": d, "precipitation_mm": p}
            for d, p in zip(daily.get("time", []), daily.get("precipitation_sum", []))
        ]
        return {"location": "Amsterdam, Netherlands", "days": days_data}
    except Exception as e:
        return {"error": str(e)}


TOOLS = [
    {
        "name": "turn_on_sprinkler",
        "description": (
            "Turn on the front garden sprinkler (Sprinkler voortuin) for a given duration. "
            "Use this when the user wants to water or when weather data shows the garden is dry."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "duration_minutes": {
                    "type": "integer",
                    "description": "How many minutes to run the sprinkler (1–120).",
                    "minimum": 1,
                    "maximum": 120,
                }
            },
            "required": ["duration_minutes"],
        },
    },
    {
        "name": "turn_off_sprinkler",
        "description": "Turn off the front garden sprinkler immediately.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_sprinkler_status",
        "description": "Check whether the sprinkler is currently on or off and how much time remains.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_weather",
        "description": (
            "Get recent rainfall data for the garden location (Amsterdam, Netherlands). "
            "Use this to decide whether watering is needed."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "days": {
                    "type": "integer",
                    "description": "Number of past days to retrieve (1–7, default 3).",
                    "minimum": 1,
                    "maximum": 7,
                }
            },
        },
    },
]

TOOL_FUNCTIONS = {
    "turn_on_sprinkler": lambda args: turn_on_sprinkler(**args),
    "turn_off_sprinkler": lambda args: turn_off_sprinkler(),
    "get_sprinkler_status": lambda args: get_sprinkler_status(),
    "get_weather": lambda args: get_weather(**args),
}

SYSTEM_PROMPT = """You are an intelligent garden irrigation assistant for a home in the Netherlands.
You control a Tuya smart sprinkler called "Sprinkler voortuin" (front garden sprinkler).

Guidelines:
- Always check weather before watering unless the user explicitly asks to water regardless.
- If it rained more than 5 mm in the past 2 days, suggest skipping watering.
- Default watering duration is 15 minutes unless the user specifies otherwise.
- Be concise and practical in your responses.
- After taking an action, confirm what you did in plain language."""


def run_agent(user_message: str):
    if not ANTHROPIC_API_KEY:
        raise SystemExit("ANTHROPIC_API_KEY not set in .env")

    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    messages = [{"role": "user", "content": user_message}]

    print(f"\nYou: {user_message}\n")

    while True:
        with client.messages.stream(
            model="claude-opus-4-8",
            max_tokens=1024,
            thinking={"type": "adaptive"},
            system=SYSTEM_PROMPT,
            tools=TOOLS,
            messages=messages,
        ) as stream:
            response = stream.get_final_message()

        tool_uses = [b for b in response.content if b.type == "tool_use"]

        if not tool_uses:
            text_blocks = [b for b in response.content if b.type == "text"]
            print("Claude:", text_blocks[0].text if text_blocks else "(no response)")
            break

        tool_results = []
        for tool_use in tool_uses:
            fn = TOOL_FUNCTIONS.get(tool_use.name)
            if fn:
                print(f"  [tool] {tool_use.name}({tool_use.input})")
                result = fn(tool_use.input)
                print(f"  [result] {json.dumps(result, default=str)}")
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": tool_use.id,
                    "content": json.dumps(result, default=str),
                })
            else:
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": tool_use.id,
                    "content": json.dumps({"error": f"Unknown tool: {tool_use.name}"}),
                })

        messages.append({"role": "assistant", "content": response.content})
        messages.append({"role": "user", "content": tool_results})


def main():
    if len(sys.argv) > 1:
        user_message = " ".join(sys.argv[1:])
        run_agent(user_message)
    else:
        print("Irrigation AI — type your command or 'quit' to exit.\n")
        while True:
            try:
                user_input = input("You: ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nGoodbye!")
                break
            if not user_input:
                continue
            if user_input.lower() in ("quit", "exit", "q"):
                print("Goodbye!")
                break
            run_agent(user_input)
            print()


if __name__ == "__main__":
    main()
