# Network Multi-Agent System

AI-powered network operations through coordinated specialized agents.

[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

## Key Features

| Category | Capabilities |
|----------|-------------|
| **Agents** | 5 specialized agents (Topology, Compliance, Troubleshooting, Change, Interface) |
| **Orchestration** | Multi-agent coordination, inter-agent messaging, workflow management |
| **MCP Server** | Model Context Protocol for Claude/GPT tool integration |
| **Device Support** | Cisco IOS/NX-OS/ASA, Arista EOS, Juniper Junos, Palo Alto |
| **Compliance** | CIS Benchmarks, DISA STIG, NIST, PCI-DSS, custom rules |
| **Templates** | Jinja2 config generation with 8+ built-in templates |
| **Events** | Event-driven automation with syslog/SNMP trap parsing |
| **Notifications** | Slack, PagerDuty, MS Teams, generic webhooks |
| **Audit** | Comprehensive logging with rotation and compression |
| **Diff Engine** | Semantic config comparison with rollback generation |
| **Observability** | Prometheus metrics, Grafana dashboards, health checks |
| **Testing** | Containerlab integration for network simulation |
| **CLI** | 20+ commands via `netops` tool |
| **Frontend** | React chat interface with compliance summaries |

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                     Network Engineer (Human)                     │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                      Interface Agent                             │
│  • Natural language understanding                                │
│  • Intent extraction and routing                                 │
│  • Technical explanation generation                              │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                        Orchestrator                              │
│  • Workflow management                                           │
│  • Agent coordination (sequential/parallel/reactive)             │
│  • Human-in-the-loop approval                                    │
└─────────────────────────────────────────────────────────────────┘
                              │
        ┌─────────────────────┼─────────────────────┐
        ▼                     ▼                     ▼
┌───────────────┐     ┌───────────────┐     ┌───────────────┐
│   Topology    │     │  Compliance   │     │ Troubleshoot  │
│    Agent      │     │    Agent      │     │    Agent      │
├───────────────┤     ├───────────────┤     ├───────────────┤
│ • Discovery   │     │ • CIS/STIG    │     │ • Diagnostics │
│ • Inventory   │     │ • Audit       │     │ • Root cause  │
│ • Changes     │     │ • Remediation │     │ • Correlation │
└───────────────┘     └───────────────┘     └───────────────┘
        │                     │                     │
        └─────────────────────┼─────────────────────┘
                              ▼
                    ┌───────────────┐
                    │    Change     │
                    │    Agent      │
                    ├───────────────┤
                    │ • Validation  │
                    │ • Execution   │
                    │ • Rollback    │
                    └───────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                     MCP Server (Tools)                           │
│  • Netmiko/NAPALM device access                                  │
│  • Containerlab lab simulation                                   │
│  • Configuration management                                      │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                     Network Devices                              │
│  Cisco IOS/NX-OS  │  Juniper  │  Arista  │  Palo Alto          │
└─────────────────────────────────────────────────────────────────┘
```

## Agents

### Interface Agent
- Parses natural language requests
- Routes to appropriate specialized agents
- Generates human-readable explanations
- Manages conversation flow

### Topology Agent
- CDP/LLDP-based discovery
- Inventory management
- Topology graph construction
- Change detection

### Compliance Agent
- CIS, STIG, NIST, PCI-DSS benchmarks
- Custom organizational policies
- Automated remediation generation
- Compliance reporting

### Troubleshooting Agent
- Systematic diagnostic workflows
- Layer-by-layer analysis
- Root cause identification
- Log correlation

### Change Agent
- Change request management
- Pre/post validation
- Configuration backup
- Automated rollback

## Installation

```bash
# Clone repository
cd network-agents

# Create virtual environment
python -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Run API server
uvicorn src.api.main:app --reload
```

## Usage

### Natural Language Request
```python
from src.agents.orchestrator import process_network_request

result = await process_network_request(
    "Check compliance on all core switches and generate remediation",
    devices=["core-sw-01", "core-sw-02"]
)
```

### REST API
```bash
# Natural language request
curl -X POST http://localhost:8000/api/v1/request \
  -H "Content-Type: application/json" \
  -d '{"request": "Troubleshoot slow application", "devices": ["sw-01"]}'

# Compliance check
curl -X POST http://localhost:8000/api/v1/compliance/check \
  -H "Content-Type: application/json" \
  -d '{"devices": ["core-sw-01"], "frameworks": ["cis", "stig"]}'

# Run workflow
curl -X POST http://localhost:8000/api/v1/workflows/incident_response/run \
  -H "Content-Type: application/json" \
  -d '{"devices": ["core-sw-01"]}'
```

### MCP Integration
```json
{
  "mcpServers": {
    "network": {
      "command": "python",
      "args": ["src/mcp/network_server.py"],
      "env": {
        "DEVICE_USERNAME": "admin",
        "DEVICE_PASSWORD": "${DEVICE_PASSWORD}"
      }
    }
  }
}
```

## Workflows

| Workflow | Description | Agents |
|----------|-------------|--------|
| `full_audit` | Complete network audit | Topology → Compliance → Interface |
| `incident_response` | Rapid troubleshooting | Troubleshoot → Change → Troubleshoot |
| `change_deployment` | Safe change deployment | Topology ∥ Compliance → Change → Compliance |
| `health_check` | Quick health assessment | Topology ∥ Compliance → Interface |

## Configuration

```python
orchestrator = AgentOrchestrator({
    "require_change_approval": True,  # Human-in-the-loop for changes
    "environment": "production",
    "device_credentials": {
        "username": "admin",
        "use_keys": True
    }
})
```

## Extending

### Add Custom Compliance Rules
```python
from src.agents.compliance_agent import ComplianceRule, ComplianceFramework, Severity

custom_rule = ComplianceRule(
    id="CUSTOM-001",
    framework=ComplianceFramework.CUSTOM,
    title="Require banner",
    description="Login banner must be configured",
    severity=Severity.MEDIUM,
    check_command="show running-config | include banner",
    remediation="banner login ^Authorized access only^",
    regex_pass=r"banner login",
    regex_fail=r"^$"
)

compliance_agent = ComplianceAgent(custom_rules=[custom_rule])
```

### Add Custom Workflow
```python
orchestrator.workflows["custom_workflow"] = Workflow(
    name="Custom Workflow",
    description="Your custom workflow",
    steps=[
        {"agent": AgentRole.TOPOLOGY, "action": "discover"},
        {"agent": AgentRole.COMPLIANCE, "action": "check"},
    ],
    pattern=CoordinationPattern.SEQUENTIAL
)
```

## Project Structure

```
network-agents/
├── src/
│   ├── agents/
│   │   ├── base.py              # Base agent class
│   │   ├── topology_agent.py    # Network discovery
│   │   ├── compliance_agent.py  # Security compliance
│   │   ├── troubleshoot_agent.py # Diagnostics
│   │   ├── change_agent.py      # Change management
│   │   ├── interface_agent.py   # Human interface
│   │   └── orchestrator.py      # Agent coordination
│   ├── mcp/
│   │   └── network_server.py    # MCP tool server
│   └── api/
│       └── main.py              # FastAPI backend
├── examples/
│   └── workflows.py             # Example usage
├── requirements.txt
└── README.md
```

## Dependencies

- Python 3.11+
- FastAPI
- Netmiko (device connectivity)
- NAPALM (multi-vendor abstraction)
- TextFSM (output parsing)
- Containerlab (lab simulation)
