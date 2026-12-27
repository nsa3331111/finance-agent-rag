"""Request tracing: one trace per question, with a span for each step (guard, tool calls, model, verifier).

Built in and dependency-free: spans are kept in memory (the last TRACE_BUFFER traces, default 200),
returned by GET /api/traces/{trace_id}, and written as one JSON log line per request. If the
OpenTelemetry SDK is installed (backend/requirements-otel.txt) and OTEL_EXPORTER_OTLP_ENDPOINT is set,
the same spans are also exported over OTLP to Jaeger, Grafana Tempo, Honeycomb, Azure Monitor or
AWS X-Ray's collector.

Nothing personal goes into a span: the guard has already replaced PII in the question, and spans carry
tool names, counts, sizes and durations, not answer text.
"""

from __future__ import annotations

import contextvars
import json
import logging
import os
import time
import uuid
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass, field
from threading import Lock

log = logging.getLogger("finance_agent_rag")

_current: contextvars.ContextVar["Trace | None"] = contextvars.ContextVar("trace", default=None)
_parent: contextvars.ContextVar[int | None] = contextvars.ContextVar("parent_span", default=None)


@dataclass
class Span:
    name: str
    start_ms: float
    duration_ms: float = 0.0
    attributes: dict = field(default_factory=dict)
    status: str = "ok"
    index: int = 0
    parent: int | None = None  # index of the enclosing span, or None for a top-level step

    def to_dict(self) -> dict:
        return {"index": self.index, "parent": self.parent, "name": self.name, "start_ms": round(self.start_ms, 2), "duration_ms": round(self.duration_ms, 2),
                "status": self.status, "attributes": self.attributes}


@dataclass
class Trace:
    trace_id: str
    name: str
    started: float = field(default_factory=time.perf_counter)
    spans: list[Span] = field(default_factory=list)
    attributes: dict = field(default_factory=dict)
    duration_ms: float = 0.0

    def to_dict(self) -> dict:
        return {"trace_id": self.trace_id, "name": self.name, "duration_ms": round(self.duration_ms, 2),
                "attributes": self.attributes, "spans": [s.to_dict() for s in self.spans]}


class _Store:
    def __init__(self) -> None:
        self._items: "OrderedDict[str, dict]" = OrderedDict()
        self._lock = Lock()

    def put(self, trace: dict) -> None:
        limit = int(os.getenv("TRACE_BUFFER", "200"))
        with self._lock:
            self._items[trace["trace_id"]] = trace
            while len(self._items) > max(limit, 0):
                self._items.popitem(last=False)

    def get(self, trace_id: str) -> dict | None:
        with self._lock:
            return self._items.get(trace_id)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()


STORE = _Store()


# ---------------------------------------------------------------- OpenTelemetry (optional)

_otel_tracer = None


def _otel():
    """The OTel tracer if the SDK is installed and an OTLP endpoint is configured; otherwise None."""
    global _otel_tracer
    if _otel_tracer is not None:
        return _otel_tracer or None
    _otel_tracer = False
    if not os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"):
        return None
    try:
        from opentelemetry import trace as ot
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
    except ImportError:
        log.warning("OTEL_EXPORTER_OTLP_ENDPOINT is set but the OpenTelemetry SDK is not installed; "
                    "pip install -r backend/requirements-otel.txt")
        return None
    provider = TracerProvider(resource=Resource.create({"service.name": os.getenv("OTEL_SERVICE_NAME", "finance-agent-rag")}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    ot.set_tracer_provider(provider)
    _otel_tracer = ot.get_tracer("finance-agent-rag")
    return _otel_tracer


def set_otel_tracer(tracer) -> None:
    """For tests: export spans to the given OpenTelemetry tracer (e.g. one with an in-memory exporter)."""
    global _otel_tracer
    _otel_tracer = tracer if tracer is not None else False


def _export_otel(trace: Trace) -> None:
    tracer = _otel()
    if tracer is None:
        return
    base_ns = time.time_ns() - int(trace.duration_ms * 1e6)
    root = tracer.start_span(trace.name, start_time=base_ns, attributes={"app.trace_id": trace.trace_id, **_flat(trace.attributes)})
    from opentelemetry import trace as ot

    made: dict[int, object] = {}
    for s in trace.spans:
        start = base_ns + int(s.start_ms * 1e6)
        ctx = ot.set_span_in_context(made.get(s.parent, root) if s.parent is not None else root)
        child = tracer.start_span(s.name, context=ctx, start_time=start, attributes=_flat(s.attributes))
        made[s.index] = child
        if s.status != "ok":
            child.set_status(ot.Status(ot.StatusCode.ERROR))
        child.end(end_time=start + int(s.duration_ms * 1e6))
    root.end(end_time=base_ns + int(trace.duration_ms * 1e6))


def _flat(attrs: dict) -> dict:
    return {k: (v if isinstance(v, (str, int, float, bool)) else json.dumps(v)) for k, v in attrs.items()}


# ---------------------------------------------------------------- API


@contextmanager
def start_trace(name: str, trace_id: str | None = None, **attributes):
    trace = Trace(trace_id or uuid.uuid4().hex, name, attributes=dict(attributes))
    token = _current.set(trace)
    ptoken = _parent.set(None)
    try:
        yield trace
    finally:
        trace.duration_ms = (time.perf_counter() - trace.started) * 1000
        _current.reset(token)
        _parent.reset(ptoken)
        data = trace.to_dict()
        STORE.put(data)
        log.info(json.dumps({"event": "trace", "trace_id": trace.trace_id, "name": name, "duration_ms": data["duration_ms"],
                             "spans": len(trace.spans), **_flat(trace.attributes)}))
        try:
            _export_otel(trace)
        except Exception as exc:  # tracing must never break an answer
            log.warning("OpenTelemetry export failed: %s", exc)


@contextmanager
def span(name: str, **attributes):
    trace = _current.get()
    if trace is None:
        yield None
        return
    s = Span(name, (time.perf_counter() - trace.started) * 1000, attributes=dict(attributes),
             index=len(trace.spans), parent=_parent.get())
    trace.spans.append(s)
    token = _parent.set(s.index)
    t0 = time.perf_counter()
    try:
        yield s
    except Exception as exc:
        s.status = "error"
        s.attributes["error"] = type(exc).__name__
        raise
    finally:
        s.duration_ms = (time.perf_counter() - t0) * 1000
        _parent.reset(token)


def annotate(**attributes) -> None:
    trace = _current.get()
    if trace is not None:
        trace.attributes.update(attributes)


def current_trace_id() -> str | None:
    trace = _current.get()
    return trace.trace_id if trace else None
