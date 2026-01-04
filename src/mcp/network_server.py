"""
MCP Server for Network Device Access
Provides standardized tool interface for network operations
"""
from typing import Any
import json
import asyncio
from dataclasses import dataclass
from enum import Enum


# MCP Protocol Types
class MCPMessageType(Enum):
    INITIALIZE = "initialize"
    LIST_TOOLS = "tools/list"
    CALL_TOOL = "tools/call"
    LIST_RESOURCES = "resources/list"
    READ_RESOURCE = "resources/read"


@dataclass
class MCPTool:
    name: str
    description: str
    inputSchema: dict


@dataclass
class MCPResource:
    uri: str
    name: str
    description: str
    mimeType: str = "application/json"


class NetworkMCPServer:
    """
    MCP Server providing network device access tools.
    
    Integrates with:
    - Netmiko for CLI access
    - NAPALM for multi-vendor abstraction
    - Containerlab for lab simulation
    """
    
    def __init__(self, config: dict = None):
        self.config = config or {}
        self.tools = self._register_tools()
        self.resources = self._register_resources()
        
        # Device connection cache
        self.connections = {}
    
    def _register_tools(self) -> dict[str, MCPTool]:
        """Register available MCP tools"""
        return {
            "network_connect": MCPTool(
                name="network_connect",
                description="Establish connection to a network device",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "host": {"type": "string", "description": "Device IP or hostname"},
                        "device_type": {
                            "type": "string",
                            "enum": ["cisco_ios", "cisco_nxos", "cisco_asa", "juniper_junos", "arista_eos", "paloalto_panos"],
                            "description": "Device platform type"
                        },
                        "username": {"type": "string"},
                        "use_keys": {"type": "boolean", "default": False, "description": "Use SSH key authentication"}
                    },
                    "required": ["host", "device_type"]
                }
            ),
            "network_command": MCPTool(
                name="network_command",
                description="Execute a show command on a network device",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "host": {"type": "string"},
                        "command": {"type": "string", "description": "Show command to execute"},
                        "parse": {"type": "boolean", "default": True, "description": "Parse output with TextFSM/Genie"}
                    },
                    "required": ["host", "command"]
                }
            ),
            "network_config": MCPTool(
                name="network_config",
                description="Apply configuration to a network device (requires approval)",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "host": {"type": "string"},
                        "config_commands": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Configuration commands to apply"
                        },
                        "save_config": {"type": "boolean", "default": False}
                    },
                    "required": ["host", "config_commands"]
                }
            ),
            "network_backup": MCPTool(
                name="network_backup",
                description="Backup device configuration",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "host": {"type": "string"},
                        "backup_path": {"type": "string", "description": "Path to save backup"}
                    },
                    "required": ["host"]
                }
            ),
            "network_compare": MCPTool(
                name="network_compare",
                description="Compare running config to a baseline or candidate",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "host": {"type": "string"},
                        "compare_to": {
                            "type": "string",
                            "enum": ["startup", "backup", "candidate"],
                            "description": "What to compare running config against"
                        },
                        "candidate_config": {"type": "string", "description": "Candidate config if comparing to candidate"}
                    },
                    "required": ["host", "compare_to"]
                }
            ),
            "network_facts": MCPTool(
                name="network_facts",
                description="Get device facts using NAPALM",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "host": {"type": "string"},
                        "fact_types": {
                            "type": "array",
                            "items": {
                                "type": "string",
                                "enum": ["facts", "interfaces", "interfaces_ip", "lldp_neighbors", "bgp_neighbors", "route_table", "arp_table", "mac_table"]
                            },
                            "default": ["facts"]
                        }
                    },
                    "required": ["host"]
                }
            ),
            "network_ping": MCPTool(
                name="network_ping",
                description="Execute ping from network device",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "host": {"type": "string", "description": "Source device"},
                        "destination": {"type": "string", "description": "Destination to ping"},
                        "source_interface": {"type": "string"},
                        "count": {"type": "integer", "default": 5}
                    },
                    "required": ["host", "destination"]
                }
            ),
            "network_traceroute": MCPTool(
                name="network_traceroute",
                description="Execute traceroute from network device",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "host": {"type": "string"},
                        "destination": {"type": "string"}
                    },
                    "required": ["host", "destination"]
                }
            ),
            "containerlab_deploy": MCPTool(
                name="containerlab_deploy",
                description="Deploy a Containerlab topology for testing",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "topology_file": {"type": "string", "description": "Path to clab topology YAML"},
                        "name": {"type": "string", "description": "Lab name"}
                    },
                    "required": ["topology_file"]
                }
            ),
            "containerlab_destroy": MCPTool(
                name="containerlab_destroy",
                description="Destroy a Containerlab topology",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "name": {"type": "string", "description": "Lab name to destroy"}
                    },
                    "required": ["name"]
                }
            )
        }
    
    def _register_resources(self) -> dict[str, MCPResource]:
        """Register available MCP resources"""
        return {
            "device://inventory": MCPResource(
                uri="device://inventory",
                name="Device Inventory",
                description="List of managed network devices"
            ),
            "topology://current": MCPResource(
                uri="topology://current",
                name="Current Topology",
                description="Current network topology graph"
            ),
            "config://templates": MCPResource(
                uri="config://templates",
                name="Configuration Templates",
                description="Available configuration templates"
            ),
            "compliance://rules": MCPResource(
                uri="compliance://rules",
                name="Compliance Rules",
                description="Active compliance rules and policies"
            )
        }
    
    async def handle_message(self, message: dict) -> dict:
        """Handle incoming MCP message"""
        msg_type = message.get("method")
        msg_id = message.get("id")
        params = message.get("params", {})
        
        try:
            if msg_type == MCPMessageType.INITIALIZE.value:
                return self._handle_initialize(msg_id)
            
            elif msg_type == MCPMessageType.LIST_TOOLS.value:
                return self._handle_list_tools(msg_id)
            
            elif msg_type == MCPMessageType.CALL_TOOL.value:
                return await self._handle_call_tool(msg_id, params)
            
            elif msg_type == MCPMessageType.LIST_RESOURCES.value:
                return self._handle_list_resources(msg_id)
            
            elif msg_type == MCPMessageType.READ_RESOURCE.value:
                return await self._handle_read_resource(msg_id, params)
            
            else:
                return {"id": msg_id, "error": {"code": -32601, "message": f"Unknown method: {msg_type}"}}
        
        except Exception as e:
            return {"id": msg_id, "error": {"code": -32603, "message": str(e)}}
    
    def _handle_initialize(self, msg_id: str) -> dict:
        """Handle initialization"""
        return {
            "id": msg_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "serverInfo": {
                    "name": "network-mcp-server",
                    "version": "1.0.0"
                },
                "capabilities": {
                    "tools": {"listChanged": True},
                    "resources": {"subscribe": True, "listChanged": True}
                }
            }
        }
    
    def _handle_list_tools(self, msg_id: str) -> dict:
        """Return list of available tools"""
        return {
            "id": msg_id,
            "result": {
                "tools": [
                    {
                        "name": tool.name,
                        "description": tool.description,
                        "inputSchema": tool.inputSchema
                    }
                    for tool in self.tools.values()
                ]
            }
        }
    
    async def _handle_call_tool(self, msg_id: str, params: dict) -> dict:
        """Execute a tool"""
        tool_name = params.get("name")
        arguments = params.get("arguments", {})
        
        if tool_name not in self.tools:
            return {"id": msg_id, "error": {"code": -32602, "message": f"Unknown tool: {tool_name}"}}
        
        # Route to appropriate handler
        handler = getattr(self, f"_tool_{tool_name}", None)
        if handler:
            result = await handler(arguments)
            return {"id": msg_id, "result": {"content": [{"type": "text", "text": json.dumps(result, indent=2)}]}}
        
        return {"id": msg_id, "error": {"code": -32603, "message": f"Handler not implemented: {tool_name}"}}
    
    def _handle_list_resources(self, msg_id: str) -> dict:
        """Return list of available resources"""
        return {
            "id": msg_id,
            "result": {
                "resources": [
                    {
                        "uri": res.uri,
                        "name": res.name,
                        "description": res.description,
                        "mimeType": res.mimeType
                    }
                    for res in self.resources.values()
                ]
            }
        }
    
    async def _handle_read_resource(self, msg_id: str, params: dict) -> dict:
        """Read a resource"""
        uri = params.get("uri")
        
        if uri == "device://inventory":
            content = await self._get_device_inventory()
        elif uri == "topology://current":
            content = await self._get_topology()
        elif uri == "config://templates":
            content = await self._get_templates()
        elif uri == "compliance://rules":
            content = await self._get_compliance_rules()
        else:
            return {"id": msg_id, "error": {"code": -32602, "message": f"Unknown resource: {uri}"}}
        
        return {
            "id": msg_id,
            "result": {
                "contents": [{"uri": uri, "mimeType": "application/json", "text": json.dumps(content)}]
            }
        }
    
    # Tool implementations
    async def _tool_network_connect(self, args: dict) -> dict:
        """Establish device connection"""
        # In production: Use Netmiko/NAPALM
        host = args["host"]
        device_type = args["device_type"]
        
        # Simulated connection
        self.connections[host] = {
            "host": host,
            "device_type": device_type,
            "connected": True
        }
        
        return {"status": "connected", "host": host, "device_type": device_type}
    
    async def _tool_network_command(self, args: dict) -> dict:
        """Execute show command"""
        host = args["host"]
        command = args["command"]
        parse = args.get("parse", True)
        
        # In production: Execute via Netmiko
        # Simulated output
        if "interface" in command.lower():
            output = """
Interface              IP-Address      OK? Method Status                Protocol
GigabitEthernet0/0     10.0.0.1        YES NVRAM  up                    up
GigabitEthernet0/1     10.0.1.1        YES NVRAM  up                    up
Loopback0              192.168.1.1     YES NVRAM  up                    up
"""
        elif "version" in command.lower():
            output = "Cisco IOS XE Software, Version 17.6.3"
        else:
            output = f"Command executed: {command}"
        
        result = {"host": host, "command": command, "output": output}
        
        if parse:
            # Would use TextFSM/Genie for parsing
            result["parsed"] = True
        
        return result
    
    async def _tool_network_config(self, args: dict) -> dict:
        """Apply configuration"""
        host = args["host"]
        commands = args["config_commands"]
        save = args.get("save_config", False)
        
        # In production: Would require approval flow
        return {
            "host": host,
            "commands_applied": len(commands),
            "config_saved": save,
            "status": "success"
        }
    
    async def _tool_network_backup(self, args: dict) -> dict:
        """Backup configuration"""
        host = args["host"]
        backup_path = args.get("backup_path", f"/backups/{host}.cfg")
        
        return {
            "host": host,
            "backup_path": backup_path,
            "status": "backed_up",
            "size_bytes": 15420
        }
    
    async def _tool_network_compare(self, args: dict) -> dict:
        """Compare configurations"""
        host = args["host"]
        compare_to = args["compare_to"]
        
        return {
            "host": host,
            "compare_to": compare_to,
            "differences": [],
            "identical": True
        }
    
    async def _tool_network_facts(self, args: dict) -> dict:
        """Get device facts via NAPALM"""
        host = args["host"]
        fact_types = args.get("fact_types", ["facts"])
        
        facts = {}
        
        if "facts" in fact_types:
            facts["facts"] = {
                "hostname": host,
                "vendor": "Cisco",
                "model": "C9300-48P",
                "serial_number": "FCW2212G0AB",
                "os_version": "17.6.3",
                "uptime": 3888000
            }
        
        if "interfaces" in fact_types:
            facts["interfaces"] = {
                "GigabitEthernet1/0/1": {"is_up": True, "speed": 1000, "description": "Uplink"},
                "GigabitEthernet1/0/2": {"is_up": True, "speed": 1000, "description": "User"}
            }
        
        if "lldp_neighbors" in fact_types:
            facts["lldp_neighbors"] = {
                "GigabitEthernet1/0/1": [{"hostname": "core-sw-01", "port": "Eth1/1"}]
            }
        
        return {"host": host, "facts": facts}
    
    async def _tool_network_ping(self, args: dict) -> dict:
        """Execute ping from device"""
        return {
            "host": args["host"],
            "destination": args["destination"],
            "packets_sent": args.get("count", 5),
            "packets_received": args.get("count", 5),
            "packet_loss": "0%",
            "avg_rtt": "2.5ms"
        }
    
    async def _tool_network_traceroute(self, args: dict) -> dict:
        """Execute traceroute"""
        return {
            "host": args["host"],
            "destination": args["destination"],
            "hops": [
                {"hop": 1, "ip": "10.0.0.1", "rtt": "1ms"},
                {"hop": 2, "ip": "10.0.1.1", "rtt": "2ms"},
                {"hop": 3, "ip": args["destination"], "rtt": "5ms"}
            ]
        }
    
    async def _tool_containerlab_deploy(self, args: dict) -> dict:
        """Deploy Containerlab topology"""
        return {
            "topology_file": args["topology_file"],
            "name": args.get("name", "lab"),
            "status": "deployed",
            "nodes": ["spine1", "spine2", "leaf1", "leaf2"]
        }
    
    async def _tool_containerlab_destroy(self, args: dict) -> dict:
        """Destroy Containerlab topology"""
        return {
            "name": args["name"],
            "status": "destroyed"
        }
    
    # Resource handlers
    async def _get_device_inventory(self) -> dict:
        return {
            "devices": [
                {"hostname": "core-sw-01", "ip": "10.0.0.1", "type": "cisco_nxos"},
                {"hostname": "core-sw-02", "ip": "10.0.0.2", "type": "cisco_nxos"},
                {"hostname": "access-sw-01", "ip": "10.0.1.1", "type": "cisco_ios"}
            ]
        }
    
    async def _get_topology(self) -> dict:
        return {
            "nodes": ["core-sw-01", "core-sw-02", "access-sw-01"],
            "edges": [
                {"source": "access-sw-01", "target": "core-sw-01"},
                {"source": "access-sw-01", "target": "core-sw-02"}
            ]
        }
    
    async def _get_templates(self) -> dict:
        return {
            "templates": [
                {"name": "access_port", "description": "Standard access port config"},
                {"name": "trunk_port", "description": "Standard trunk port config"},
                {"name": "ntp_config", "description": "NTP configuration template"}
            ]
        }
    
    async def _get_compliance_rules(self) -> dict:
        return {
            "frameworks": ["CIS", "STIG", "NIST"],
            "rule_count": 45,
            "enabled": True
        }


# Example MCP server runner
async def run_mcp_server():
    """Run the MCP server (stdio transport)"""
    import sys
    
    server = NetworkMCPServer()
    
    # Read from stdin, write to stdout (MCP stdio transport)
    while True:
        try:
            line = sys.stdin.readline()
            if not line:
                break
            
            message = json.loads(line)
            response = await server.handle_message(message)
            
            sys.stdout.write(json.dumps(response) + "\n")
            sys.stdout.flush()
            
        except json.JSONDecodeError:
            continue
        except Exception as e:
            sys.stderr.write(f"Error: {e}\n")


if __name__ == "__main__":
    asyncio.run(run_mcp_server())
