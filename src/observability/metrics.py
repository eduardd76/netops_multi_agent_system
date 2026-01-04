"""
Metrics and Observability for Network Agents
Provides Prometheus metrics, distributed tracing, and health checks
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional, Callable
from enum import Enum
import time
import asyncio
import logging
from collections import defaultdict
from functools import wraps

logger = logging.getLogger(__name__)


class MetricType(Enum):
    COUNTER = "counter"
    GAUGE = "gauge"
    HISTOGRAM = "histogram"
    SUMMARY = "summary"


@dataclass
class MetricValue:
    value: float
    timestamp: datetime
    labels: dict = field(default_factory=dict)


class Counter:
    """Monotonically increasing counter"""
    
    def __init__(self, name: str, description: str, labels: list[str] = None):
        self.name = name
        self.description = description
        self.label_names = labels or []
        self._values: dict[tuple, float] = defaultdict(float)
    
    def inc(self, amount: float = 1, **labels):
        """Increment the counter"""
        label_key = self._make_label_key(labels)
        self._values[label_key] += amount
    
    def get(self, **labels) -> float:
        """Get current value"""
        label_key = self._make_label_key(labels)
        return self._values[label_key]
    
    def _make_label_key(self, labels: dict) -> tuple:
        return tuple(labels.get(k, "") for k in self.label_names)
    
    def collect(self) -> list[MetricValue]:
        """Collect all metric values"""
        results = []
        for label_key, value in self._values.items():
            labels = dict(zip(self.label_names, label_key))
            results.append(MetricValue(value=value, timestamp=datetime.now(), labels=labels))
        return results


class Gauge:
    """Value that can go up and down"""
    
    def __init__(self, name: str, description: str, labels: list[str] = None):
        self.name = name
        self.description = description
        self.label_names = labels or []
        self._values: dict[tuple, float] = defaultdict(float)
    
    def set(self, value: float, **labels):
        """Set the gauge value"""
        label_key = self._make_label_key(labels)
        self._values[label_key] = value
    
    def inc(self, amount: float = 1, **labels):
        """Increment the gauge"""
        label_key = self._make_label_key(labels)
        self._values[label_key] += amount
    
    def dec(self, amount: float = 1, **labels):
        """Decrement the gauge"""
        label_key = self._make_label_key(labels)
        self._values[label_key] -= amount
    
    def get(self, **labels) -> float:
        """Get current value"""
        label_key = self._make_label_key(labels)
        return self._values[label_key]
    
    def _make_label_key(self, labels: dict) -> tuple:
        return tuple(labels.get(k, "") for k in self.label_names)
    
    def collect(self) -> list[MetricValue]:
        results = []
        for label_key, value in self._values.items():
            labels = dict(zip(self.label_names, label_key))
            results.append(MetricValue(value=value, timestamp=datetime.now(), labels=labels))
        return results


class Histogram:
    """Distribution of values in configurable buckets"""
    
    DEFAULT_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, float("inf"))
    
    def __init__(self, name: str, description: str, labels: list[str] = None, buckets: tuple = None):
        self.name = name
        self.description = description
        self.label_names = labels or []
        self.buckets = buckets or self.DEFAULT_BUCKETS
        self._counts: dict[tuple, dict[float, int]] = defaultdict(lambda: defaultdict(int))
        self._sums: dict[tuple, float] = defaultdict(float)
        self._totals: dict[tuple, int] = defaultdict(int)
    
    def observe(self, value: float, **labels):
        """Record a value"""
        label_key = self._make_label_key(labels)
        
        for bucket in self.buckets:
            if value <= bucket:
                self._counts[label_key][bucket] += 1
        
        self._sums[label_key] += value
        self._totals[label_key] += 1
    
    def time(self, **labels):
        """Context manager for timing operations"""
        return _HistogramTimer(self, labels)
    
    def _make_label_key(self, labels: dict) -> tuple:
        return tuple(labels.get(k, "") for k in self.label_names)
    
    def collect(self) -> list[MetricValue]:
        results = []
        for label_key in self._counts:
            labels = dict(zip(self.label_names, label_key))
            
            # Bucket values
            for bucket, count in self._counts[label_key].items():
                bucket_labels = {**labels, "le": str(bucket)}
                results.append(MetricValue(
                    value=count,
                    timestamp=datetime.now(),
                    labels=bucket_labels
                ))
            
            # Sum and count
            results.append(MetricValue(
                value=self._sums[label_key],
                timestamp=datetime.now(),
                labels={**labels, "_type": "sum"}
            ))
            results.append(MetricValue(
                value=self._totals[label_key],
                timestamp=datetime.now(),
                labels={**labels, "_type": "count"}
            ))
        
        return results


class _HistogramTimer:
    """Context manager for timing with histogram"""
    
    def __init__(self, histogram: Histogram, labels: dict):
        self.histogram = histogram
        self.labels = labels
        self.start_time = None
    
    def __enter__(self):
        self.start_time = time.perf_counter()
        return self
    
    def __exit__(self, *args):
        duration = time.perf_counter() - self.start_time
        self.histogram.observe(duration, **self.labels)


class MetricsRegistry:
    """Central registry for all metrics"""
    
    def __init__(self):
        self.metrics: dict[str, Counter | Gauge | Histogram] = {}
    
    def counter(self, name: str, description: str, labels: list[str] = None) -> Counter:
        """Create or get a counter"""
        if name not in self.metrics:
            self.metrics[name] = Counter(name, description, labels)
        return self.metrics[name]
    
    def gauge(self, name: str, description: str, labels: list[str] = None) -> Gauge:
        """Create or get a gauge"""
        if name not in self.metrics:
            self.metrics[name] = Gauge(name, description, labels)
        return self.metrics[name]
    
    def histogram(self, name: str, description: str, labels: list[str] = None, buckets: tuple = None) -> Histogram:
        """Create or get a histogram"""
        if name not in self.metrics:
            self.metrics[name] = Histogram(name, description, labels, buckets)
        return self.metrics[name]
    
    def collect_all(self) -> dict[str, list[MetricValue]]:
        """Collect all metrics"""
        return {name: metric.collect() for name, metric in self.metrics.items()}
    
    def to_prometheus(self) -> str:
        """Export metrics in Prometheus text format"""
        lines = []
        
        for name, metric in self.metrics.items():
            lines.append(f"# HELP {name} {metric.description}")
            
            if isinstance(metric, Counter):
                lines.append(f"# TYPE {name} counter")
            elif isinstance(metric, Gauge):
                lines.append(f"# TYPE {name} gauge")
            elif isinstance(metric, Histogram):
                lines.append(f"# TYPE {name} histogram")
            
            for value in metric.collect():
                label_str = ",".join(f'{k}="{v}"' for k, v in value.labels.items())
                if label_str:
                    lines.append(f"{name}{{{label_str}}} {value.value}")
                else:
                    lines.append(f"{name} {value.value}")
        
        return "\n".join(lines)


# Global registry
REGISTRY = MetricsRegistry()


# Pre-defined agent metrics
class AgentMetrics:
    """Pre-defined metrics for agent monitoring"""
    
    def __init__(self, registry: MetricsRegistry = None):
        self.registry = registry or REGISTRY
        
        # Request metrics
        self.requests_total = self.registry.counter(
            "agent_requests_total",
            "Total number of agent requests",
            ["agent", "action", "status"]
        )
        
        self.request_duration = self.registry.histogram(
            "agent_request_duration_seconds",
            "Request duration in seconds",
            ["agent", "action"],
            buckets=(0.1, 0.5, 1, 2, 5, 10, 30, 60, 120)
        )
        
        # Active requests
        self.active_requests = self.registry.gauge(
            "agent_active_requests",
            "Number of currently active requests",
            ["agent"]
        )
        
        # Tool execution
        self.tool_calls_total = self.registry.counter(
            "agent_tool_calls_total",
            "Total number of tool calls",
            ["agent", "tool", "status"]
        )
        
        self.tool_duration = self.registry.histogram(
            "agent_tool_duration_seconds",
            "Tool execution duration",
            ["agent", "tool"]
        )
        
        # Device operations
        self.device_operations = self.registry.counter(
            "device_operations_total",
            "Total device operations",
            ["device", "operation", "status"]
        )
        
        self.device_response_time = self.registry.histogram(
            "device_response_time_seconds",
            "Device response time",
            ["device", "operation"]
        )
        
        # Compliance
        self.compliance_checks = self.registry.counter(
            "compliance_checks_total",
            "Total compliance checks",
            ["framework", "status"]
        )
        
        self.compliance_score = self.registry.gauge(
            "compliance_score_percent",
            "Current compliance score",
            ["device", "framework"]
        )
        
        # Changes
        self.changes_total = self.registry.counter(
            "changes_total",
            "Total configuration changes",
            ["device", "status"]
        )
        
        # Errors
        self.errors_total = self.registry.counter(
            "agent_errors_total",
            "Total errors",
            ["agent", "error_type"]
        )
    
    def record_request(self, agent: str, action: str, status: str, duration: float):
        """Record a completed request"""
        self.requests_total.inc(agent=agent, action=action, status=status)
        self.request_duration.observe(duration, agent=agent, action=action)
    
    def record_tool_call(self, agent: str, tool: str, status: str, duration: float):
        """Record a tool call"""
        self.tool_calls_total.inc(agent=agent, tool=tool, status=status)
        self.tool_duration.observe(duration, agent=agent, tool=tool)
    
    def record_device_operation(self, device: str, operation: str, status: str, duration: float):
        """Record a device operation"""
        self.device_operations.inc(device=device, operation=operation, status=status)
        self.device_response_time.observe(duration, device=device, operation=operation)


# Decorators for automatic metrics collection
def track_request(agent: str, action: str):
    """Decorator to track request metrics"""
    def decorator(func):
        @wraps(func)
        async def async_wrapper(*args, **kwargs):
            metrics = AgentMetrics()
            metrics.active_requests.inc(agent=agent)
            start_time = time.perf_counter()
            
            try:
                result = await func(*args, **kwargs)
                status = "success"
                return result
            except Exception as e:
                status = "error"
                metrics.errors_total.inc(agent=agent, error_type=type(e).__name__)
                raise
            finally:
                duration = time.perf_counter() - start_time
                metrics.active_requests.dec(agent=agent)
                metrics.record_request(agent, action, status, duration)
        
        @wraps(func)
        def sync_wrapper(*args, **kwargs):
            metrics = AgentMetrics()
            metrics.active_requests.inc(agent=agent)
            start_time = time.perf_counter()
            
            try:
                result = func(*args, **kwargs)
                status = "success"
                return result
            except Exception as e:
                status = "error"
                metrics.errors_total.inc(agent=agent, error_type=type(e).__name__)
                raise
            finally:
                duration = time.perf_counter() - start_time
                metrics.active_requests.dec(agent=agent)
                metrics.record_request(agent, action, status, duration)
        
        if asyncio.iscoroutinefunction(func):
            return async_wrapper
        return sync_wrapper
    
    return decorator


def track_tool(agent: str, tool: str):
    """Decorator to track tool execution metrics"""
    def decorator(func):
        @wraps(func)
        async def async_wrapper(*args, **kwargs):
            metrics = AgentMetrics()
            start_time = time.perf_counter()
            
            try:
                result = await func(*args, **kwargs)
                status = "success"
                return result
            except Exception:
                status = "error"
                raise
            finally:
                duration = time.perf_counter() - start_time
                metrics.record_tool_call(agent, tool, status, duration)
        
        @wraps(func)
        def sync_wrapper(*args, **kwargs):
            metrics = AgentMetrics()
            start_time = time.perf_counter()
            
            try:
                result = func(*args, **kwargs)
                status = "success"
                return result
            except Exception:
                status = "error"
                raise
            finally:
                duration = time.perf_counter() - start_time
                metrics.record_tool_call(agent, tool, status, duration)
        
        if asyncio.iscoroutinefunction(func):
            return async_wrapper
        return sync_wrapper
    
    return decorator


# Health checks
@dataclass
class HealthCheck:
    name: str
    check_func: Callable
    timeout: float = 5.0
    critical: bool = True


@dataclass
class HealthStatus:
    name: str
    healthy: bool
    message: str
    latency_ms: float
    timestamp: datetime


class HealthChecker:
    """Health check manager"""
    
    def __init__(self):
        self.checks: list[HealthCheck] = []
    
    def add_check(self, check: HealthCheck):
        """Add a health check"""
        self.checks.append(check)
    
    def add(self, name: str, check_func: Callable, timeout: float = 5.0, critical: bool = True):
        """Add a health check (convenience method)"""
        self.checks.append(HealthCheck(name, check_func, timeout, critical))
    
    async def run_checks(self) -> list[HealthStatus]:
        """Run all health checks"""
        results = []
        
        for check in self.checks:
            start_time = time.perf_counter()
            
            try:
                if asyncio.iscoroutinefunction(check.check_func):
                    result = await asyncio.wait_for(
                        check.check_func(),
                        timeout=check.timeout
                    )
                else:
                    result = await asyncio.wait_for(
                        asyncio.to_thread(check.check_func),
                        timeout=check.timeout
                    )
                
                healthy = bool(result)
                message = "OK" if healthy else str(result)
                
            except asyncio.TimeoutError:
                healthy = False
                message = f"Timeout after {check.timeout}s"
            except Exception as e:
                healthy = False
                message = str(e)
            
            latency = (time.perf_counter() - start_time) * 1000
            
            results.append(HealthStatus(
                name=check.name,
                healthy=healthy,
                message=message,
                latency_ms=latency,
                timestamp=datetime.now()
            ))
        
        return results
    
    async def is_healthy(self) -> bool:
        """Check if all critical checks pass"""
        results = await self.run_checks()
        
        for result in results:
            check = next((c for c in self.checks if c.name == result.name), None)
            if check and check.critical and not result.healthy:
                return False
        
        return True
    
    def to_dict(self, results: list[HealthStatus]) -> dict:
        """Convert health results to dictionary"""
        overall_healthy = all(r.healthy for r in results)
        
        return {
            "status": "healthy" if overall_healthy else "unhealthy",
            "timestamp": datetime.now().isoformat(),
            "checks": [
                {
                    "name": r.name,
                    "healthy": r.healthy,
                    "message": r.message,
                    "latency_ms": round(r.latency_ms, 2)
                }
                for r in results
            ]
        }


# Pre-built health checks
def check_redis(redis_url: str = "redis://localhost:6379"):
    """Check Redis connectivity"""
    async def _check():
        try:
            import aioredis
            redis = await aioredis.from_url(redis_url)
            await redis.ping()
            await redis.close()
            return True
        except Exception as e:
            return str(e)
    return _check


def check_device_connectivity(host: str, port: int = 22):
    """Check device SSH connectivity"""
    import socket
    
    def _check():
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(5)
            result = sock.connect_ex((host, port))
            sock.close()
            return result == 0
        except Exception as e:
            return str(e)
    
    return _check


def check_api_endpoint(url: str):
    """Check API endpoint health"""
    async def _check():
        try:
            import aiohttp
            async with aiohttp.ClientSession() as session:
                async with session.get(url, timeout=5) as response:
                    return response.status == 200
        except Exception as e:
            return str(e)
    return _check
