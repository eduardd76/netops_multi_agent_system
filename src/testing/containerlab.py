"""
Containerlab Integration for Network Simulation
Allows testing agent workflows against simulated network topologies
"""
import subprocess
import yaml
import json
import os
import asyncio
from dataclasses import dataclass
from typing import Optional
from pathlib import Path
import logging

logger = logging.getLogger(__name__)


@dataclass
class LabNode:
    name: str
    kind: str  # ceos, crpd, srl, linux, etc.
    image: str
    mgmt_ipv4: Optional[str] = None
    startup_config: Optional[str] = None
    env: Optional[dict] = None


@dataclass
class LabLink:
    endpoints: tuple[str, str]  # e.g., ("spine1:eth1", "leaf1:eth1")


@dataclass 
class LabTopology:
    name: str
    nodes: list[LabNode]
    links: list[LabLink]
    mgmt_network: str = "172.20.20.0/24"


class ContainerlabManager:
    """
    Manages Containerlab topologies for agent testing.
    
    Provides:
    - Topology deployment/destruction
    - Node management
    - Configuration injection
    - Integration with agent system
    """
    
    def __init__(self, lab_dir: str = "./labs"):
        self.lab_dir = Path(lab_dir)
        self.lab_dir.mkdir(exist_ok=True)
        self.active_labs: dict[str, dict] = {}
    
    def generate_topology_file(self, topology: LabTopology) -> str:
        """Generate containerlab YAML topology file"""
        clab_config = {
            "name": topology.name,
            "mgmt": {
                "network": "clab-mgmt",
                "ipv4-subnet": topology.mgmt_network
            },
            "topology": {
                "nodes": {},
                "links": []
            }
        }
        
        # Add nodes
        for node in topology.nodes:
            node_config = {
                "kind": node.kind,
                "image": node.image
            }
            if node.mgmt_ipv4:
                node_config["mgmt-ipv4"] = node.mgmt_ipv4
            if node.startup_config:
                node_config["startup-config"] = node.startup_config
            if node.env:
                node_config["env"] = node.env
            
            clab_config["topology"]["nodes"][node.name] = node_config
        
        # Add links
        for link in topology.links:
            clab_config["topology"]["links"].append({
                "endpoints": list(link.endpoints)
            })
        
        # Write to file
        topo_file = self.lab_dir / f"{topology.name}.clab.yml"
        with open(topo_file, "w") as f:
            yaml.dump(clab_config, f, default_flow_style=False)
        
        return str(topo_file)
    
    async def deploy(self, topology: LabTopology) -> dict:
        """Deploy a containerlab topology"""
        topo_file = self.generate_topology_file(topology)
        
        try:
            # Run containerlab deploy
            result = await asyncio.create_subprocess_exec(
                "containerlab", "deploy", "-t", topo_file,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            stdout, stderr = await result.communicate()
            
            if result.returncode != 0:
                return {
                    "status": "failed",
                    "error": stderr.decode(),
                    "topology": topology.name
                }
            
            # Get node information
            nodes_info = await self._get_lab_info(topology.name)
            
            self.active_labs[topology.name] = {
                "topology_file": topo_file,
                "nodes": nodes_info
            }
            
            return {
                "status": "deployed",
                "topology": topology.name,
                "nodes": nodes_info
            }
            
        except FileNotFoundError:
            return {
                "status": "failed",
                "error": "containerlab not installed",
                "topology": topology.name
            }
    
    async def destroy(self, lab_name: str) -> dict:
        """Destroy a containerlab topology"""
        if lab_name not in self.active_labs:
            topo_file = self.lab_dir / f"{lab_name}.clab.yml"
        else:
            topo_file = self.active_labs[lab_name]["topology_file"]
        
        try:
            result = await asyncio.create_subprocess_exec(
                "containerlab", "destroy", "-t", str(topo_file), "--cleanup",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            await result.communicate()
            
            if lab_name in self.active_labs:
                del self.active_labs[lab_name]
            
            return {"status": "destroyed", "topology": lab_name}
            
        except Exception as e:
            return {"status": "failed", "error": str(e)}
    
    async def _get_lab_info(self, lab_name: str) -> list[dict]:
        """Get information about deployed lab nodes"""
        try:
            result = await asyncio.create_subprocess_exec(
                "containerlab", "inspect", "-f", "json", "-n", lab_name,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            stdout, _ = await result.communicate()
            
            data = json.loads(stdout.decode())
            nodes = []
            
            for container in data.get("containers", []):
                nodes.append({
                    "name": container.get("name", "").replace(f"clab-{lab_name}-", ""),
                    "container_id": container.get("container_id"),
                    "image": container.get("image"),
                    "kind": container.get("kind"),
                    "state": container.get("state"),
                    "ipv4": container.get("ipv4_address"),
                    "ipv6": container.get("ipv6_address")
                })
            
            return nodes
            
        except Exception as e:
            logger.error(f"Failed to get lab info: {e}")
            return []
    
    async def exec_command(self, lab_name: str, node_name: str, command: str) -> dict:
        """Execute command on a lab node"""
        container_name = f"clab-{lab_name}-{node_name}"
        
        try:
            result = await asyncio.create_subprocess_exec(
                "docker", "exec", container_name, "bash", "-c", command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            stdout, stderr = await result.communicate()
            
            return {
                "node": node_name,
                "command": command,
                "stdout": stdout.decode(),
                "stderr": stderr.decode(),
                "returncode": result.returncode
            }
            
        except Exception as e:
            return {
                "node": node_name,
                "command": command,
                "error": str(e)
            }
    
    def get_node_connection_info(self, lab_name: str, node_name: str) -> dict:
        """Get connection details for a node (for Netmiko/NAPALM)"""
        if lab_name not in self.active_labs:
            return {"error": "Lab not found"}
        
        nodes = self.active_labs[lab_name].get("nodes", [])
        node = next((n for n in nodes if n["name"] == node_name), None)
        
        if not node:
            return {"error": "Node not found"}
        
        # Map kind to device_type
        kind_to_device = {
            "ceos": "arista_eos",
            "crpd": "juniper_junos",
            "srl": "nokia_srl",
            "vr-cisco_csr": "cisco_ios",
            "vr-cisco_xrv9k": "cisco_xr"
        }
        
        return {
            "host": node["ipv4"].split("/")[0] if node.get("ipv4") else "localhost",
            "device_type": kind_to_device.get(node.get("kind"), "linux"),
            "username": "admin",
            "password": "admin",  # Default for most lab images
            "port": 22
        }


# Pre-defined test topologies
class TestTopologies:
    """Collection of pre-built test topologies"""
    
    @staticmethod
    def spine_leaf_2x2() -> LabTopology:
        """2 spine + 2 leaf topology"""
        return LabTopology(
            name="spine-leaf-2x2",
            nodes=[
                LabNode(name="spine1", kind="ceos", image="ceos:4.28.0F"),
                LabNode(name="spine2", kind="ceos", image="ceos:4.28.0F"),
                LabNode(name="leaf1", kind="ceos", image="ceos:4.28.0F"),
                LabNode(name="leaf2", kind="ceos", image="ceos:4.28.0F"),
            ],
            links=[
                LabLink(endpoints=("spine1:eth1", "leaf1:eth1")),
                LabLink(endpoints=("spine1:eth2", "leaf2:eth1")),
                LabLink(endpoints=("spine2:eth1", "leaf1:eth2")),
                LabLink(endpoints=("spine2:eth2", "leaf2:eth2")),
            ]
        )
    
    @staticmethod
    def three_tier() -> LabTopology:
        """Traditional 3-tier: core, distribution, access"""
        return LabTopology(
            name="three-tier",
            nodes=[
                LabNode(name="core1", kind="ceos", image="ceos:4.28.0F"),
                LabNode(name="dist1", kind="ceos", image="ceos:4.28.0F"),
                LabNode(name="dist2", kind="ceos", image="ceos:4.28.0F"),
                LabNode(name="access1", kind="ceos", image="ceos:4.28.0F"),
                LabNode(name="access2", kind="ceos", image="ceos:4.28.0F"),
            ],
            links=[
                LabLink(endpoints=("core1:eth1", "dist1:eth1")),
                LabLink(endpoints=("core1:eth2", "dist2:eth1")),
                LabLink(endpoints=("dist1:eth2", "access1:eth1")),
                LabLink(endpoints=("dist1:eth3", "access2:eth1")),
                LabLink(endpoints=("dist2:eth2", "access1:eth2")),
                LabLink(endpoints=("dist2:eth3", "access2:eth2")),
            ]
        )
    
    @staticmethod
    def multivendor() -> LabTopology:
        """Multi-vendor topology for testing"""
        return LabTopology(
            name="multivendor",
            nodes=[
                LabNode(name="arista", kind="ceos", image="ceos:4.28.0F"),
                LabNode(name="juniper", kind="crpd", image="crpd:23.2R1"),
                LabNode(name="nokia", kind="srl", image="ghcr.io/nokia/srlinux:23.7.1"),
                LabNode(name="linux", kind="linux", image="alpine:latest"),
            ],
            links=[
                LabLink(endpoints=("arista:eth1", "juniper:eth1")),
                LabLink(endpoints=("juniper:eth2", "nokia:e1-1")),
                LabLink(endpoints=("nokia:e1-2", "arista:eth2")),
                LabLink(endpoints=("arista:eth3", "linux:eth1")),
            ]
        )
    
    @staticmethod
    def wan_mpls() -> LabTopology:
        """WAN/MPLS topology with PE/P/CE"""
        return LabTopology(
            name="wan-mpls",
            nodes=[
                LabNode(name="pe1", kind="crpd", image="crpd:23.2R1"),
                LabNode(name="pe2", kind="crpd", image="crpd:23.2R1"),
                LabNode(name="p1", kind="crpd", image="crpd:23.2R1"),
                LabNode(name="ce1", kind="ceos", image="ceos:4.28.0F"),
                LabNode(name="ce2", kind="ceos", image="ceos:4.28.0F"),
            ],
            links=[
                LabLink(endpoints=("ce1:eth1", "pe1:eth1")),
                LabLink(endpoints=("pe1:eth2", "p1:eth1")),
                LabLink(endpoints=("p1:eth2", "pe2:eth1")),
                LabLink(endpoints=("pe2:eth2", "ce2:eth1")),
            ]
        )


# Integration with agent system
class LabAgentIntegration:
    """
    Integrates Containerlab with the agent system for testing.
    
    Provides:
    - Automatic lab deployment for test scenarios
    - Device credential injection
    - Test result validation
    """
    
    def __init__(self, clab_manager: ContainerlabManager):
        self.clab = clab_manager
        self.test_results = []
    
    async def setup_test_environment(
        self, 
        topology: LabTopology,
        orchestrator  # AgentOrchestrator
    ) -> dict:
        """Deploy lab and configure orchestrator"""
        # Deploy topology
        deploy_result = await self.clab.deploy(topology)
        
        if deploy_result["status"] != "deployed":
            return deploy_result
        
        # Update orchestrator with lab device credentials
        credentials = {}
        for node in deploy_result.get("nodes", []):
            conn_info = self.clab.get_node_connection_info(topology.name, node["name"])
            credentials[node["name"]] = conn_info
        
        # Inject credentials (would modify orchestrator config)
        # orchestrator.config["device_credentials"] = credentials
        
        return {
            "status": "ready",
            "topology": topology.name,
            "nodes": deploy_result["nodes"],
            "credentials": credentials
        }
    
    async def run_test_scenario(
        self,
        scenario_name: str,
        orchestrator,
        request: str,
        devices: list[str],
        expected_outcomes: list[dict]
    ) -> dict:
        """Run a test scenario and validate results"""
        # Execute request through orchestrator
        result = await orchestrator.process_request(request, devices)
        
        # Validate outcomes
        validations = []
        for expected in expected_outcomes:
            validation = self._validate_outcome(result, expected)
            validations.append(validation)
        
        test_result = {
            "scenario": scenario_name,
            "passed": all(v["passed"] for v in validations),
            "result": result,
            "validations": validations
        }
        
        self.test_results.append(test_result)
        return test_result
    
    def _validate_outcome(self, result: dict, expected: dict) -> dict:
        """Validate a single expected outcome"""
        outcome_type = expected.get("type")
        
        if outcome_type == "finding_present":
            # Check if a specific finding exists
            agent = expected.get("agent")
            action = expected.get("action")
            
            found = any(
                f.get("agent") == agent and f.get("action") == action
                for f in result.get("findings", [])
            )
            return {
                "type": outcome_type,
                "expected": expected,
                "passed": found
            }
        
        elif outcome_type == "no_errors":
            has_errors = len(result.get("errors", [])) > 0
            return {
                "type": outcome_type,
                "passed": not has_errors,
                "errors": result.get("errors", [])
            }
        
        elif outcome_type == "compliance_threshold":
            # Check compliance percentage meets threshold
            threshold = expected.get("threshold", 80)
            compliance_pct = None
            
            for finding in result.get("findings", []):
                r = finding.get("result", {})
                if "compliance_percentage" in r:
                    compliance_pct = r["compliance_percentage"]
                    break
            
            return {
                "type": outcome_type,
                "threshold": threshold,
                "actual": compliance_pct,
                "passed": compliance_pct is not None and compliance_pct >= threshold
            }
        
        return {"type": outcome_type, "passed": False, "error": "Unknown validation type"}
    
    async def cleanup(self, topology_name: str):
        """Destroy test topology"""
        return await self.clab.destroy(topology_name)
    
    def get_test_summary(self) -> dict:
        """Get summary of all test results"""
        passed = sum(1 for t in self.test_results if t["passed"])
        failed = len(self.test_results) - passed
        
        return {
            "total": len(self.test_results),
            "passed": passed,
            "failed": failed,
            "pass_rate": f"{passed/len(self.test_results)*100:.1f}%" if self.test_results else "N/A",
            "results": self.test_results
        }
