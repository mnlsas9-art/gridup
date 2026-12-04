"""Refresh GridUp data from public sources and rebuild the site's data files.

    python refresh.py            # fetch from EIA, Census, BLS (needs API keys in the environment)
    python refresh.py --offline  # rebuild from data/values_source.csv without fetching
"""
import json
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "agent-kit"))

from agentkit.agents import data_agent  # noqa: E402
from agentkit.llm import Client  # noqa: E402


def main() -> None:
    config = yaml.safe_load((HERE / "config.yaml").read_text())
    client = Client(config["ai"], HERE / "data" / "ai_ledger.json")
    report = data_agent.run(HERE, config, fetch="--offline" not in sys.argv, llm_client=client)
    print(json.dumps({k: (v if k != "anomalies" else v[:20]) for k, v in report.items()}, indent=2))


if __name__ == "__main__":
    main()
