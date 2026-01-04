"""
Example Workflows demonstrating multi-agent collaboration
for common network engineering tasks
"""
import asyncio
from src.agents.orchestrator import AgentOrchestrator, process_network_request
from src.agents.base import AgentContext


# =============================================================================
# EXAMPLE 1: Troubleshoot Slow Application
# =============================================================================
async def example_troubleshoot_slow_app():
    """
    Scenario: Users report slow application performance
    
    Agent collaboration:
    1. Interface Agent: Parse intent, extract affected systems
    2. Topology Agent: Identify network path between client and server
    3. Troubleshoot Agent: Run diagnostic workflow
    4. Change Agent: Prepare remediation if needed
    5. Interface Agent: Explain findings to engineer
    """
    print("=" * 60)
    print("EXAMPLE 1: Troubleshoot Slow Application")
    print("=" * 60)
    
    orchestrator = AgentOrchestrator({
        "require_change_approval": True,
        "environment": "development"
    })
    
    result = await orchestrator.process_request(
        user_input="Users are reporting slow access to the CRM application. "
                   "The app server is at 10.1.5.100 and users are on VLAN 100.",
        devices=["access-sw-01", "core-sw-01", "fw-01"]
    )
    
    print(f"\nSession ID: {result['session_id']}")
    print(f"Status: {result['status']}")
    print(f"\nFindings ({len(result['findings'])} total):")
    
    for i, finding in enumerate(result['findings'], 1):
        print(f"\n  {i}. Agent: {finding.get('agent')}")
        print(f"     Action: {finding.get('action')}")
        if 'result' in finding:
            r = finding['result']
            if isinstance(r, dict):
                if 'root_cause' in r:
                    print(f"     Root Cause: {r['root_cause'].get('description', 'N/A')}")
                    print(f"     Confidence: {r['root_cause'].get('confidence', 0)*100:.0f}%")
    
    return result


# =============================================================================
# EXAMPLE 2: Compliance Audit with Remediation
# =============================================================================
async def example_compliance_audit():
    """
    Scenario: Run compliance audit and auto-generate remediation
    
    Agent collaboration:
    1. Topology Agent: Get current device inventory
    2. Compliance Agent: Check all devices against CIS/STIG
    3. Change Agent: Create remediation change request
    4. Interface Agent: Generate executive summary
    """
    print("\n" + "=" * 60)
    print("EXAMPLE 2: Compliance Audit with Remediation")
    print("=" * 60)
    
    orchestrator = AgentOrchestrator()
    
    result = await orchestrator.process_request(
        user_input="Run a full compliance audit against CIS and STIG benchmarks "
                   "on all core switches and generate a remediation plan.",
        devices=["core-sw-01", "core-sw-02", "dist-sw-01", "dist-sw-02"]
    )
    
    print(f"\nSession ID: {result['session_id']}")
    print(f"Status: {result['status']}")
    
    # Extract compliance results
    for finding in result['findings']:
        if finding.get('action') == 'compliance_check':
            r = finding.get('result', {})
            print(f"\n  Device: {r.get('hostname')}")
            print(f"  Compliance: {r.get('compliance_percentage', 0)}%")
            print(f"  Violations: {r.get('failed', 0)}")
            
            # Show critical violations
            for v in r.get('violations', [])[:3]:
                if v.get('severity') in ['critical', 'high']:
                    print(f"    - [{v['severity'].upper()}] {v['title']}")
    
    return result


# =============================================================================
# EXAMPLE 3: Safe Configuration Change
# =============================================================================
async def example_config_change():
    """
    Scenario: Deploy VLAN configuration change with validation
    
    Agent collaboration:
    1. Interface Agent: Parse change request
    2. Topology Agent: Identify affected devices
    3. Compliance Agent: Pre-change compliance check
    4. Change Agent: Backup, apply, validate, rollback if needed
    5. Compliance Agent: Post-change compliance check
    """
    print("\n" + "=" * 60)
    print("EXAMPLE 3: Safe Configuration Change")
    print("=" * 60)
    
    # Custom approval callback for demonstration
    async def approval_callback(step, context):
        print(f"\n  ⚠️  APPROVAL REQUIRED: {step.get('action')}")
        print(f"      Devices: {context.devices}")
        # In production: Wait for human approval
        # For demo: Auto-approve
        return True
    
    orchestrator = AgentOrchestrator({
        "require_change_approval": True
    })
    orchestrator.set_approval_callback(approval_callback)
    
    result = await orchestrator.process_request(
        user_input="Add VLAN 200 for the new marketing department "
                   "to all access switches and configure trunk ports.",
        devices=["access-sw-01", "access-sw-02", "access-sw-03"]
    )
    
    print(f"\nSession ID: {result['session_id']}")
    print(f"Status: {result['status']}")
    
    # Show change request status
    for finding in result['findings']:
        if 'change_id' in finding.get('result', {}):
            r = finding['result']
            print(f"\n  Change Request: {r['change_id']}")
            print(f"  Title: {r.get('title', 'N/A')}")
            print(f"  Status: {r.get('status', 'unknown')}")
    
    return result


# =============================================================================
# EXAMPLE 4: Network Discovery and Topology Mapping
# =============================================================================
async def example_discovery():
    """
    Scenario: Discover network topology from seed devices
    
    Agent collaboration:
    1. Topology Agent: CDP/LLDP discovery
    2. Topology Agent: Build topology graph
    3. Compliance Agent: Check discovered devices
    4. Interface Agent: Present findings
    """
    print("\n" + "=" * 60)
    print("EXAMPLE 4: Network Discovery")
    print("=" * 60)
    
    result = await process_network_request(
        "Discover all network devices starting from the core switches "
        "and map the topology.",
        devices=["10.0.0.1", "10.0.0.2"]  # Seed IPs
    )
    
    print(f"\nSession ID: {result['session_id']}")
    print(f"Status: {result['status']}")
    
    for finding in result['findings']:
        if finding.get('action') == 'topology_discovery':
            r = finding.get('result', {})
            print(f"\n  Devices Discovered: {r.get('devices_discovered', 0)}")
            print(f"  Links Discovered: {r.get('edges_discovered', 0)}")
            print(f"  Devices: {', '.join(r.get('devices', []))}")
    
    return result


# =============================================================================
# EXAMPLE 5: Incident Response Workflow
# =============================================================================
async def example_incident_response():
    """
    Scenario: Critical network outage - full incident response
    
    Agent collaboration (time-sensitive):
    1. Interface Agent: Parse incident (CRITICAL priority)
    2. Topology Agent: Quick topology verification
    3. Troubleshoot Agent: Rapid diagnosis
    4. Change Agent: Emergency remediation
    5. Compliance Agent: Post-incident validation
    6. Interface Agent: Generate incident report
    """
    print("\n" + "=" * 60)
    print("EXAMPLE 5: Incident Response")
    print("=" * 60)
    
    orchestrator = AgentOrchestrator({
        "require_change_approval": False,  # Emergency mode
        "environment": "production"
    })
    
    # Run the incident response workflow
    context = AgentContext(
        session_id="INC-001",
        user_intent="URGENT: Core switch core-sw-01 is unreachable. "
                    "Multiple departments reporting network outage.",
        devices=["core-sw-01", "core-sw-02", "dist-sw-01"]
    )
    
    result = await orchestrator.run_workflow("incident_response", context)
    
    print(f"\nSession ID: {result.session_id}")
    print(f"Findings: {len(result.findings)}")
    
    # Summarize incident response
    for finding in result.findings:
        agent = finding.get('agent', 'unknown')
        action = finding.get('action', 'unknown')
        print(f"\n  [{agent.upper()}] {action}")
        
        if 'root_cause' in finding.get('result', {}):
            rc = finding['result']['root_cause']
            print(f"    → Root Cause: {rc.get('description')}")
            print(f"    → Remediation: {rc.get('remediation', ['N/A'])[0]}")
    
    return result


# =============================================================================
# EXAMPLE 6: Multi-Agent Parallel Health Check
# =============================================================================
async def example_health_check():
    """
    Scenario: Quick network health assessment
    
    Agent collaboration (parallel execution):
    - Topology Agent + Compliance Agent run simultaneously
    - Interface Agent summarizes combined results
    """
    print("\n" + "=" * 60)
    print("EXAMPLE 6: Parallel Health Check")
    print("=" * 60)
    
    orchestrator = AgentOrchestrator()
    
    context = AgentContext(
        session_id="HEALTH-001",
        user_intent="Run a quick health check on the network",
        devices=["core-sw-01", "core-sw-02", "access-sw-01"]
    )
    
    result = await orchestrator.run_workflow("health_check", context)
    
    print(f"\nSession ID: {result.session_id}")
    
    # Extract health metrics
    for finding in result.findings:
        if finding.get('action') == 'summary':
            summary = finding.get('result', {})
            print(f"\n  Total Findings: {summary.get('total_findings', 0)}")
            print(f"  Agents Involved: {', '.join(summary.get('agents_involved', []))}")
            
            for highlight in summary.get('highlights', []):
                print(f"    • {highlight.get('message')}")
    
    return result


# =============================================================================
# Main execution
# =============================================================================
async def main():
    """Run all examples"""
    print("\n" + "=" * 60)
    print("NETWORK MULTI-AGENT SYSTEM - EXAMPLE WORKFLOWS")
    print("=" * 60)
    
    # Run examples
    await example_troubleshoot_slow_app()
    await example_compliance_audit()
    await example_config_change()
    await example_discovery()
    await example_incident_response()
    await example_health_check()
    
    print("\n" + "=" * 60)
    print("All examples completed!")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
