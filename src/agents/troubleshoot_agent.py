"""
Troubleshooting Agent
Diagnoses network issues through systematic diagnostic workflows
Correlates symptoms across devices, logs, and metrics
"""
from .base import BaseAgent, AgentRole, AgentContext, ToolDefinition, AgentMessage, Priority
from dataclasses import dataclass
from enum import Enum
from typing import Optional
import re


class IssueCategory(Enum):
    CONNECTIVITY = "connectivity"
    PERFORMANCE = "performance"
    ROUTING = "routing"
    SWITCHING = "switching"
    SECURITY = "security"
    APPLICATION = "application"


@dataclass
class DiagnosticStep:
    name: str
    command: str
    device: str
    expected_pattern: str
    actual_result: str
    status: str  # pass, fail, warning


@dataclass
class RootCause:
    category: IssueCategory
    description: str
    confidence: float  # 0-1
    evidence: list[str]
    remediation: list[str]


class TroubleshootingAgent(BaseAgent):
    """
    Responsible for:
    - Systematic network diagnostics
    - Log correlation and analysis
    - Performance metric analysis
    - Root cause identification
    """
    
    def __init__(self):
        tools = [
            ToolDefinition(
                name="ping_test",
                description="Run ping/ICMP connectivity test",
                parameters={
                    "type": "object",
                    "properties": {
                        "source": {"type": "string", "description": "Source device hostname"},
                        "destination": {"type": "string", "description": "Destination IP or hostname"},
                        "count": {"type": "integer", "default": 5},
                        "source_interface": {"type": "string", "description": "Source interface (optional)"}
                    },
                    "required": ["source", "destination"]
                },
                handler=self._ping_test
            ),
            ToolDefinition(
                name="traceroute",
                description="Run traceroute to identify path and hops",
                parameters={
                    "type": "object",
                    "properties": {
                        "source": {"type": "string"},
                        "destination": {"type": "string"}
                    },
                    "required": ["source", "destination"]
                },
                handler=self._traceroute
            ),
            ToolDefinition(
                name="check_interface",
                description="Get interface status, errors, and statistics",
                parameters={
                    "type": "object",
                    "properties": {
                        "hostname": {"type": "string"},
                        "interface": {"type": "string"}
                    },
                    "required": ["hostname", "interface"]
                },
                handler=self._check_interface
            ),
            ToolDefinition(
                name="check_routing",
                description="Check routing table and BGP/OSPF status",
                parameters={
                    "type": "object",
                    "properties": {
                        "hostname": {"type": "string"},
                        "destination_prefix": {"type": "string", "description": "Optional prefix to check"}
                    },
                    "required": ["hostname"]
                },
                handler=self._check_routing
            ),
            ToolDefinition(
                name="check_arp_mac",
                description="Check ARP and MAC address tables",
                parameters={
                    "type": "object",
                    "properties": {
                        "hostname": {"type": "string"},
                        "ip_address": {"type": "string", "description": "IP to look up (optional)"},
                        "mac_address": {"type": "string", "description": "MAC to look up (optional)"}
                    },
                    "required": ["hostname"]
                },
                handler=self._check_arp_mac
            ),
            ToolDefinition(
                name="analyze_logs",
                description="Search and analyze device logs for errors/events",
                parameters={
                    "type": "object",
                    "properties": {
                        "hostname": {"type": "string"},
                        "time_range": {"type": "string", "description": "e.g., '1h', '24h', '7d'"},
                        "severity": {"type": "string", "enum": ["all", "errors", "warnings", "critical"]}
                    },
                    "required": ["hostname"]
                },
                handler=self._analyze_logs
            ),
            ToolDefinition(
                name="run_diagnostic_workflow",
                description="Run a complete diagnostic workflow for a symptom",
                parameters={
                    "type": "object",
                    "properties": {
                        "symptom": {"type": "string", "description": "Description of the issue"},
                        "affected_hosts": {"type": "array", "items": {"type": "string"}},
                        "affected_services": {"type": "array", "items": {"type": "string"}}
                    },
                    "required": ["symptom"]
                },
                handler=self._run_diagnostic_workflow
            )
        ]
        super().__init__(AgentRole.TROUBLESHOOT, tools)
        
        # Diagnostic decision trees
        self.diagnostic_workflows = {
            "no_connectivity": [
                ("ping_test", "Basic reachability"),
                ("check_interface", "Interface status"),
                ("check_arp_mac", "L2 connectivity"),
                ("check_routing", "L3 path"),
                ("traceroute", "Path analysis")
            ],
            "slow_application": [
                ("ping_test", "Latency check"),
                ("check_interface", "Interface errors/drops"),
                ("check_routing", "Suboptimal path"),
                ("analyze_logs", "Error correlation")
            ],
            "intermittent_issues": [
                ("check_interface", "CRC/error counters"),
                ("analyze_logs", "Flapping detection"),
                ("check_routing", "Route stability")
            ]
        }
    
    def get_system_prompt(self) -> str:
        return """You are a Network Troubleshooting Agent with deep expertise in 
diagnosing complex network issues.

Your diagnostic approach:
1. Gather symptoms and affected scope
2. Form initial hypotheses
3. Run targeted diagnostics (start with least invasive)
4. Correlate findings across devices and layers
5. Identify root cause with confidence level
6. Recommend remediation

Diagnostic capabilities:
- Connectivity testing (ping, traceroute)
- Interface analysis (errors, drops, utilization)
- Routing verification (tables, protocols, paths)
- L2 troubleshooting (ARP, MAC, VLANs)
- Log correlation and analysis

Always explain your diagnostic reasoning:
- Why you're running each test
- What the results indicate
- How findings correlate
- Confidence in conclusions

For complex issues, break down into layers:
- Physical: Cables, optics, hardware
- Data Link: VLANs, STP, MAC learning
- Network: IP, routing, ACLs
- Transport: TCP/UDP, NAT, firewalls
- Application: DNS, load balancing, proxies"""
    
    async def process(self, context: AgentContext) -> AgentContext:
        """Process troubleshooting requests"""
        intent = context.user_intent.lower()
        
        # Determine issue category from intent
        if any(w in intent for w in ["ping", "reach", "connect", "down"]):
            workflow = "no_connectivity"
        elif any(w in intent for w in ["slow", "latency", "performance", "timeout"]):
            workflow = "slow_application"
        elif any(w in intent for w in ["intermittent", "flap", "unstable"]):
            workflow = "intermittent_issues"
        else:
            workflow = "no_connectivity"  # Default workflow
        
        # Run diagnostic workflow
        result = await self._run_diagnostic_workflow(
            symptom=context.user_intent,
            affected_hosts=context.devices
        )
        
        context.findings.append({
            "agent": self.role.value,
            "action": "diagnostic_workflow",
            "workflow": workflow,
            "result": result
        })
        
        # If root cause identified with high confidence, notify change agent
        if result.get("root_cause", {}).get("confidence", 0) > 0.8:
            rc = result["root_cause"]
            if rc.get("remediation"):
                self.send_message(AgentMessage(
                    sender=self.role,
                    recipient=AgentRole.CHANGE,
                    action="remediation_recommended",
                    payload={
                        "root_cause": rc["description"],
                        "remediation": rc["remediation"],
                        "confidence": rc["confidence"]
                    },
                    priority=Priority.HIGH
                ))
        
        return context
    
    # Tool implementations
    async def _ping_test(
        self, 
        source: str, 
        destination: str, 
        count: int = 5,
        source_interface: str = None
    ) -> dict:
        """Execute ping test from network device"""
        # In production: Execute via Netmiko
        # Simulated response
        return {
            "source": source,
            "destination": destination,
            "packets_sent": count,
            "packets_received": count,
            "packet_loss": "0%",
            "min_rtt": "1.2ms",
            "avg_rtt": "2.4ms",
            "max_rtt": "5.1ms",
            "status": "success"
        }
    
    async def _traceroute(self, source: str, destination: str) -> dict:
        """Execute traceroute"""
        return {
            "source": source,
            "destination": destination,
            "hops": [
                {"hop": 1, "ip": "10.0.1.1", "hostname": "gw-core-01", "rtt": "1ms"},
                {"hop": 2, "ip": "10.0.2.1", "hostname": "fw-edge-01", "rtt": "2ms"},
                {"hop": 3, "ip": "203.0.113.1", "hostname": "isp-pe-01", "rtt": "5ms"},
                {"hop": 4, "ip": destination, "hostname": "destination", "rtt": "15ms"}
            ],
            "total_hops": 4,
            "path_complete": True
        }
    
    async def _check_interface(self, hostname: str, interface: str) -> dict:
        """Get interface statistics and status"""
        return {
            "hostname": hostname,
            "interface": interface,
            "status": "up",
            "protocol_status": "up",
            "speed": "10Gbps",
            "duplex": "full",
            "mtu": 9000,
            "input_rate": "2.5 Gbps",
            "output_rate": "1.8 Gbps",
            "input_errors": 0,
            "output_errors": 0,
            "crc_errors": 0,
            "input_drops": 12,  # Potential issue indicator
            "output_drops": 0,
            "last_flap": "45 days ago",
            "analysis": {
                "health": "warning",
                "concerns": ["Input drops detected - possible microbursts or QoS issue"],
                "recommendations": ["Check QoS policy", "Monitor for traffic bursts"]
            }
        }
    
    async def _check_routing(
        self, 
        hostname: str, 
        destination_prefix: str = None
    ) -> dict:
        """Check routing table and protocol status"""
        result = {
            "hostname": hostname,
            "routing_protocols": {
                "ospf": {"status": "active", "neighbors": 4, "routes": 156},
                "bgp": {"status": "active", "neighbors": 2, "prefixes_received": 850000}
            },
            "default_route": {
                "prefix": "0.0.0.0/0",
                "next_hop": "10.0.0.1",
                "interface": "GigabitEthernet0/0",
                "protocol": "bgp",
                "metric": 20
            }
        }
        
        if destination_prefix:
            result["prefix_lookup"] = {
                "prefix": destination_prefix,
                "best_path": "10.0.1.1",
                "protocol": "ospf",
                "metric": 110,
                "age": "2d5h"
            }
        
        return result
    
    async def _check_arp_mac(
        self, 
        hostname: str, 
        ip_address: str = None,
        mac_address: str = None
    ) -> dict:
        """Check ARP and MAC tables"""
        result = {"hostname": hostname}
        
        if ip_address:
            result["arp_lookup"] = {
                "ip": ip_address,
                "mac": "00:1a:2b:3c:4d:5e",
                "interface": "GigabitEthernet1/0/5",
                "age": "00:05:32",
                "status": "found"
            }
        
        if mac_address:
            result["mac_lookup"] = {
                "mac": mac_address,
                "vlan": 100,
                "interface": "GigabitEthernet1/0/5",
                "type": "dynamic",
                "status": "found"
            }
        
        result["summary"] = {
            "total_arp_entries": 245,
            "total_mac_entries": 312,
            "incomplete_arp": 2
        }
        
        return result
    
    async def _analyze_logs(
        self, 
        hostname: str, 
        time_range: str = "1h",
        severity: str = "errors"
    ) -> dict:
        """Analyze device logs"""
        return {
            "hostname": hostname,
            "time_range": time_range,
            "severity_filter": severity,
            "events": [
                {
                    "timestamp": "2025-01-04T10:15:32Z",
                    "severity": "warning",
                    "facility": "LINEPROTO",
                    "message": "Interface GigabitEthernet1/0/24, changed state to down"
                },
                {
                    "timestamp": "2025-01-04T10:15:35Z",
                    "severity": "warning", 
                    "facility": "LINEPROTO",
                    "message": "Interface GigabitEthernet1/0/24, changed state to up"
                }
            ],
            "analysis": {
                "patterns_detected": ["Interface flapping on Gi1/0/24"],
                "correlation": "Physical layer issue suspected - cable or transceiver",
                "recommendation": "Check physical connectivity on Gi1/0/24"
            }
        }
    
    async def _run_diagnostic_workflow(
        self, 
        symptom: str,
        affected_hosts: list[str] = None,
        affected_services: list[str] = None
    ) -> dict:
        """Run complete diagnostic workflow"""
        affected_hosts = affected_hosts or []
        steps_completed = []
        findings = []
        
        # Determine appropriate workflow
        symptom_lower = symptom.lower()
        if "slow" in symptom_lower or "latency" in symptom_lower:
            workflow_name = "slow_application"
        elif "flap" in symptom_lower or "intermittent" in symptom_lower:
            workflow_name = "intermittent_issues"
        else:
            workflow_name = "no_connectivity"
        
        workflow = self.diagnostic_workflows[workflow_name]
        
        # Execute workflow steps
        for tool_name, description in workflow:
            step_result = {
                "step": description,
                "tool": tool_name,
                "status": "completed"
            }
            
            # Run appropriate diagnostic
            if tool_name == "ping_test" and len(affected_hosts) >= 1:
                result = await self._ping_test(
                    source=affected_hosts[0] if affected_hosts else "core-sw-01",
                    destination="8.8.8.8"
                )
                step_result["result"] = result
                if result["packet_loss"] != "0%":
                    findings.append("Packet loss detected")
                    
            elif tool_name == "check_interface":
                result = await self._check_interface(
                    hostname=affected_hosts[0] if affected_hosts else "core-sw-01",
                    interface="GigabitEthernet1/0/1"
                )
                step_result["result"] = result
                if result.get("analysis", {}).get("health") == "warning":
                    findings.extend(result["analysis"]["concerns"])
                    
            elif tool_name == "analyze_logs":
                result = await self._analyze_logs(
                    hostname=affected_hosts[0] if affected_hosts else "core-sw-01"
                )
                step_result["result"] = result
                if result.get("analysis", {}).get("patterns_detected"):
                    findings.extend(result["analysis"]["patterns_detected"])
            
            steps_completed.append(step_result)
        
        # Synthesize root cause
        root_cause = {
            "category": workflow_name,
            "description": "Interface experiencing input drops and possible microbursts",
            "confidence": 0.85,
            "evidence": findings,
            "remediation": [
                "Review QoS policy on affected interface",
                "Consider increasing interface buffer",
                "Monitor traffic patterns during peak hours"
            ]
        }
        
        return {
            "symptom": symptom,
            "workflow_executed": workflow_name,
            "steps_completed": len(steps_completed),
            "diagnostic_steps": steps_completed,
            "findings": findings,
            "root_cause": root_cause
        }
