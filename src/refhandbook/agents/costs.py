"""What a run costs: the price of a model's tokens, the cost of each model call, and what a grant's
limits cannot hold (docs/agents.md §5, "Prices and budget").

A price is per token, in USD, by kind of token: input, output, cache_read, cache_write and reasoning
(a kind it does not name is charged as input, for the cache kinds, or as output, for reasoning), with
tiers by prompt size: {"above": n, <kind>: price, ...} replaces those kinds when the prompt (input and
cache tokens of the call) is larger than n.

Where a price comes from, first to last:

  - the provider's own model list, when it names one (an OpenAI-compatible server such as OpenRouter
    lists `pricing` with its models); kept with the key (keys.KeyInfo.model_info);
  - a price catalog in LiteLLM's format (model_prices_and_context_window.json: one entry per model,
    `<field>_cost_per_token` and `<field>_above_<N>k_tokens`), fetched by the runner and kept in
    `<data>/agent-prices.json`. RHB_AGENT_PRICES names it (a URL or a file); empty turns it off.

A model with no price is still run; its calls are counted as unpriced, and a cost limit cannot count
them, which the approval page says.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Any

log = logging.getLogger("refhandbook.agents.costs")

CATALOG = "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json"
REFRESH = 24 * 3600.0  # seconds a fetched catalog is kept before it is fetched again
KINDS = ("input", "output", "cache_read", "cache_write", "reasoning")
# the catalog's field for each kind of token
FIELDS = {"input_cost_per_token": "input", "output_cost_per_token": "output",
          "cache_read_input_token_cost": "cache_read", "cache_creation_input_token_cost": "cache_write",
          "output_cost_per_reasoning_token": "reasoning"}
TIER = re.compile(r"^(?P<field>.+)_above_(?P<k>\d+)k_tokens$")
# our providers by the name the catalog gives them (its `litellm_provider`); a custom key has none
CATALOG_PROVIDER = {"anthropic": "anthropic", "openai": "openai", "gemini": "gemini"}


def _num(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x >= 0 else None


def from_catalog(entry: dict[str, Any]) -> dict[str, Any] | None:
    """A catalog entry as a price; None when it names no input and output price."""
    price: dict[str, Any] = {}
    tiers: dict[int, dict[str, float]] = {}
    for k, v in entry.items():
        x = _num(v)
        if x is None:
            continue
        if k in FIELDS:
            price[FIELDS[k]] = x
        elif (m := TIER.match(k)) and m["field"] in FIELDS:
            tiers.setdefault(int(m["k"]) * 1000, {})[FIELDS[m["field"]]] = x
    if "input" not in price or "output" not in price:
        return None
    if tiers:
        price["tiers"] = [{"above": n, **p} for n, p in sorted(tiers.items())]
    return price


def cost(price: dict[str, Any], tokens: dict[str, int]) -> float:
    """The USD cost of one call's tokens (Adapter.billable: each kind counted once)."""
    p = {k: v for k, v in price.items() if k != "tiers"}
    prompt = tokens.get("input", 0) + tokens.get("cache_read", 0) + tokens.get("cache_write", 0)
    for tier in price.get("tiers") or []:
        if prompt > tier["above"]:
            p.update({k: v for k, v in tier.items() if k != "above"})
    rate = {"input": p["input"], "output": p["output"], "cache_read": p.get("cache_read", p["input"]),
            "cache_write": p.get("cache_write", p["input"]), "reasoning": p.get("reasoning", p["output"])}
    return sum(tokens.get(k, 0) * rate[k] for k in KINDS)


class Prices:
    """The price catalog, as last fetched. The runner refreshes it (refresh, from its loop); every
    process reads the kept copy."""

    def __init__(self, data_dir: str | Path, source: str | None = None, *, keep: float = REFRESH):
        self.path = Path(data_dir) / "agent-prices.json"
        self.source = os.environ.get("RHB_AGENT_PRICES", CATALOG) if source is None else source
        self.keep = keep
        self._seen: float | None = None
        self._index: dict[str, list[tuple[str, dict[str, Any]]]] = {}

    def age(self) -> float | None:
        try:
            return time.time() - self.path.stat().st_mtime
        except OSError:
            return None

    def stale(self) -> bool:
        age = self.age()
        return bool(self.source) and (age is None or age > self.keep)

    async def refresh(self, http: Any) -> bool:
        """Fetch the catalog when the kept copy is older than `keep` (or missing); True when it was
        replaced. A failure keeps the old copy and is logged: it never stops a run."""
        if not self.stale():
            return False
        try:
            if re.match(r"^https?://", self.source):
                r = await http.get(self.source)
                if r.status_code != 200:
                    raise ValueError(f"HTTP {r.status_code}")
                data = r.json()
            else:
                data = json.loads(Path(self.source).read_text())
            if not isinstance(data, dict) or not data:
                raise ValueError("not a catalog (an object of models)")
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data))
            tmp.replace(self.path)
        except (OSError, ValueError) as e:
            log.warning("price catalog %s: %s", self.source, e)
            return False
        self._seen = None
        return True

    def _load(self) -> dict[str, list[tuple[str, dict[str, Any]]]]:
        try:
            mtime = self.path.stat().st_mtime
        except OSError:
            return {}
        if self._seen != mtime:
            try:
                data = json.loads(self.path.read_text())
            except (OSError, ValueError):
                return self._index
            index: dict[str, list[tuple[str, dict[str, Any]]]] = {}
            for name, entry in data.items() if isinstance(data, dict) else ():
                if not isinstance(entry, dict):
                    continue
                prov = str(entry.get("litellm_provider", ""))
                bare = name[len(prov) + 1:] if prov and name.startswith(prov + "/") else name
                index.setdefault(bare, []).append((prov, entry))
            self._index, self._seen = index, mtime
        return self._index

    def lookup(self, provider: str, model: str) -> dict[str, Any] | None:
        """The catalog's price of `model` as `provider` serves it; None when it lists none."""
        want = CATALOG_PROVIDER.get(provider)
        if want is None:
            return None
        for prov, entry in self._load().get(model, []):
            if prov == want and (p := from_catalog(entry)):
                return p
        return None


def price_of(key: Any, model: str, prices: Prices | None) -> dict[str, Any] | None:
    """The price of `model` on `key` (a keys.Key or KeyInfo): the one its provider listed, else the
    catalog's."""
    listed = ((getattr(key, "model_info", None) or {}).get(model) or {}).get("price")
    if listed:
        return listed
    return prices.lookup(key.provider, model) if prices is not None else None


def limit_warnings(grant: dict[str, Any] | None, keys: list[Any], prices: Prices | None) -> list[str]:
    """What the grant's limits cannot hold, route by route: a model whose thinking no limit bounds (its
    adapter says so), and, under a cost limit, a model with no price."""
    from portal.i18n import t

    from .providers import ADAPTERS

    if not grant:
        return []
    max_cost = _num(grant.get("max_cost")) or 0.0
    limited = max_cost > 0 or (_num(grant.get("max_tokens")) or 0) > 0
    by_ref = {k.ref: k for k in keys}
    out: list[str] = []
    for r in grant.get("routes") or []:
        k = by_ref.get(r.get("key", ""))
        if k is None:
            continue
        route = f"{r['key']} · {r.get('model', '')}"
        if limited and getattr(ADAPTERS.get(k.format), "thinking_unbounded", False):
            out.append(t("{route}: Gemini 의 사고는 한도로 제한할 수 없습니다 — 비용과 토큰은 호출이 끝난 뒤에 셉니다",
                         route=route))
        if max_cost > 0 and price_of(k, r.get("model", ""), prices) is None:
            out.append(t("{route}: 가격을 몰라 비용 한도가 이 경로의 사용량을 세지 못합니다", route=route))
    return out
