"""Haystack-Agent: übersetzt natürliche Sprache in Cube-Queries und führt sie über Cube aus.

Der Agent greift ausschließlich über die Cube REST API auf Daten zu (nie direkt auf S3/DuckDB).
"""

import json
from functools import lru_cache
from typing import Annotated, Any, Literal

from haystack.components.agents import Agent
from haystack.components.generators.chat import OpenAIChatGenerator
from haystack.tools import tool
from haystack.utils import Secret
from pydantic import BaseModel, Field

from .catalog import get_catalog, member_index
from .config import settings
from .cube_client import CubeError, cube

FilterOperator = Literal[
    "equals", "notEquals", "contains", "notContains", "startsWith", "endsWith",
    "gt", "gte", "lt", "lte", "set", "notSet",
    "inDateRange", "notInDateRange", "beforeDate", "afterDate",
]
Granularity = Literal["day", "week", "month", "quarter", "year"]


class Filter(BaseModel):
    member: str = Field(description="Dimension or measure name, e.g. 'Orders.status'")
    operator: FilterOperator
    values: list[str] = Field(default_factory=list, description="Values as strings; empty for set/notSet")


class TimeDimension(BaseModel):
    dimension: str = Field(description="A dimension of type time, e.g. 'Orders.order_timestamp'")
    granularity: Granularity | None = Field(default=None, description="Group by this time bucket")
    dateRange: str | list[str] | None = Field(
        default=None,
        description="Relative range like 'last year', 'this month', 'last 30 days' "
        "or absolute ['2025-01-01', '2025-12-31']",
    )


class OrderBy(BaseModel):
    member: str
    direction: Literal["asc", "desc"] = "desc"


# --------------------------------------------------------------------------- tools


def _validate(query: dict[str, Any]) -> list[str]:
    idx = member_index(get_catalog())
    errors = []

    def check(name: str, kind: str | None = None, typ: str | None = None) -> None:
        m = idx.get(name)
        if m is None:
            errors.append(f"Unknown member '{name}'.")
        elif kind and m["kind"] != kind:
            errors.append(f"'{name}' is a {m['kind']}, not a {kind}.")
        elif typ and m["type"] != typ:
            errors.append(f"'{name}' has type {m['type']}, expected {typ}.")

    for n in query.get("measures", []):
        check(n, "measure")
    for n in query.get("dimensions", []):
        check(n, "dimension")
        if idx.get(n, {}).get("type") == "time":
            errors.append(
                f"'{n}' is a time dimension: put it into time_dimensions with a granularity "
                "(day/week/month/quarter/year) instead of dimensions."
            )
    for f in query.get("filters", []):
        check(f["member"])
    for td in query.get("timeDimensions", []):
        check(td["dimension"], "dimension", "time")
    for n in query.get("order", {}):
        check(n)
    if not query.get("measures") and not query.get("dimensions") and not query.get("timeDimensions"):
        errors.append("Query needs at least one measure or dimension.")
    return errors


@tool(
    outputs_to_state={
        "cube_attempts": {"source": "attempts"},
        "cube_results": {"source": "results"},
    },
    outputs_to_string={"source": "llm"},
)
def run_cube_query(
    measures: Annotated[list[str], "Measures to aggregate, e.g. ['Orders.total_revenue']"] = [],  # noqa: B006
    dimensions: Annotated[list[str], "Dimensions to group by, e.g. ['Products.category']"] = [],  # noqa: B006
    filters: Annotated[list[Filter], "Filters on dimensions or measures"] = [],  # noqa: B006
    time_dimensions: Annotated[list[TimeDimension], "Time grouping and/or date range filters"] = [],  # noqa: B006
    order: Annotated[list[OrderBy], "Sort order"] = [],  # noqa: B006
    limit: Annotated[int, "Maximum number of rows"] = 100,
) -> dict[str, Any]:
    """Execute a query against the Cube semantic layer and return the result rows.

    Use only member names from the catalog (format 'Cube.member'). Cubes are joined automatically.
    """
    query: dict[str, Any] = {"measures": measures, "dimensions": dimensions, "limit": limit}
    if filters:
        query["filters"] = [_as_dict(f) for f in filters]
    if time_dimensions:
        query["timeDimensions"] = [
            {k: v for k, v in _as_dict(td).items() if v is not None} for td in time_dimensions
        ]
    if order:
        query["order"] = {o["member"]: o["direction"] for o in map(_as_dict, order)}

    errors = _validate(query)
    if errors:
        msg = "Invalid query: " + " ".join(errors) + " Use only member names from the catalog."
        return {"llm": msg, "attempts": [{"query": query, "ok": False, "error": msg}], "results": []}

    try:
        resp = cube.load(query)
    except CubeError as e:
        msg = f"Cube error: {e}"
        return {"llm": msg, "attempts": [{"query": query, "ok": False, "error": msg}], "results": []}

    rows = resp.get("data", [])
    shown = rows[: settings.llm_result_rows]
    llm_text = json.dumps({"row_count": len(rows), "rows": shown}, default=str, ensure_ascii=False)
    if len(rows) > len(shown):
        llm_text += f"\n(only the first {len(shown)} of {len(rows)} rows are shown)"
    result = {"query": query, "data": rows, "sql": cube.sql(query)}
    return {"llm": llm_text, "attempts": [{"query": query, "ok": True, "row_count": len(rows)}], "results": [result]}


@tool
def get_dimension_values(
    dimension: Annotated[str, "A string dimension, e.g. 'Orders.status'"],
    limit: Annotated[int, "Maximum number of distinct values"] = 50,
) -> str:
    """List the distinct values of a dimension. Use it before filtering on a categorical value
    whose exact spelling you don't know."""
    errors = _validate({"dimensions": [dimension]})
    if errors:
        return "Invalid dimension: " + " ".join(errors)
    try:
        rows = cube.load({"dimensions": [dimension], "limit": limit}).get("data", [])
    except CubeError as e:
        return f"Cube error: {e}"
    return json.dumps([r.get(dimension) for r in rows], ensure_ascii=False, default=str)


def _as_dict(obj: Any) -> dict[str, Any]:
    return obj.model_dump() if isinstance(obj, BaseModel) else dict(obj)


# --------------------------------------------------------------------------- agent

SYSTEM_PROMPT = """You are a data analyst assistant. You answer questions about business data by querying
the Cube semantic layer with the `run_cube_query` tool. Never invent numbers: every figure in your
answer must come from a tool result.

Semantic layer catalog (cubes, measures, dimensions, joins):
{{ catalog }}

Rules:
- Translate the question into a Cube query: measures = what to aggregate, dimensions = how to group,
  filters = restrictions, time_dimensions = time grouping or date ranges, order + limit for rankings.
- Use member names exactly as listed in the catalog. Cubes are joined automatically along the joins.
- If you need to filter on a categorical value and don't know its exact spelling, call
  `get_dimension_values` first.
- If a tool returns an error, fix the query and try again.
- If the question cannot be answered with the catalog, say so instead of guessing.
- Finally answer briefly in the language of the user's question and mention which measures and
  dimensions you used.
"""


@lru_cache(maxsize=8)
def get_agent(model: str) -> Agent:
    generator = OpenAIChatGenerator(
        api_key=Secret.from_token(settings.llm_api_key),
        model=model,
        api_base_url=settings.llm_base_url,
        timeout=settings.llm_timeout,
        generation_kwargs={"temperature": 0.1},
    )
    return Agent(
        chat_generator=generator,
        tools=[run_cube_query, get_dimension_values],
        system_prompt=SYSTEM_PROMPT,
        exit_conditions=["text"],
        max_agent_steps=settings.max_agent_steps,
        state_schema={
            "cube_attempts": {"type": list[dict]},
            "cube_results": {"type": list[dict]},
        },
    )
