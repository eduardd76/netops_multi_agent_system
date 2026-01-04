# Next Steps & Roadmap

## Immediate (Week 1-2)

### 1. Wire Up Real Device Connections
Replace mock implementations with actual network device communication.

```bash
pip install netmiko napalm scrapli
```

**Files to modify:**
- `src/agents/topology_agent.py` - Replace `_execute_command()` mock
- `src/agents/compliance_agent.py` - Add real config retrieval
- `src/agents/change_agent.py` - Implement actual config push

**Example integration:**
```python
# src/devices/connector.py
from netmiko import ConnectHandler

async def execute_command(device: Device, command: str) -> str:
    connection = ConnectHandler(
        device_type=device.platform,
        host=device.ip,
        username=device.credentials.username,
        password=device.credentials.password
    )
    output = connection.send_command(command)
    connection.disconnect()
    return output
```

### 2. Connect LLM Provider
```bash
pip install anthropic
```

**Update `src/llm/provider.py`:**
```python
import anthropic

client = anthropic.Anthropic()

async def complete(messages: list, tools: list = None) -> str:
    response = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=4096,
        messages=messages,
        tools=tools
    )
    return response
```

### 3. Deploy Test Lab
```bash
# Install containerlab
bash -c "$(curl -sL https://get.containerlab.dev)"

# Deploy test topology
cd labs
containerlab deploy -t test-lab.clab.yml

# Verify connectivity
docker exec -it clab-test-lab-spine1 Cli -c "show version"
```

### 4. Run Test Suite
```bash
pip install pytest pytest-asyncio pytest-cov
pytest tests/ -v --cov=src
```

---

## Short-term (Week 3-4)

### 5. SIEM Integration
Connect event bus to your security stack.

**Splunk HEC:**
```python
# src/integrations/splunk.py
import aiohttp

async def send_to_splunk(event: dict, hec_url: str, token: str):
    async with aiohttp.ClientSession() as session:
        await session.post(
            f"{hec_url}/services/collector/event",
            json={"event": event},
            headers={"Authorization": f"Splunk {token}"}
        )
```

**CrowdStrike Falcon:**
```python
# src/integrations/crowdstrike.py
from falconpy import Hosts, Detections

def correlate_with_endpoint(ip: str) -> dict:
    hosts = Hosts(client_id=CS_ID, client_secret=CS_SECRET)
    return hosts.query_devices_by_filter(filter=f"local_ip:'{ip}'")
```

### 6. Add MISP Threat Intelligence
```python
# src/integrations/misp.py
from pymisp import PyMISP

misp = PyMISP(MISP_URL, MISP_KEY)

def check_ioc(indicator: str) -> list:
    return misp.search(value=indicator, pythonify=True)
```

### 7. Implement Config Backup Schedule
```python
# src/jobs/backup.py
from apscheduler.schedulers.asyncio import AsyncIOScheduler

scheduler = AsyncIOScheduler()

@scheduler.scheduled_job('cron', hour=2)  # Daily at 2 AM
async def backup_all_devices():
    for device in inventory.get_all():
        config = await get_running_config(device)
        await store_backup(device.name, config)
```

---

## Medium-term (Month 2)

### 8. LatentMAS Integration
Replace text-based inter-agent messaging with latent representations for 4× speed improvement.

**Architecture change:**
```
Current:  Agent A → JSON message → Agent B
Future:   Agent A → Latent vector → Agent B
```

**Implementation path:**
1. Add embedding layer to agent outputs
2. Train projection heads for agent-specific latents
3. Replace MessageBus with LatentBus
4. Benchmark against text baseline

### 9. Edge Deployment (FunctionGemma)
Deploy compact models on network sensors.

```python
# src/edge/detector.py
from transformers import AutoModelForCausalLM

model = AutoModelForCausalLM.from_pretrained(
    "google/functiongemma-2b",
    device_map="auto",
    torch_dtype=torch.float16
)

def detect_anomaly(syslog: str) -> dict:
    # Local inference on sensor
    return model.generate(format_prompt(syslog))
```

### 10. Multi-Tier SOC Workflow
Implement Mixture-of-Agents for tiered analysis.

```
Tier 1 (Edge):     Fast triage, known patterns
Tier 2 (Local):    Correlation, context enrichment  
Tier 3 (Cloud):    Deep analysis, novel threats
```

---

## Long-term (Quarter 2+)

### 11. AI-vs-AI Threat Hunting
Deploy adversarial agents to test defenses.

```python
# src/agents/red_team_agent.py
class RedTeamAgent(BaseAgent):
    """Simulates attacker TTPs to test blue team detection"""
    
    async def simulate_lateral_movement(self, target: str):
        # Generate realistic attack patterns
        pass
    
    async def test_detection_coverage(self, technique: str):
        # Map to MITRE ATT&CK
        pass
```

### 12. Compliance Automation Engine
Auto-generate audit evidence.

```python
# src/compliance/evidence.py
async def generate_audit_package(framework: str, devices: list) -> Path:
    evidence = {
        "scan_results": await run_compliance_scan(devices, framework),
        "remediation_log": await get_remediation_history(devices),
        "exception_requests": await get_exceptions(framework),
        "attestations": await collect_attestations()
    }
    return package_evidence(evidence, format="pdf")
```

### 13. Self-Evolving Agents
Implement agents that improve post-deployment.

```python
# src/learning/feedback.py
class AgentLearner:
    async def collect_feedback(self, session_id: str, rating: int):
        # Store human feedback
        pass
    
    async def fine_tune_from_feedback(self):
        # Periodic model updates
        pass
    
    async def update_tool_selection_policy(self):
        # Learn which tools work best for which queries
        pass
```

---

## Technical Debt & Improvements

### Code Quality
- [ ] Add type hints to all functions
- [ ] Implement proper async context managers for device connections
- [ ] Add connection pooling for high-throughput scenarios
- [ ] Implement circuit breakers for external API calls

### Testing
- [ ] Add integration tests with real devices (or containerlab)
- [ ] Load testing for concurrent agent requests
- [ ] Chaos testing (network partitions, device failures)
- [ ] Compliance rule validation tests

### Security
- [ ] Implement proper secret rotation
- [ ] Add mTLS for agent-to-agent communication
- [ ] Audit credential access patterns
- [ ] Add rate limiting to API endpoints

### Performance
- [ ] Profile agent execution paths
- [ ] Implement result caching for repeated queries
- [ ] Add async batch processing for bulk operations
- [ ] Optimize config diff for large files

---

## Integration Checklist

| System | Status | Priority | Notes |
|--------|--------|----------|-------|
| Anthropic API | ⬜ | P0 | Required for agent reasoning |
| Netmiko/NAPALM | ⬜ | P0 | Device communication |
| Containerlab | ⬜ | P0 | Testing environment |
| Redis | ⬜ | P1 | Session/message storage |
| Prometheus | ⬜ | P1 | Metrics collection |
| Grafana | ⬜ | P2 | Dashboards |
| Splunk | ⬜ | P1 | SIEM integration |
| CrowdStrike | ⬜ | P2 | Endpoint correlation |
| MISP | ⬜ | P2 | Threat intelligence |
| PagerDuty | ⬜ | P2 | Alerting |
| Slack | ⬜ | P3 | Notifications |

---

## Resources

- [MCP Specification](https://modelcontextprotocol.io/)
- [Containerlab Docs](https://containerlab.dev/)
- [Netmiko Docs](https://github.com/ktbyers/netmiko)
- [NAPALM Docs](https://napalm.readthedocs.io/)
- [CIS Benchmarks](https://www.cisecurity.org/cis-benchmarks)
- [DISA STIGs](https://public.cyber.mil/stigs/)

---

## Contact

For questions about this implementation or vExpertAI integration:
- GitHub Issues on this repo
- NVIDIA Inception program resources
