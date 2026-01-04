"""
Topology Agent
Discovers network devices, builds topology graph, detects changes
"""
from .base import BaseAgent, AgentRole, AgentContext, ToolDefinition, AgentMessage, Priority
from dataclasses import dataclass
import asyncio
from typing import Optional


@dataclass
class Device:
    hostname: str
    ip: str
    device_type: str  # cisco_ios, juniper_junos, arista_eos, etc.
    vendor: str
    model: str
    serial: str
    interfaces: list[dict]
    neighbors: list[dict]  # CDP/LLDP discovered
    last_seen: str


@dataclass 
class TopologyEdge:
    source_device: str
    source_interface: str
    target_device: str
    target_interface: str
    link_type: str  # ethernet, fiber, lag, etc.
    bandwidth: int  # Mbps


class TopologyAgent(BaseAgent):
    """
    Responsible for:
    - Device discovery via CDP/LLDP
    - Inventory management
    - Topology graph construction
    - Change detection and alerting
    """
    
    def __init__(self, device_credentials: dict):
        self.credentials = device_credentials
        self.topology_cache: dict[str, Device] = {}
        self.edges: list[TopologyEdge] = []
        
        tools = [
            ToolDefinition(
                name="discover_device",
                description="Connect to a device and gather inventory information",
                parameters={
                    "type": "object",
                    "properties": {
                        "ip": {"type": "string", "description": "Device IP address"},
                        "device_type": {"type": "string", "enum": ["cisco_ios", "cisco_nxos", "juniper_junos", "arista_eos"]}
                    },
                    "required": ["ip", "device_type"]
                },
                handler=self._discover_device
            ),
            ToolDefinition(
                name="get_neighbors",
                description="Get CDP/LLDP neighbors from a device",
                parameters={
                    "type": "object",
                    "properties": {
                        "hostname": {"type": "string"}
                    },
                    "required": ["hostname"]
                },
                handler=self._get_neighbors
            ),
            ToolDefinition(
                name="build_topology",
                description="Build full topology graph from seed devices",
                parameters={
                    "type": "object",
                    "properties": {
                        "seed_ips": {"type": "array", "items": {"type": "string"}},
                        "max_hops": {"type": "integer", "default": 5}
                    },
                    "required": ["seed_ips"]
                },
                handler=self._build_topology
            ),
            ToolDefinition(
                name="detect_changes",
                description="Compare current topology to cached version and report changes",
                parameters={"type": "object", "properties": {}},
                handler=self._detect_changes
            ),
            ToolDefinition(
                name="get_device_info",
                description="Get cached information about a specific device",
                parameters={
                    "type": "object",
                    "properties": {
                        "hostname": {"type": "string"}
                    },
                    "required": ["hostname"]
                },
                handler=self._get_device_info
            )
        ]
        super().__init__(AgentRole.TOPOLOGY, tools)
    
    def get_system_prompt(self) -> str:
        return """You are a Network Topology Agent responsible for maintaining accurate 
network inventory and topology information.

Your capabilities:
- Discover devices using CDP/LLDP protocols
- Build and maintain topology graphs
- Detect and report topology changes
- Provide device inventory information

When asked about the network:
1. First check the topology cache
2. If data is stale (>1 hour), trigger rediscovery
3. Report findings with confidence levels
4. Alert on any unexpected changes

Always provide structured data that other agents can consume."""
    
    async def process(self, context: AgentContext) -> AgentContext:
        """Process topology-related requests"""
        intent = context.user_intent.lower()
        
        if "discover" in intent or "scan" in intent:
            # Full discovery requested
            seed_ips = context.devices or ["10.0.0.1"]  # Default seed
            result = await self._build_topology(seed_ips=seed_ips)
            context.findings.append({
                "agent": self.role.value,
                "action": "topology_discovery",
                "result": result
            })
        
        elif "device" in intent or "inventory" in intent:
            # Device lookup
            for device in context.devices:
                info = await self._get_device_info(hostname=device)
                context.findings.append({
                    "agent": self.role.value,
                    "action": "device_lookup",
                    "device": device,
                    "result": info
                })
        
        elif "change" in intent:
            # Change detection
            changes = await self._detect_changes()
            if changes["changes"]:
                # Alert other agents
                self.send_message(AgentMessage(
                    sender=self.role,
                    recipient=AgentRole.COMPLIANCE,
                    action="topology_change_detected",
                    payload=changes,
                    priority=Priority.HIGH
                ))
            context.findings.append({
                "agent": self.role.value,
                "action": "change_detection",
                "result": changes
            })
        
        return context
    
    # Tool implementations
    async def _discover_device(self, ip: str, device_type: str) -> dict:
        """Connect to device and gather information using Netmiko/NAPALM"""
        # In production: Use netmiko or napalm
        # Simulated response for example
        return {
            "hostname": f"switch-{ip.split('.')[-1]}",
            "ip": ip,
            "device_type": device_type,
            "vendor": "Cisco",
            "model": "C9300-48P",
            "serial": "FCW2212G0AB",
            "version": "17.6.3",
            "uptime": "45 days, 3:22:15",
            "interfaces": [
                {"name": "GigabitEthernet1/0/1", "status": "up", "vlan": 100},
                {"name": "GigabitEthernet1/0/2", "status": "up", "vlan": 100},
                {"name": "TenGigabitEthernet1/1/1", "status": "up", "description": "Uplink to Core"}
            ]
        }
    
    async def _get_neighbors(self, hostname: str) -> dict:
        """Get CDP/LLDP neighbor information"""
        # Simulated - would use 'show cdp neighbors detail' or LLDP equivalent
        return {
            "hostname": hostname,
            "neighbors": [
                {
                    "local_interface": "TenGigabitEthernet1/1/1",
                    "neighbor_device": "core-sw-01",
                    "neighbor_interface": "Ethernet1/1",
                    "platform": "Nexus 9000"
                },
                {
                    "local_interface": "GigabitEthernet1/0/48",
                    "neighbor_device": "access-sw-02",
                    "neighbor_interface": "GigabitEthernet0/1",
                    "platform": "C9200-24P"
                }
            ]
        }
    
    async def _build_topology(self, seed_ips: list[str], max_hops: int = 5) -> dict:
        """BFS discovery starting from seed devices"""
        discovered = {}
        edges = []
        queue = [(ip, 0) for ip in seed_ips]
        visited = set()
        
        while queue:
            ip, hop = queue.pop(0)
            if ip in visited or hop > max_hops:
                continue
            visited.add(ip)
            
            # Discover device
            device = await self._discover_device(ip, "cisco_ios")
            discovered[device["hostname"]] = device
            
            # Get neighbors and queue them
            neighbors = await self._get_neighbors(device["hostname"])
            for neighbor in neighbors["neighbors"]:
                edges.append({
                    "source": device["hostname"],
                    "source_int": neighbor["local_interface"],
                    "target": neighbor["neighbor_device"],
                    "target_int": neighbor["neighbor_interface"]
                })
                # Would resolve neighbor IP and queue - simplified here
        
        self.topology_cache = discovered
        self.edges = edges
        
        return {
            "devices_discovered": len(discovered),
            "edges_discovered": len(edges),
            "devices": list(discovered.keys()),
            "topology": edges
        }
    
    async def _detect_changes(self) -> dict:
        """Compare current state to cached topology"""
        # In production: Compare live scan to cached topology
        return {
            "changes": [],  # Would list new/removed devices, link changes
            "topology_stable": True,
            "last_scan": "2025-01-04T10:30:00Z"
        }
    
    async def _get_device_info(self, hostname: str) -> dict:
        """Return cached device information"""
        if hostname in self.topology_cache:
            return self.topology_cache[hostname]
        return {"error": f"Device {hostname} not in topology cache"}
