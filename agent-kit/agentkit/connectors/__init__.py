"""Public-data connectors. Each returns agentkit.schema.Value rows (and Places where relevant).

Connector name in the indicator registry -> function:
    eia.retail_sales   EIA API v2 electricity/retail-sales (state, annual)
    census.acs5        Census ACS 5-year (state + county)
    bls.cpi            BLS CPI-U national annual average
"""
from . import bls, census, eia  # noqa: F401
