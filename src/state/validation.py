"""
Network State Validation and Diff Engine
Captures, compares, and validates network state before/after changes
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, Any
from enum import Enum
import json
import hashlib
import difflib
import re
import logging

logger = logging.getLogger(__name__)


class StateType(Enum):
    INTERFACES = "interfaces"
    ROUTING_TABLE = "routing_table"
    BGP_NEIGHBORS = "bgp_neighbors"
    OSPF_NEIGHBORS = "ospf_neighbors"
    ARP_TABLE = "arp_table"
    MAC_TABLE = "mac_table"
    VLANS = "vlans"
    SPANNING_TREE = "spanning_tree"
    ACL = "acl"
    CONFIG = "config"
    HARDWARE = "hardware"
    CUSTOM = "custom"


class DiffType(Enum):
    ADDED = "added"
    REMOVED = "removed"
    MODIFIED = "modified"
    UNCHANGED = "unchanged"


@dataclass
class StateItem:
    """Single item in network state"""
    key: str  # Unique identifier (e.g., interface name, route prefix)
    value: dict  # State data
    state_type: StateType
    timestamp: datetime = field(default_factory=datetime.now)
    
    def hash(self) -> str:
        """Generate hash of state value for comparison"""
        return hashlib.md5(json.dumps(self.value, sort_keys=True).encode()).hexdigest()


@dataclass
class StateDiff:
    """Difference between two state items"""
    key: str
    diff_type: DiffType
    state_type: StateType
    before: Optional[dict] = None
    after: Optional[dict] = None
    changes: list[str] = field(default_factory=list)  # Human-readable changes
    
    def is_significant(self) -> bool:
        """Check if this diff represents a significant change"""
        return self.diff_type != DiffType.UNCHANGED


@dataclass
class NetworkState:
    """Complete network state snapshot"""
    device: str
    timestamp: datetime
    states: dict[StateType, list[StateItem]] = field(default_factory=dict)
    metadata: dict = field(default_factory=dict)
    
    def add_state(self, item: StateItem):
        """Add a state item"""
        if item.state_type not in self.states:
            self.states[item.state_type] = []
        self.states[item.state_type].append(item)
    
    def get_state(self, state_type: StateType) -> list[StateItem]:
        """Get all items of a state type"""
        return self.states.get(state_type, [])
    
    def hash(self) -> str:
        """Generate hash of entire state"""
        all_hashes = []
        for state_type in sorted(self.states.keys(), key=lambda x: x.value):
            for item in sorted(self.states[state_type], key=lambda x: x.key):
                all_hashes.append(item.hash())
        return hashlib.md5("".join(all_hashes).encode()).hexdigest()
    
    def to_dict(self) -> dict:
        return {
            "device": self.device,
            "timestamp": self.timestamp.isoformat(),
            "hash": self.hash(),
            "states": {
                st.value: [{"key": i.key, "value": i.value} for i in items]
                for st, items in self.states.items()
            },
            "metadata": self.metadata
        }


class StateCollector:
    """
    Collects network state from devices.
    Uses show commands to gather current state.
    """
    
    # Commands to collect state by type
    STATE_COMMANDS = {
        StateType.INTERFACES: {
            "cisco_ios": "show interfaces",
            "cisco_nxos": "show interface",
            "arista_eos": "show interfaces",
            "juniper_junos": "show interfaces terse",
        },
        StateType.ROUTING_TABLE: {
            "cisco_ios": "show ip route",
            "cisco_nxos": "show ip route",
            "arista_eos": "show ip route",
            "juniper_junos": "show route",
        },
        StateType.BGP_NEIGHBORS: {
            "cisco_ios": "show bgp summary",
            "cisco_nxos": "show bgp sessions",
            "arista_eos": "show bgp summary",
            "juniper_junos": "show bgp summary",
        },
        StateType.OSPF_NEIGHBORS: {
            "cisco_ios": "show ip ospf neighbor",
            "cisco_nxos": "show ip ospf neighbors",
            "arista_eos": "show ip ospf neighbor",
            "juniper_junos": "show ospf neighbor",
        },
        StateType.ARP_TABLE: {
            "cisco_ios": "show arp",
            "cisco_nxos": "show ip arp",
            "arista_eos": "show arp",
            "juniper_junos": "show arp",
        },
        StateType.MAC_TABLE: {
            "cisco_ios": "show mac address-table",
            "cisco_nxos": "show mac address-table",
            "arista_eos": "show mac address-table",
            "juniper_junos": "show ethernet-switching table",
        },
        StateType.VLANS: {
            "cisco_ios": "show vlan brief",
            "cisco_nxos": "show vlan",
            "arista_eos": "show vlan",
            "juniper_junos": "show vlans",
        },
        StateType.CONFIG: {
            "cisco_ios": "show running-config",
            "cisco_nxos": "show running-config",
            "arista_eos": "show running-config",
            "juniper_junos": "show configuration",
        },
    }
    
    def __init__(self, device_connector=None):
        self.connector = device_connector
        self.parsers = StateParser()
    
    async def collect_state(
        self,
        device: str,
        device_type: str,
        state_types: list[StateType] = None,
        connection_params: dict = None
    ) -> NetworkState:
        """Collect network state from a device"""
        
        state = NetworkState(device=device, timestamp=datetime.now())
        
        # Default to all state types if not specified
        if state_types is None:
            state_types = list(StateType)
        
        for state_type in state_types:
            if state_type == StateType.CUSTOM:
                continue
                
            command = self.STATE_COMMANDS.get(state_type, {}).get(device_type)
            if not command:
                continue
            
            try:
                # Execute command (mock for now)
                output = await self._execute_command(device, command, connection_params)
                
                # Parse output into state items
                items = self.parsers.parse(state_type, device_type, output)
                
                for item in items:
                    state.add_state(item)
                    
            except Exception as e:
                logger.error(f"Failed to collect {state_type.value} from {device}: {e}")
                state.metadata[f"error_{state_type.value}"] = str(e)
        
        return state
    
    async def _execute_command(self, device: str, command: str, params: dict = None) -> str:
        """Execute command on device"""
        # In production: Use Netmiko/NAPALM
        # For now, return mock data
        return f"Mock output for: {command}"
    
    async def collect_specific(
        self,
        device: str,
        device_type: str,
        command: str,
        parser_func=None
    ) -> list[StateItem]:
        """Collect custom state with specific command"""
        output = await self._execute_command(device, command)
        
        if parser_func:
            return parser_func(output)
        
        # Return raw output as single state item
        return [StateItem(
            key="custom",
            value={"raw_output": output},
            state_type=StateType.CUSTOM
        )]


class StateParser:
    """Parses command output into structured state items"""
    
    def parse(self, state_type: StateType, device_type: str, output: str) -> list[StateItem]:
        """Parse output based on state type and device type"""
        parser_method = getattr(self, f"_parse_{state_type.value}", None)
        
        if parser_method:
            return parser_method(device_type, output)
        
        return []
    
    def _parse_interfaces(self, device_type: str, output: str) -> list[StateItem]:
        """Parse interface state"""
        # Simplified parser - in production use TextFSM
        items = []
        
        # Mock parsed data
        interfaces = [
            {"name": "GigabitEthernet1/0/1", "status": "up", "protocol": "up", "speed": "1000"},
            {"name": "GigabitEthernet1/0/2", "status": "up", "protocol": "up", "speed": "1000"},
        ]
        
        for intf in interfaces:
            items.append(StateItem(
                key=intf["name"],
                value=intf,
                state_type=StateType.INTERFACES
            ))
        
        return items
    
    def _parse_routing_table(self, device_type: str, output: str) -> list[StateItem]:
        """Parse routing table"""
        items = []
        
        # Mock parsed data
        routes = [
            {"prefix": "10.0.0.0/8", "next_hop": "192.168.1.1", "protocol": "ospf", "metric": 110},
            {"prefix": "0.0.0.0/0", "next_hop": "192.168.1.1", "protocol": "static", "metric": 1},
        ]
        
        for route in routes:
            items.append(StateItem(
                key=route["prefix"],
                value=route,
                state_type=StateType.ROUTING_TABLE
            ))
        
        return items
    
    def _parse_bgp_neighbors(self, device_type: str, output: str) -> list[StateItem]:
        """Parse BGP neighbor state"""
        items = []
        
        neighbors = [
            {"neighbor": "10.0.0.1", "asn": 65001, "state": "Established", "prefixes": 100},
        ]
        
        for neighbor in neighbors:
            items.append(StateItem(
                key=neighbor["neighbor"],
                value=neighbor,
                state_type=StateType.BGP_NEIGHBORS
            ))
        
        return items
    
    def _parse_vlans(self, device_type: str, output: str) -> list[StateItem]:
        """Parse VLAN state"""
        items = []
        
        vlans = [
            {"id": 1, "name": "default", "status": "active"},
            {"id": 100, "name": "Users", "status": "active"},
        ]
        
        for vlan in vlans:
            items.append(StateItem(
                key=str(vlan["id"]),
                value=vlan,
                state_type=StateType.VLANS
            ))
        
        return items


class StateDiffer:
    """Compares network states and generates diffs"""
    
    def compare(self, before: NetworkState, after: NetworkState) -> list[StateDiff]:
        """Compare two network states"""
        diffs = []
        
        # Get all state types from both snapshots
        all_types = set(before.states.keys()) | set(after.states.keys())
        
        for state_type in all_types:
            before_items = {i.key: i for i in before.get_state(state_type)}
            after_items = {i.key: i for i in after.get_state(state_type)}
            
            all_keys = set(before_items.keys()) | set(after_items.keys())
            
            for key in all_keys:
                before_item = before_items.get(key)
                after_item = after_items.get(key)
                
                diff = self._compare_items(key, state_type, before_item, after_item)
                if diff:
                    diffs.append(diff)
        
        return diffs
    
    def _compare_items(
        self,
        key: str,
        state_type: StateType,
        before: Optional[StateItem],
        after: Optional[StateItem]
    ) -> Optional[StateDiff]:
        """Compare two state items"""
        
        if before is None and after is not None:
            return StateDiff(
                key=key,
                diff_type=DiffType.ADDED,
                state_type=state_type,
                after=after.value,
                changes=[f"Added: {key}"]
            )
        
        elif before is not None and after is None:
            return StateDiff(
                key=key,
                diff_type=DiffType.REMOVED,
                state_type=state_type,
                before=before.value,
                changes=[f"Removed: {key}"]
            )
        
        elif before.hash() != after.hash():
            changes = self._generate_change_description(before.value, after.value)
            return StateDiff(
                key=key,
                diff_type=DiffType.MODIFIED,
                state_type=state_type,
                before=before.value,
                after=after.value,
                changes=changes
            )
        
        return None  # Unchanged
    
    def _generate_change_description(self, before: dict, after: dict) -> list[str]:
        """Generate human-readable change descriptions"""
        changes = []
        
        all_keys = set(before.keys()) | set(after.keys())
        
        for key in all_keys:
            before_val = before.get(key)
            after_val = after.get(key)
            
            if before_val != after_val:
                if before_val is None:
                    changes.append(f"{key}: added '{after_val}'")
                elif after_val is None:
                    changes.append(f"{key}: removed '{before_val}'")
                else:
                    changes.append(f"{key}: '{before_val}' → '{after_val}'")
        
        return changes
    
    def generate_report(self, diffs: list[StateDiff]) -> dict:
        """Generate a summary report of differences"""
        by_type = {}
        
        for diff in diffs:
            type_name = diff.state_type.value
            if type_name not in by_type:
                by_type[type_name] = {"added": 0, "removed": 0, "modified": 0, "items": []}
            
            by_type[type_name][diff.diff_type.value] += 1
            by_type[type_name]["items"].append({
                "key": diff.key,
                "type": diff.diff_type.value,
                "changes": diff.changes
            })
        
        total_changes = sum(
            d["added"] + d["removed"] + d["modified"]
            for d in by_type.values()
        )
        
        return {
            "total_changes": total_changes,
            "by_type": by_type,
            "has_changes": total_changes > 0
        }


class StateValidator:
    """Validates network state against expected conditions"""
    
    @dataclass
    class ValidationRule:
        name: str
        state_type: StateType
        condition: str  # Python expression
        severity: str = "warning"  # warning, error, critical
        message: str = ""
    
    def __init__(self):
        self.rules: list[StateValidator.ValidationRule] = []
        self._load_default_rules()
    
    def _load_default_rules(self):
        """Load default validation rules"""
        self.rules = [
            self.ValidationRule(
                name="interface_up",
                state_type=StateType.INTERFACES,
                condition="item['status'] == 'up'",
                severity="warning",
                message="Interface {key} is down"
            ),
            self.ValidationRule(
                name="bgp_established",
                state_type=StateType.BGP_NEIGHBORS,
                condition="item['state'] == 'Established'",
                severity="critical",
                message="BGP neighbor {key} is not established"
            ),
            self.ValidationRule(
                name="default_route_exists",
                state_type=StateType.ROUTING_TABLE,
                condition="any(i.key == '0.0.0.0/0' for i in items)",
                severity="critical",
                message="No default route found"
            ),
        ]
    
    def add_rule(self, rule: 'StateValidator.ValidationRule'):
        """Add a validation rule"""
        self.rules.append(rule)
    
    def validate(self, state: NetworkState) -> list[dict]:
        """Validate state against all rules"""
        results = []
        
        for rule in self.rules:
            items = state.get_state(rule.state_type)
            
            if not items:
                continue
            
            try:
                # Rules that check all items
                if "items" in rule.condition:
                    passed = eval(rule.condition, {"items": items})
                    if not passed:
                        results.append({
                            "rule": rule.name,
                            "passed": False,
                            "severity": rule.severity,
                            "message": rule.message
                        })
                else:
                    # Rules that check each item
                    for item in items:
                        passed = eval(rule.condition, {"item": item.value})
                        if not passed:
                            results.append({
                                "rule": rule.name,
                                "key": item.key,
                                "passed": False,
                                "severity": rule.severity,
                                "message": rule.message.format(key=item.key)
                            })
            
            except Exception as e:
                logger.error(f"Validation rule {rule.name} failed: {e}")
        
        return results
    
    def validate_change(
        self,
        before: NetworkState,
        after: NetworkState,
        expected_changes: list[dict] = None
    ) -> dict:
        """Validate that a change produced expected results"""
        differ = StateDiffer()
        diffs = differ.compare(before, after)
        
        # Validate after state
        validation_errors = self.validate(after)
        
        # Check expected changes if provided
        unexpected_changes = []
        missing_changes = []
        
        if expected_changes:
            actual_keys = {(d.state_type.value, d.key) for d in diffs}
            expected_keys = {(e["type"], e["key"]) for e in expected_changes}
            
            unexpected = actual_keys - expected_keys
            missing = expected_keys - actual_keys
            
            unexpected_changes = [
                {"type": t, "key": k} for t, k in unexpected
            ]
            missing_changes = [
                {"type": t, "key": k} for t, k in missing
            ]
        
        return {
            "valid": len(validation_errors) == 0 and len(unexpected_changes) == 0,
            "validation_errors": validation_errors,
            "diff_report": differ.generate_report(diffs),
            "unexpected_changes": unexpected_changes,
            "missing_changes": missing_changes
        }


class StateStore:
    """Persistent storage for network state snapshots"""
    
    def __init__(self, storage_path: str = "./state_snapshots"):
        from pathlib import Path
        self.storage_path = Path(storage_path)
        self.storage_path.mkdir(exist_ok=True)
    
    def save(self, state: NetworkState, label: str = None) -> str:
        """Save state snapshot"""
        timestamp = state.timestamp.strftime("%Y%m%d_%H%M%S")
        label_part = f"_{label}" if label else ""
        filename = f"{state.device}{label_part}_{timestamp}.json"
        
        filepath = self.storage_path / filename
        
        with open(filepath, "w") as f:
            json.dump(state.to_dict(), f, indent=2)
        
        return str(filepath)
    
    def load(self, filepath: str) -> NetworkState:
        """Load state snapshot from file"""
        with open(filepath) as f:
            data = json.load(f)
        
        state = NetworkState(
            device=data["device"],
            timestamp=datetime.fromisoformat(data["timestamp"]),
            metadata=data.get("metadata", {})
        )
        
        for type_name, items in data.get("states", {}).items():
            state_type = StateType(type_name)
            for item_data in items:
                state.add_state(StateItem(
                    key=item_data["key"],
                    value=item_data["value"],
                    state_type=state_type
                ))
        
        return state
    
    def list_snapshots(self, device: str = None) -> list[dict]:
        """List available snapshots"""
        snapshots = []
        
        for filepath in self.storage_path.glob("*.json"):
            if device and not filepath.name.startswith(device):
                continue
            
            try:
                with open(filepath) as f:
                    data = json.load(f)
                
                snapshots.append({
                    "filepath": str(filepath),
                    "device": data["device"],
                    "timestamp": data["timestamp"],
                    "hash": data.get("hash", "")
                })
            except Exception as e:
                logger.warning(f"Failed to read snapshot {filepath}: {e}")
        
        return sorted(snapshots, key=lambda x: x["timestamp"], reverse=True)
    
    def get_latest(self, device: str) -> Optional[NetworkState]:
        """Get most recent snapshot for a device"""
        snapshots = self.list_snapshots(device)
        
        if snapshots:
            return self.load(snapshots[0]["filepath"])
        
        return None
