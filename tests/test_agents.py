"""
Integration Tests for Network Multi-Agent System
Tests agent coordination and workflow execution
"""
import pytest
import asyncio
from unittest.mock import AsyncMock, patch, MagicMock

import sys
sys.path.insert(0, '/home/claude/network-agents')

from src.agents.orchestrator import AgentOrchestrator, process_network_request
from src.agents.base import AgentContext, AgentRole, Priority
from src.agents.topology_agent import TopologyAgent
from src.agents.compliance_agent import ComplianceAgent, ComplianceRule, ComplianceFramework, Severity
from src.agents.troubleshoot_agent import TroubleshootingAgent
from src.agents.change_agent import ChangeAgent
from src.agents.interface_agent import InterfaceAgent


# =============================================================================
# Fixtures
# =============================================================================
@pytest.fixture
def orchestrator():
    """Create orchestrator with default config"""
    return AgentOrchestrator({
        "require_change_approval": False,
        "environment": "test"
    })


@pytest.fixture
def context():
    """Create basic agent context"""
    return AgentContext(
        session_id="test-001",
        user_intent="Test request",
        devices=["test-sw-01", "test-sw-02"]
    )


# =============================================================================
# Unit Tests - Individual Agents
# =============================================================================
class TestTopologyAgent:
    """Tests for Topology Agent"""
    
    @pytest.mark.asyncio
    async def test_discover_device(self):
        agent = TopologyAgent({})
        result = await agent.execute_tool("discover_device", {
            "ip": "10.0.0.1",
            "device_type": "cisco_ios"
        })
        
        assert result["success"]
        assert "hostname" in result["result"]
        assert result["result"]["ip"] == "10.0.0.1"
    
    @pytest.mark.asyncio
    async def test_build_topology(self):
        agent = TopologyAgent({})
        result = await agent.execute_tool("build_topology", {
            "seed_ips": ["10.0.0.1"],
            "max_hops": 2
        })
        
        assert result["success"]
        assert result["result"]["devices_discovered"] > 0
        assert "topology" in result["result"]
    
    @pytest.mark.asyncio
    async def test_get_neighbors(self):
        agent = TopologyAgent({})
        result = await agent.execute_tool("get_neighbors", {
            "hostname": "test-sw-01"
        })
        
        assert result["success"]
        assert "neighbors" in result["result"]
    
    @pytest.mark.asyncio
    async def test_process_discovery_intent(self, context):
        agent = TopologyAgent({})
        context.user_intent = "discover network topology"
        
        result = await agent.process(context)
        
        assert len(result.findings) > 0
        assert result.findings[0]["agent"] == "topology"


class TestComplianceAgent:
    """Tests for Compliance Agent"""
    
    @pytest.mark.asyncio
    async def test_check_device_compliance(self):
        agent = ComplianceAgent()
        result = await agent.execute_tool("check_device_compliance", {
            "hostname": "test-sw-01",
            "frameworks": ["cis", "stig"]
        })
        
        assert result["success"]
        assert "compliance_percentage" in result["result"]
        assert "violations" in result["result"]
    
    @pytest.mark.asyncio
    async def test_generate_remediation(self):
        agent = ComplianceAgent()
        violations = [
            {"rule_id": "CIS-CISCO-1.1.1", "severity": "high"},
            {"rule_id": "STIG-NET-000100", "severity": "critical"}
        ]
        
        result = await agent.execute_tool("generate_remediation", {
            "violations": violations
        })
        
        assert result["success"]
        assert "steps" in result["result"]
        assert result["result"]["total_remediations"] == 2
    
    @pytest.mark.asyncio
    async def test_custom_rule(self):
        custom_rule = ComplianceRule(
            id="TEST-001",
            framework=ComplianceFramework.CUSTOM,
            title="Test Rule",
            description="Test description",
            severity=Severity.HIGH,
            check_command="show test",
            remediation="test config",
            regex_pass=r"test pass",
            regex_fail=r"test fail"
        )
        
        agent = ComplianceAgent(custom_rules=[custom_rule])
        
        result = await agent.execute_tool("list_rules", {"framework": "custom"})
        assert result["success"]
        assert any(r["id"] == "TEST-001" for r in result["result"]["rules"])
    
    @pytest.mark.asyncio
    async def test_compliance_report(self):
        agent = ComplianceAgent()
        result = await agent.execute_tool("compliance_report", {
            "devices": ["test-sw-01", "test-sw-02"],
            "format": "detailed"
        })
        
        assert result["success"]
        assert "overall_compliance" in result["result"]
        assert result["result"]["devices_scanned"] == 2


class TestTroubleshootAgent:
    """Tests for Troubleshooting Agent"""
    
    @pytest.mark.asyncio
    async def test_ping_test(self):
        agent = TroubleshootingAgent()
        result = await agent.execute_tool("ping_test", {
            "source": "test-sw-01",
            "destination": "8.8.8.8",
            "count": 5
        })
        
        assert result["success"]
        assert result["result"]["status"] == "success"
        assert "avg_rtt" in result["result"]
    
    @pytest.mark.asyncio
    async def test_traceroute(self):
        agent = TroubleshootingAgent()
        result = await agent.execute_tool("traceroute", {
            "source": "test-sw-01",
            "destination": "10.0.1.1"
        })
        
        assert result["success"]
        assert "hops" in result["result"]
        assert result["result"]["path_complete"]
    
    @pytest.mark.asyncio
    async def test_check_interface(self):
        agent = TroubleshootingAgent()
        result = await agent.execute_tool("check_interface", {
            "hostname": "test-sw-01",
            "interface": "GigabitEthernet1/0/1"
        })
        
        assert result["success"]
        assert result["result"]["status"] == "up"
        assert "analysis" in result["result"]
    
    @pytest.mark.asyncio
    async def test_diagnostic_workflow(self):
        agent = TroubleshootingAgent()
        result = await agent.execute_tool("run_diagnostic_workflow", {
            "symptom": "Users experiencing slow network access",
            "affected_hosts": ["test-sw-01"]
        })
        
        assert result["success"]
        assert "root_cause" in result["result"]
        assert result["result"]["root_cause"]["confidence"] > 0


class TestChangeAgent:
    """Tests for Change Agent"""
    
    @pytest.mark.asyncio
    async def test_create_change_request(self):
        agent = ChangeAgent(require_approval=False)
        result = await agent.execute_tool("create_change_request", {
            "title": "Test Change",
            "description": "Test change description",
            "devices": ["test-sw-01"],
            "commands": ["interface Gi1/0/1", "description Test"],
            "change_type": "configuration"
        })
        
        assert result["success"]
        assert "change_id" in result["result"]
    
    @pytest.mark.asyncio
    async def test_backup_config(self):
        agent = ChangeAgent()
        result = await agent.execute_tool("backup_config", {
            "hostname": "test-sw-01"
        })
        
        assert result["success"]
        assert result["result"]["backup_status"] == "success"
        assert "config_hash" in result["result"]
    
    @pytest.mark.asyncio
    async def test_change_workflow(self):
        agent = ChangeAgent(require_approval=False)
        
        # Create change
        create_result = await agent.execute_tool("create_change_request", {
            "title": "Test Workflow",
            "devices": ["test-sw-01"],
            "commands": ["test command"]
        })
        change_id = create_result["result"]["change_id"]
        
        # Run pre-checks
        pre_result = await agent.execute_tool("run_pre_checks", {
            "change_id": change_id
        })
        assert pre_result["result"]["all_passed"]
        
        # Execute change (dry run)
        exec_result = await agent.execute_tool("execute_change", {
            "change_id": change_id,
            "dry_run": True
        })
        assert exec_result["result"]["mode"] == "dry_run"


class TestInterfaceAgent:
    """Tests for Interface Agent"""
    
    @pytest.mark.asyncio
    async def test_parse_intent_troubleshoot(self):
        agent = InterfaceAgent()
        result = await agent.execute_tool("parse_intent", {
            "user_input": "Troubleshoot slow network on 10.0.0.1"
        })
        
        assert result["success"]
        assert result["result"]["action"] == "troubleshoot"
        assert "10.0.0.1" in result["result"]["targets"]
    
    @pytest.mark.asyncio
    async def test_parse_intent_compliance(self):
        agent = InterfaceAgent()
        result = await agent.execute_tool("parse_intent", {
            "user_input": "Run CIS compliance audit on core-sw-01"
        })
        
        assert result["success"]
        assert result["result"]["action"] == "compliance"
        assert "core-sw-01" in result["result"]["targets"]
    
    @pytest.mark.asyncio
    async def test_parse_intent_urgent(self):
        agent = InterfaceAgent()
        result = await agent.execute_tool("parse_intent", {
            "user_input": "URGENT: Network is down!"
        })
        
        assert result["success"]
        assert result["result"]["urgency"] == "critical"
    
    @pytest.mark.asyncio
    async def test_explain_finding(self):
        agent = InterfaceAgent()
        finding = {
            "action": "compliance_check",
            "result": {
                "compliance_percentage": 75,
                "violations": [{"severity": "critical", "title": "Test"}]
            }
        }
        
        result = await agent.execute_tool("explain_finding", {
            "finding": finding,
            "audience": "management"
        })
        
        assert result["success"]
        assert "summary" in result["result"]
        assert "impact" in result["result"]


# =============================================================================
# Integration Tests - Multi-Agent Workflows
# =============================================================================
class TestOrchestrator:
    """Tests for Agent Orchestrator"""
    
    @pytest.mark.asyncio
    async def test_process_request(self, orchestrator):
        result = await orchestrator.process_request(
            "Check compliance on test switches",
            devices=["test-sw-01"]
        )
        
        assert result["status"] == "completed"
        assert len(result["findings"]) > 0
    
    @pytest.mark.asyncio
    async def test_workflow_execution(self, orchestrator, context):
        context.user_intent = "Run health check"
        
        result = await orchestrator.run_workflow("health_check", context)
        
        assert len(result.findings) > 0
        assert not result.errors
    
    @pytest.mark.asyncio
    async def test_inter_agent_messaging(self, orchestrator):
        """Test that agents communicate via message passing"""
        result = await orchestrator.process_request(
            "Troubleshoot and fix connectivity issues",
            devices=["test-sw-01"]
        )
        
        # Should have findings from multiple agents
        agents_involved = set(f.get("agent") for f in result["findings"])
        assert len(agents_involved) >= 2
    
    @pytest.mark.asyncio
    async def test_troubleshoot_to_change_flow(self, orchestrator):
        """Test troubleshoot agent recommending change"""
        result = await orchestrator.process_request(
            "Diagnose and fix slow network performance",
            devices=["test-sw-01"]
        )
        
        # Should have findings from troubleshoot and possibly change agent
        has_diagnostic = any(
            f.get("action") == "diagnostic_workflow" 
            for f in result["findings"]
        )
        assert has_diagnostic


class TestEndToEndWorkflows:
    """End-to-end workflow tests"""
    
    @pytest.mark.asyncio
    async def test_incident_response_workflow(self):
        """Test complete incident response workflow"""
        result = await process_network_request(
            "URGENT: Core switch is unreachable, users reporting outage",
            devices=["core-sw-01", "core-sw-02"],
            config={"require_change_approval": False}
        )
        
        assert result["status"] == "completed"
        
        # Check workflow steps executed
        actions = [f.get("action") for f in result["findings"]]
        assert any("diagnostic" in a or "troubleshoot" in a for a in actions)
    
    @pytest.mark.asyncio
    async def test_compliance_remediation_workflow(self):
        """Test compliance check with remediation generation"""
        result = await process_network_request(
            "Audit compliance and generate remediation plan",
            devices=["test-sw-01"],
            config={"require_change_approval": False}
        )
        
        assert result["status"] == "completed"
        
        # Should have compliance findings
        compliance_findings = [
            f for f in result["findings"]
            if f.get("agent") == "compliance"
        ]
        assert len(compliance_findings) > 0
    
    @pytest.mark.asyncio
    async def test_topology_discovery_workflow(self):
        """Test network topology discovery"""
        result = await process_network_request(
            "Discover all network devices and map topology",
            devices=["10.0.0.1"],
            config={}
        )
        
        assert result["status"] == "completed"
        
        # Should have topology findings
        topology_findings = [
            f for f in result["findings"]
            if f.get("agent") == "topology"
        ]
        assert len(topology_findings) > 0


# =============================================================================
# Error Handling Tests
# =============================================================================
class TestErrorHandling:
    """Test error handling scenarios"""
    
    @pytest.mark.asyncio
    async def test_unknown_device(self, orchestrator):
        """Test handling of unknown device"""
        result = await orchestrator.process_request(
            "Check compliance",
            devices=["nonexistent-device"]
        )
        
        # Should complete without crashing
        assert result["status"] in ["completed", "error"]
    
    @pytest.mark.asyncio
    async def test_empty_devices(self, orchestrator):
        """Test handling of no devices specified"""
        result = await orchestrator.process_request(
            "Run network health check",
            devices=[]
        )
        
        # Should handle gracefully
        assert result["status"] == "completed"
    
    @pytest.mark.asyncio
    async def test_invalid_workflow(self, orchestrator, context):
        """Test handling of invalid workflow name"""
        context.user_intent = "test"
        
        result = await orchestrator.run_workflow("nonexistent_workflow", context)
        
        assert len(result.errors) > 0


# =============================================================================
# Run Tests
# =============================================================================
if __name__ == "__main__":
    pytest.main([__file__, "-v", "--asyncio-mode=auto"])
