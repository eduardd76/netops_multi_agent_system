"""
Event-Driven Architecture for Network Agents
Enables reactive workflows triggered by network events
"""
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Callable, Optional, Any
import asyncio
import json
import logging
from collections import defaultdict
import uuid

logger = logging.getLogger(__name__)


class EventType(Enum):
    # Device Events
    DEVICE_UP = "device.up"
    DEVICE_DOWN = "device.down"
    DEVICE_UNREACHABLE = "device.unreachable"
    DEVICE_CONFIG_CHANGED = "device.config_changed"
    
    # Interface Events
    INTERFACE_UP = "interface.up"
    INTERFACE_DOWN = "interface.down"
    INTERFACE_ERROR = "interface.error"
    INTERFACE_FLAPPING = "interface.flapping"
    
    # Routing Events
    BGP_NEIGHBOR_UP = "bgp.neighbor_up"
    BGP_NEIGHBOR_DOWN = "bgp.neighbor_down"
    OSPF_NEIGHBOR_CHANGE = "ospf.neighbor_change"
    ROUTE_CHANGE = "route.change"
    
    # Security Events
    ACL_VIOLATION = "security.acl_violation"
    AUTH_FAILURE = "security.auth_failure"
    CONFIG_UNAUTHORIZED = "security.config_unauthorized"
    
    # Performance Events
    HIGH_CPU = "performance.high_cpu"
    HIGH_MEMORY = "performance.high_memory"
    HIGH_BANDWIDTH = "performance.high_bandwidth"
    PACKET_LOSS = "performance.packet_loss"
    
    # Compliance Events
    COMPLIANCE_VIOLATION = "compliance.violation"
    COMPLIANCE_REMEDIATED = "compliance.remediated"
    
    # System Events
    SYSLOG_CRITICAL = "syslog.critical"
    SNMP_TRAP = "snmp.trap"
    
    # Agent Events
    AGENT_TASK_STARTED = "agent.task_started"
    AGENT_TASK_COMPLETED = "agent.task_completed"
    AGENT_TASK_FAILED = "agent.task_failed"
    CHANGE_REQUESTED = "change.requested"
    CHANGE_APPROVED = "change.approved"
    CHANGE_EXECUTED = "change.executed"
    CHANGE_ROLLED_BACK = "change.rolled_back"


class EventPriority(Enum):
    CRITICAL = 1
    HIGH = 2
    MEDIUM = 3
    LOW = 4
    INFO = 5


@dataclass
class NetworkEvent:
    """Represents a network event"""
    id: str
    type: EventType
    source: str  # Device or system generating the event
    timestamp: datetime
    priority: EventPriority
    data: dict = field(default_factory=dict)
    correlation_id: Optional[str] = None  # For related events
    acknowledged: bool = False
    
    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "type": self.type.value,
            "source": self.source,
            "timestamp": self.timestamp.isoformat(),
            "priority": self.priority.value,
            "data": self.data,
            "correlation_id": self.correlation_id,
            "acknowledged": self.acknowledged
        }
    
    @classmethod
    def from_dict(cls, data: dict) -> 'NetworkEvent':
        return cls(
            id=data["id"],
            type=EventType(data["type"]),
            source=data["source"],
            timestamp=datetime.fromisoformat(data["timestamp"]),
            priority=EventPriority(data["priority"]),
            data=data.get("data", {}),
            correlation_id=data.get("correlation_id"),
            acknowledged=data.get("acknowledged", False)
        )


@dataclass
class EventRule:
    """Rule for event-driven automation"""
    id: str
    name: str
    description: str
    event_types: list[EventType]  # Events that trigger this rule
    conditions: list[dict]  # Additional conditions to check
    actions: list[dict]  # Actions to take when triggered
    enabled: bool = True
    cooldown_seconds: int = 60  # Prevent repeated triggering
    last_triggered: Optional[datetime] = None


EventHandler = Callable[[NetworkEvent], Any]


class EventBus:
    """
    Central event bus for the multi-agent system.
    Handles event routing, filtering, and handler management.
    """
    
    def __init__(self):
        self.handlers: dict[EventType, list[EventHandler]] = defaultdict(list)
        self.global_handlers: list[EventHandler] = []
        self.event_queue: asyncio.Queue = asyncio.Queue()
        self.event_history: list[NetworkEvent] = []
        self.max_history = 10000
        self.rules: dict[str, EventRule] = {}
        self._running = False
    
    def subscribe(self, event_type: EventType, handler: EventHandler):
        """Subscribe to a specific event type"""
        self.handlers[event_type].append(handler)
        logger.debug(f"Handler subscribed to {event_type.value}")
    
    def subscribe_all(self, handler: EventHandler):
        """Subscribe to all events"""
        self.global_handlers.append(handler)
        logger.debug("Global handler subscribed")
    
    def unsubscribe(self, event_type: EventType, handler: EventHandler):
        """Unsubscribe from an event type"""
        if handler in self.handlers[event_type]:
            self.handlers[event_type].remove(handler)
    
    async def publish(self, event: NetworkEvent):
        """Publish an event to the bus"""
        await self.event_queue.put(event)
        
        # Add to history
        self.event_history.append(event)
        if len(self.event_history) > self.max_history:
            self.event_history = self.event_history[-self.max_history:]
    
    def publish_sync(self, event: NetworkEvent):
        """Synchronously publish an event"""
        asyncio.create_task(self.publish(event))
    
    async def _process_event(self, event: NetworkEvent):
        """Process a single event"""
        logger.info(f"Processing event: {event.type.value} from {event.source}")
        
        # Run specific handlers
        for handler in self.handlers[event.type]:
            try:
                result = handler(event)
                if asyncio.iscoroutine(result):
                    await result
            except Exception as e:
                logger.error(f"Handler error for {event.type.value}: {e}")
        
        # Run global handlers
        for handler in self.global_handlers:
            try:
                result = handler(event)
                if asyncio.iscoroutine(result):
                    await result
            except Exception as e:
                logger.error(f"Global handler error: {e}")
        
        # Check automation rules
        await self._check_rules(event)
    
    async def _check_rules(self, event: NetworkEvent):
        """Check if any automation rules should be triggered"""
        for rule in self.rules.values():
            if not rule.enabled:
                continue
            
            if event.type not in rule.event_types:
                continue
            
            # Check cooldown
            if rule.last_triggered:
                elapsed = (datetime.now() - rule.last_triggered).total_seconds()
                if elapsed < rule.cooldown_seconds:
                    continue
            
            # Check conditions
            if not self._evaluate_conditions(event, rule.conditions):
                continue
            
            # Execute actions
            logger.info(f"Rule '{rule.name}' triggered by {event.type.value}")
            rule.last_triggered = datetime.now()
            
            for action in rule.actions:
                await self._execute_action(action, event)
    
    def _evaluate_conditions(self, event: NetworkEvent, conditions: list[dict]) -> bool:
        """Evaluate rule conditions against event"""
        for condition in conditions:
            field = condition.get("field")
            operator = condition.get("operator")
            value = condition.get("value")
            
            # Get field value from event
            if field.startswith("data."):
                actual = event.data.get(field[5:])
            elif hasattr(event, field):
                actual = getattr(event, field)
            else:
                return False
            
            # Evaluate condition
            if operator == "eq" and actual != value:
                return False
            elif operator == "ne" and actual == value:
                return False
            elif operator == "gt" and not (actual > value):
                return False
            elif operator == "lt" and not (actual < value):
                return False
            elif operator == "contains" and value not in str(actual):
                return False
            elif operator == "regex":
                import re
                if not re.match(value, str(actual)):
                    return False
        
        return True
    
    async def _execute_action(self, action: dict, event: NetworkEvent):
        """Execute a rule action"""
        action_type = action.get("type")
        
        if action_type == "notify":
            logger.info(f"NOTIFICATION: {action.get('message')} - Event: {event.id}")
        
        elif action_type == "log":
            level = action.get("level", "info")
            message = action.get("message", str(event.to_dict()))
            getattr(logger, level)(f"Rule action: {message}")
        
        elif action_type == "agent_task":
            # Trigger agent task
            agent_name = action.get("agent")
            task_type = action.get("task")
            params = action.get("params", {})
            
            # Inject event data into params
            params["_event"] = event.to_dict()
            
            logger.info(f"Triggering {agent_name} task: {task_type}")
            # In production: Call orchestrator to execute agent task
        
        elif action_type == "webhook":
            url = action.get("url")
            # In production: POST event to webhook URL
            logger.info(f"Webhook: {url}")
        
        elif action_type == "remediate":
            # Auto-remediation action
            remediation_type = action.get("remediation_type")
            logger.warning(f"Auto-remediation triggered: {remediation_type}")
    
    async def start(self):
        """Start the event processing loop"""
        self._running = True
        logger.info("Event bus started")
        
        while self._running:
            try:
                event = await asyncio.wait_for(self.event_queue.get(), timeout=1.0)
                await self._process_event(event)
            except asyncio.TimeoutError:
                continue
            except Exception as e:
                logger.error(f"Event processing error: {e}")
    
    def stop(self):
        """Stop the event processing loop"""
        self._running = False
        logger.info("Event bus stopped")
    
    def add_rule(self, rule: EventRule):
        """Add an automation rule"""
        self.rules[rule.id] = rule
        logger.info(f"Rule added: {rule.name}")
    
    def remove_rule(self, rule_id: str):
        """Remove an automation rule"""
        if rule_id in self.rules:
            del self.rules[rule_id]
    
    def get_events(
        self,
        event_type: EventType = None,
        source: str = None,
        priority: EventPriority = None,
        since: datetime = None,
        limit: int = 100
    ) -> list[NetworkEvent]:
        """Query event history"""
        events = self.event_history.copy()
        
        if event_type:
            events = [e for e in events if e.type == event_type]
        
        if source:
            events = [e for e in events if e.source == source]
        
        if priority:
            events = [e for e in events if e.priority.value <= priority.value]
        
        if since:
            events = [e for e in events if e.timestamp >= since]
        
        return events[-limit:]


# Pre-built automation rules
class AutomationRules:
    """Collection of pre-built automation rules"""
    
    @staticmethod
    def interface_flapping_alert() -> EventRule:
        return EventRule(
            id="rule-interface-flapping",
            name="Interface Flapping Alert",
            description="Alert and investigate when interface flapping is detected",
            event_types=[EventType.INTERFACE_FLAPPING],
            conditions=[],
            actions=[
                {"type": "notify", "message": "Interface flapping detected"},
                {"type": "agent_task", "agent": "troubleshoot", "task": "diagnose_interface"}
            ],
            cooldown_seconds=300
        )
    
    @staticmethod
    def high_cpu_alert() -> EventRule:
        return EventRule(
            id="rule-high-cpu",
            name="High CPU Alert",
            description="Alert when device CPU exceeds threshold",
            event_types=[EventType.HIGH_CPU],
            conditions=[
                {"field": "data.cpu_percent", "operator": "gt", "value": 80}
            ],
            actions=[
                {"type": "notify", "message": "High CPU detected"},
                {"type": "agent_task", "agent": "troubleshoot", "task": "analyze_cpu"}
            ],
            cooldown_seconds=600
        )
    
    @staticmethod
    def bgp_neighbor_down_response() -> EventRule:
        return EventRule(
            id="rule-bgp-down",
            name="BGP Neighbor Down Response",
            description="Investigate BGP neighbor down events",
            event_types=[EventType.BGP_NEIGHBOR_DOWN],
            conditions=[],
            actions=[
                {"type": "notify", "message": "BGP neighbor down"},
                {"type": "agent_task", "agent": "troubleshoot", "task": "check_bgp"},
                {"type": "log", "level": "warning", "message": "BGP neighbor state change"}
            ],
            cooldown_seconds=120
        )
    
    @staticmethod
    def compliance_violation_remediate() -> EventRule:
        return EventRule(
            id="rule-compliance-remediate",
            name="Auto-Remediate Compliance Violations",
            description="Automatically remediate certain compliance violations",
            event_types=[EventType.COMPLIANCE_VIOLATION],
            conditions=[
                {"field": "data.severity", "operator": "eq", "value": "low"},
                {"field": "data.auto_remediate", "operator": "eq", "value": True}
            ],
            actions=[
                {"type": "agent_task", "agent": "change", "task": "apply_remediation"},
                {"type": "log", "level": "info", "message": "Auto-remediation initiated"}
            ],
            cooldown_seconds=60
        )
    
    @staticmethod
    def device_unreachable_escalate() -> EventRule:
        return EventRule(
            id="rule-device-unreachable",
            name="Device Unreachable Escalation",
            description="Escalate when device becomes unreachable",
            event_types=[EventType.DEVICE_UNREACHABLE],
            conditions=[],
            actions=[
                {"type": "notify", "message": "CRITICAL: Device unreachable"},
                {"type": "agent_task", "agent": "troubleshoot", "task": "connectivity_check"},
                {"type": "webhook", "url": "https://alerts.example.com/critical"}
            ],
            cooldown_seconds=60
        )


# Event generators for common sources
class SyslogEventParser:
    """Parse syslog messages into NetworkEvents"""
    
    # Common syslog patterns
    PATTERNS = {
        r"LINK-3-UPDOWN.*changed state to down": EventType.INTERFACE_DOWN,
        r"LINK-3-UPDOWN.*changed state to up": EventType.INTERFACE_UP,
        r"BGP-5-ADJCHANGE.*neighbor.*Down": EventType.BGP_NEIGHBOR_DOWN,
        r"BGP-5-ADJCHANGE.*neighbor.*Up": EventType.BGP_NEIGHBOR_UP,
        r"OSPF-5-ADJCHG": EventType.OSPF_NEIGHBOR_CHANGE,
        r"SEC-6-IPACCESSLOG": EventType.ACL_VIOLATION,
        r"SYS-5-CONFIG_I": EventType.DEVICE_CONFIG_CHANGED,
    }
    
    @classmethod
    def parse(cls, syslog_message: str, source: str) -> Optional[NetworkEvent]:
        import re
        
        for pattern, event_type in cls.PATTERNS.items():
            if re.search(pattern, syslog_message):
                return NetworkEvent(
                    id=str(uuid.uuid4())[:8],
                    type=event_type,
                    source=source,
                    timestamp=datetime.now(),
                    priority=EventPriority.MEDIUM,
                    data={"raw_message": syslog_message}
                )
        
        return None


class SNMPTrapHandler:
    """Convert SNMP traps to NetworkEvents"""
    
    # Common SNMP trap OIDs
    TRAP_MAPPINGS = {
        "1.3.6.1.6.3.1.1.5.3": EventType.INTERFACE_DOWN,  # linkDown
        "1.3.6.1.6.3.1.1.5.4": EventType.INTERFACE_UP,    # linkUp
        "1.3.6.1.4.1.9.9.13.1.1.1.4": EventType.HIGH_CPU, # Cisco CPU trap
    }
    
    @classmethod
    def handle_trap(cls, trap_oid: str, trap_data: dict, source: str) -> Optional[NetworkEvent]:
        event_type = cls.TRAP_MAPPINGS.get(trap_oid)
        
        if event_type:
            return NetworkEvent(
                id=str(uuid.uuid4())[:8],
                type=event_type,
                source=source,
                timestamp=datetime.now(),
                priority=EventPriority.MEDIUM,
                data=trap_data
            )
        
        return None


# Helper function to create events
def create_event(
    event_type: EventType,
    source: str,
    priority: EventPriority = EventPriority.MEDIUM,
    data: dict = None,
    correlation_id: str = None
) -> NetworkEvent:
    """Factory function to create events"""
    return NetworkEvent(
        id=str(uuid.uuid4())[:8],
        type=event_type,
        source=source,
        timestamp=datetime.now(),
        priority=priority,
        data=data or {},
        correlation_id=correlation_id
    )
