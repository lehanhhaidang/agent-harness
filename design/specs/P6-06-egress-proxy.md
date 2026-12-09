# P6-06: Egress proxy and network isolation

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Send all outbound HTTP through an egress proxy that denies private ranges, and give application containers no direct route out. ([P6 step 6](../phases/P6.md#6-egress-proxy-and-network-isolation)).

## 2. Behavior (outline)

Sources: the phase plan's decisions and their basis.

- Compose: an internal network for `api`, workers, `postgres`, `redis`; an `egress` container with an outside route; `OUTBOUND_PROXY_URL` points at it.
- Proxy rules deny private, loopback, link-local, and metadata ranges, and allow the operator's allow-list.
- Model providers, MCP servers, external knowledge, tools, tracing, and channel connectors all use the proxy.

## 3. Access and limits

- Operator configuration only.

## 4. Not in this step

- See the phase plan's other steps and "Later".

## 5. Open questions

- Which proxy (proposed: Smokescreen); check its maintenance status and configuration format first.
