"""
Network State Diff Engine
Compares network configurations and operational state
Generates detailed diffs with semantic awareness
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, Any
from enum import Enum
import difflib
import re
import json
import hashlib
from pathlib import Path


class DiffType(Enum):
    ADDED = "added"
    REMOVED = "removed"
    MODIFIED = "modified"
    UNCHANGED = "unchanged"


class ChangeCategory(Enum):
    INTERFACE = "interface"
    ROUTING = "routing"
    SECURITY = "security"
    VLAN = "vlan"
    ACL = "acl"
    QOS = "qos"
    MANAGEMENT = "management"
    AAA = "aaa"
    LOGGING = "logging"
    NTP = "ntp"
    SNMP = "snmp"
    OTHER = "other"


@dataclass
class ConfigSection:
    """Represents a logical section of configuration"""
    name: str
    category: ChangeCategory
    content: str
    start_line: int
    end_line: int
    
    @property
    def hash(self) -> str:
        return hashlib.md5(self.content.encode()).hexdigest()[:8]


@dataclass
class DiffItem:
    """Single diff item"""
    diff_type: DiffType
    category: ChangeCategory
    section: str
    old_value: Optional[str] = None
    new_value: Optional[str] = None
    line_numbers: tuple = None
    risk_level: str = "low"  # low, medium, high, critical
    description: str = ""


@dataclass
class ConfigDiff:
    """Complete configuration diff result"""
    device: str
    timestamp: datetime
    old_version: str
    new_version: str
    items: list[DiffItem] = field(default_factory=list)
    statistics: dict = field(default_factory=dict)
    
    def to_dict(self) -> dict:
        return {
            "device": self.device,
            "timestamp": self.timestamp.isoformat(),
            "old_version": self.old_version,
            "new_version": self.new_version,
            "items": [
                {
                    "diff_type": item.diff_type.value,
                    "category": item.category.value,
                    "section": item.section,
                    "old_value": item.old_value,
                    "new_value": item.new_value,
                    "risk_level": item.risk_level,
                    "description": item.description
                }
                for item in self.items
            ],
            "statistics": self.statistics
        }


class ConfigParser:
    """
    Parse network configuration into logical sections.
    Supports Cisco IOS, NX-OS, Arista EOS, Juniper.
    """
    
    # Section detection patterns
    SECTION_PATTERNS = {
        "cisco_ios": [
            (r"^interface\s+(\S+)", ChangeCategory.INTERFACE),
            (r"^router\s+(bgp|ospf|eigrp|rip)\s+\S+", ChangeCategory.ROUTING),
            (r"^ip route\s+", ChangeCategory.ROUTING),
            (r"^vlan\s+(\d+)", ChangeCategory.VLAN),
            (r"^ip access-list\s+", ChangeCategory.ACL),
            (r"^access-list\s+", ChangeCategory.ACL),
            (r"^class-map\s+", ChangeCategory.QOS),
            (r"^policy-map\s+", ChangeCategory.QOS),
            (r"^line\s+(con|vty|aux)", ChangeCategory.MANAGEMENT),
            (r"^aaa\s+", ChangeCategory.AAA),
            (r"^logging\s+", ChangeCategory.LOGGING),
            (r"^ntp\s+", ChangeCategory.NTP),
            (r"^snmp-server\s+", ChangeCategory.SNMP),
            (r"^ip ssh\s+", ChangeCategory.SECURITY),
            (r"^crypto\s+", ChangeCategory.SECURITY),
            (r"^enable\s+secret", ChangeCategory.SECURITY),
            (r"^username\s+", ChangeCategory.AAA),
        ],
        "juniper": [
            (r"^\s*interfaces\s*\{", ChangeCategory.INTERFACE),
            (r"^\s*routing-options\s*\{", ChangeCategory.ROUTING),
            (r"^\s*protocols\s*\{", ChangeCategory.ROUTING),
            (r"^\s*vlans\s*\{", ChangeCategory.VLAN),
            (r"^\s*firewall\s*\{", ChangeCategory.ACL),
            (r"^\s*class-of-service\s*\{", ChangeCategory.QOS),
            (r"^\s*system\s*\{", ChangeCategory.MANAGEMENT),
        ]
    }
    
    # Risk assessment patterns
    RISK_PATTERNS = {
        "critical": [
            r"enable\s+secret",
            r"aaa\s+authentication",
            r"crypto\s+key",
            r"no\s+ip\s+routing",
            r"shutdown\s*$",
            r"no\s+router\s+(bgp|ospf)",
        ],
        "high": [
            r"ip\s+route\s+0\.0\.0\.0",
            r"ip\s+access-group",
            r"permit\s+any\s+any",
            r"no\s+ip\s+access-list",
            r"spanning-tree\s+mode",
            r"switchport\s+trunk",
        ],
        "medium": [
            r"interface\s+",
            r"vlan\s+\d+",
            r"ip\s+address",
            r"description\s+",
            r"ntp\s+server",
        ]
    }
    
    def __init__(self, vendor: str = "cisco_ios"):
        self.vendor = vendor
        self.patterns = self.SECTION_PATTERNS.get(vendor, self.SECTION_PATTERNS["cisco_ios"])
    
    def parse(self, config: str) -> list[ConfigSection]:
        """Parse configuration into sections"""
        sections = []
        lines = config.split("\n")
        
        current_section = None
        section_start = 0
        section_lines = []
        
        for i, line in enumerate(lines):
            # Check for new section
            new_section = self._detect_section(line)
            
            if new_section and current_section:
                # Save previous section
                sections.append(ConfigSection(
                    name=current_section[0],
                    category=current_section[1],
                    content="\n".join(section_lines),
                    start_line=section_start,
                    end_line=i - 1
                ))
                section_lines = []
                section_start = i
            
            if new_section:
                current_section = new_section
            
            if current_section:
                section_lines.append(line)
            
            # Detect section end (for indented configs like Junos)
            if current_section and line.strip() == "!" or line.strip() == "}":
                sections.append(ConfigSection(
                    name=current_section[0],
                    category=current_section[1],
                    content="\n".join(section_lines),
                    start_line=section_start,
                    end_line=i
                ))
                current_section = None
                section_lines = []
        
        # Handle last section
        if current_section and section_lines:
            sections.append(ConfigSection(
                name=current_section[0],
                category=current_section[1],
                content="\n".join(section_lines),
                start_line=section_start,
                end_line=len(lines) - 1
            ))
        
        return sections
    
    def _detect_section(self, line: str) -> Optional[tuple[str, ChangeCategory]]:
        """Detect if line starts a new section"""
        for pattern, category in self.patterns:
            match = re.match(pattern, line, re.IGNORECASE)
            if match:
                section_name = match.group(0).strip()
                return (section_name, category)
        return None
    
    def assess_risk(self, change: str) -> str:
        """Assess risk level of a configuration change"""
        for level in ["critical", "high", "medium"]:
            for pattern in self.RISK_PATTERNS.get(level, []):
                if re.search(pattern, change, re.IGNORECASE):
                    return level
        return "low"


class StateDiffEngine:
    """
    Compare network configurations and generate semantic diffs.
    """
    
    def __init__(self, vendor: str = "cisco_ios"):
        self.parser = ConfigParser(vendor)
    
    def diff_configs(
        self,
        device: str,
        old_config: str,
        new_config: str,
        old_version: str = "previous",
        new_version: str = "current"
    ) -> ConfigDiff:
        """Generate semantic diff between two configurations"""
        
        # Parse both configs
        old_sections = {s.name: s for s in self.parser.parse(old_config)}
        new_sections = {s.name: s for s in self.parser.parse(new_config)}
        
        diff_items = []
        
        # Find removed sections
        for name, section in old_sections.items():
            if name not in new_sections:
                diff_items.append(DiffItem(
                    diff_type=DiffType.REMOVED,
                    category=section.category,
                    section=name,
                    old_value=section.content,
                    risk_level=self.parser.assess_risk(section.content),
                    description=f"Section '{name}' was removed"
                ))
        
        # Find added and modified sections
        for name, section in new_sections.items():
            if name not in old_sections:
                diff_items.append(DiffItem(
                    diff_type=DiffType.ADDED,
                    category=section.category,
                    section=name,
                    new_value=section.content,
                    risk_level=self.parser.assess_risk(section.content),
                    description=f"Section '{name}' was added"
                ))
            elif old_sections[name].hash != section.hash:
                # Section was modified
                old_section = old_sections[name]
                diff_items.append(DiffItem(
                    diff_type=DiffType.MODIFIED,
                    category=section.category,
                    section=name,
                    old_value=old_section.content,
                    new_value=section.content,
                    risk_level=max(
                        self.parser.assess_risk(old_section.content),
                        self.parser.assess_risk(section.content),
                        key=lambda x: ["low", "medium", "high", "critical"].index(x)
                    ),
                    description=f"Section '{name}' was modified"
                ))
        
        # Calculate statistics
        stats = {
            "total_changes": len(diff_items),
            "added": len([d for d in diff_items if d.diff_type == DiffType.ADDED]),
            "removed": len([d for d in diff_items if d.diff_type == DiffType.REMOVED]),
            "modified": len([d for d in diff_items if d.diff_type == DiffType.MODIFIED]),
            "by_category": {},
            "by_risk": {"critical": 0, "high": 0, "medium": 0, "low": 0}
        }
        
        for item in diff_items:
            cat = item.category.value
            stats["by_category"][cat] = stats["by_category"].get(cat, 0) + 1
            stats["by_risk"][item.risk_level] += 1
        
        return ConfigDiff(
            device=device,
            timestamp=datetime.now(),
            old_version=old_version,
            new_version=new_version,
            items=diff_items,
            statistics=stats
        )
    
    def diff_text(self, old_config: str, new_config: str) -> str:
        """Generate unified diff output"""
        old_lines = old_config.splitlines(keepends=True)
        new_lines = new_config.splitlines(keepends=True)
        
        diff = difflib.unified_diff(
            old_lines,
            new_lines,
            fromfile="old_config",
            tofile="new_config",
            lineterm=""
        )
        
        return "".join(diff)
    
    def diff_context(self, old_config: str, new_config: str, context_lines: int = 3) -> str:
        """Generate context diff output"""
        old_lines = old_config.splitlines(keepends=True)
        new_lines = new_config.splitlines(keepends=True)
        
        diff = difflib.context_diff(
            old_lines,
            new_lines,
            fromfile="old_config",
            tofile="new_config",
            n=context_lines
        )
        
        return "".join(diff)
    
    def generate_rollback(self, diff: ConfigDiff) -> list[str]:
        """
        Generate rollback commands from a diff.
        Returns commands to revert to the previous state.
        """
        rollback_commands = []
        
        for item in diff.items:
            if item.diff_type == DiffType.ADDED:
                # Remove the added configuration
                rollback_commands.extend(self._negate_config(item.new_value))
            
            elif item.diff_type == DiffType.REMOVED:
                # Re-add the removed configuration
                rollback_commands.extend(item.old_value.split("\n"))
            
            elif item.diff_type == DiffType.MODIFIED:
                # Remove new, add old
                rollback_commands.extend(self._negate_config(item.new_value))
                rollback_commands.extend(item.old_value.split("\n"))
        
        return [cmd for cmd in rollback_commands if cmd.strip()]
    
    def _negate_config(self, config: str) -> list[str]:
        """Generate negation commands for a configuration block"""
        commands = []
        lines = config.split("\n")
        
        for line in lines:
            line = line.strip()
            if not line or line.startswith("!"):
                continue
            
            # Handle specific command types
            if line.startswith("interface "):
                # Enter interface, then apply negations
                commands.append(line)
            elif line.startswith("router "):
                commands.append(line)
            elif line.startswith("no "):
                # Already negated, remove the "no"
                commands.append(line[3:])
            else:
                # Add "no" prefix
                commands.append(f"no {line}")
        
        return commands


class StateSnapshot:
    """Capture and compare complete network state"""
    
    def __init__(self, device: str):
        self.device = device
        self.timestamp = datetime.now()
        self.config: str = ""
        self.interfaces: dict = {}
        self.routes: dict = {}
        self.neighbors: dict = {}
        self.arp_table: list = []
        self.mac_table: list = []
        self.custom_data: dict = {}
    
    def to_dict(self) -> dict:
        return {
            "device": self.device,
            "timestamp": self.timestamp.isoformat(),
            "config_hash": hashlib.md5(self.config.encode()).hexdigest(),
            "interfaces": self.interfaces,
            "routes": self.routes,
            "neighbors": self.neighbors,
            "arp_entries": len(self.arp_table),
            "mac_entries": len(self.mac_table),
            "custom_data": self.custom_data
        }
    
    def save(self, path: Path):
        """Save snapshot to file"""
        data = {
            "device": self.device,
            "timestamp": self.timestamp.isoformat(),
            "config": self.config,
            "interfaces": self.interfaces,
            "routes": self.routes,
            "neighbors": self.neighbors,
            "arp_table": self.arp_table,
            "mac_table": self.mac_table,
            "custom_data": self.custom_data
        }
        
        with open(path, "w") as f:
            json.dump(data, f, indent=2)
    
    @classmethod
    def load(cls, path: Path) -> 'StateSnapshot':
        """Load snapshot from file"""
        with open(path) as f:
            data = json.load(f)
        
        snapshot = cls(data["device"])
        snapshot.timestamp = datetime.fromisoformat(data["timestamp"])
        snapshot.config = data.get("config", "")
        snapshot.interfaces = data.get("interfaces", {})
        snapshot.routes = data.get("routes", {})
        snapshot.neighbors = data.get("neighbors", {})
        snapshot.arp_table = data.get("arp_table", [])
        snapshot.mac_table = data.get("mac_table", [])
        snapshot.custom_data = data.get("custom_data", {})
        
        return snapshot


class StateComparer:
    """Compare complete network state snapshots"""
    
    def __init__(self):
        self.diff_engine = StateDiffEngine()
    
    def compare(self, old: StateSnapshot, new: StateSnapshot) -> dict:
        """Compare two state snapshots"""
        result = {
            "device": new.device,
            "old_timestamp": old.timestamp.isoformat(),
            "new_timestamp": new.timestamp.isoformat(),
            "changes": {
                "config": None,
                "interfaces": [],
                "routes": [],
                "neighbors": []
            }
        }
        
        # Config diff
        if old.config != new.config:
            result["changes"]["config"] = self.diff_engine.diff_configs(
                new.device,
                old.config,
                new.config,
                old.timestamp.isoformat(),
                new.timestamp.isoformat()
            ).to_dict()
        
        # Interface changes
        old_intfs = set(old.interfaces.keys())
        new_intfs = set(new.interfaces.keys())
        
        for intf in new_intfs - old_intfs:
            result["changes"]["interfaces"].append({
                "type": "added",
                "interface": intf,
                "state": new.interfaces[intf]
            })
        
        for intf in old_intfs - new_intfs:
            result["changes"]["interfaces"].append({
                "type": "removed",
                "interface": intf,
                "state": old.interfaces[intf]
            })
        
        for intf in old_intfs & new_intfs:
            if old.interfaces[intf] != new.interfaces[intf]:
                result["changes"]["interfaces"].append({
                    "type": "modified",
                    "interface": intf,
                    "old_state": old.interfaces[intf],
                    "new_state": new.interfaces[intf]
                })
        
        # Route changes
        old_routes = set(json.dumps(r, sort_keys=True) for r in old.routes.values())
        new_routes = set(json.dumps(r, sort_keys=True) for r in new.routes.values())
        
        result["changes"]["routes_added"] = len(new_routes - old_routes)
        result["changes"]["routes_removed"] = len(old_routes - new_routes)
        
        # Neighbor changes
        old_neighbors = set(old.neighbors.keys())
        new_neighbors = set(new.neighbors.keys())
        
        result["changes"]["neighbors_added"] = list(new_neighbors - old_neighbors)
        result["changes"]["neighbors_removed"] = list(old_neighbors - new_neighbors)
        
        return result
