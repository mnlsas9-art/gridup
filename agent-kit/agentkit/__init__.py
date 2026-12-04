"""agent-kit: reusable data + AI agents for place-based public-data projects.

Modules
    schema      four-table data model (Places, Indicators, Values, Options) + validator
    rollup      hierarchy roll-up (county -> state -> nation) and inheritance
    economics   option savings / investment / jobs / payback
    llm         model-neutral AI client with routing, fallbacks and a monthly budget cap
    connectors  EIA, Census ACS, BLS
    agents      data_agent (refresh), ask (grounded Q&A)
"""
__version__ = "0.1.0"
