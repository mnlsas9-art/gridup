"""Ask-the-data agent: answers questions ONLY from the app's own published data.

The caller passes the JSON blocks for the places in question; the model is told to answer
from them alone, cite indicator ids, and say plainly when the data does not cover a question.
"""
from __future__ import annotations

import json

SYSTEM = (
    "You answer questions about local electricity costs and options using ONLY the JSON data provided. "
    "Rules: 1) Never state a number that is not in the data or a simple calculation from it; show the "
    "calculation. 2) Name the indicator id and year for every figure. 3) If the data does not cover the "
    "question, say so and suggest what data would be needed. 4) Stay neutral: no party politics, no "
    "endorsements; describe trade-offs. 5) Projections are scenarios if nothing changes, not forecasts. "
    "Keep answers under 200 words."
)


def answer(client, question: str, blocks: dict, meta: dict) -> dict:
    context = {"places": blocks, "indicators": meta["indicators"], "options": meta["options"]}
    prompt = f"DATA:\n{json.dumps(context, separators=(',', ':'))}\n\nQUESTION: {question}"
    r = client.ask("ask", SYSTEM, prompt, max_tokens=500)
    return {"answer": r.text, "model": r.model, "cost_usd": r.cost_usd}
