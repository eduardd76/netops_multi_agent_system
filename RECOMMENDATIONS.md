# Implementation Recommendations

This document outlines the recommended next steps to take this from a functional prototype to a production system.

## Phase 1: Core Connectivity (Week 1-2)

### 1.1 Wire Up Real Device Drivers

Replace mock implementations with actual device connections:

```python
# src/agents/base.py - Update DeviceConnection class
# Add Netmiko/NAPALM for real device communication

pip install netmiko napalm

# Example integration:
from netmiko import ConnectHandler

async def execute_command(self, device: str, command: str) -> str:
    device_info = self.inventory.get_device(device)
    connection = ConnectHandler(
        device_type=device_info.platform,
        host=device_info.ip,
        username=creds.username,
        password=creds.password
    )
    output = connection.send_command(command)
    connection.disconnect()
    return output
```

### 1.2 Connect LLM Provider

```python
# Set environment variable
export ANTHROPIC_API_KEY=your_key_here

# Or in config/config.yml
llm:
  provider: anthropic
  model: claude-sonnet-4-20250514
```

### 1.3 Set Up Redis

```bash
# Docker
docker run -d --name redis -p 6379:6379 redis:alpine

# Or install locally
sudo apt install redis-server
```

## Phase 2: Production Hardening (Week 3-4)

### 2.1 Credential Management

Option A: HashiCorp Vault integration
```python
# Add to src/inventory/credentials.py
import hvac

client = hvac.Client(url='https://vault.example.com:8200')
secret = client.secrets.kv.read_secret_version(path='network/devices/core-sw-01')
```

Option B: AWS Secrets Manager
```python
import boto3

client = boto3.client('secretsmanager')
secret = client.get_secret_value(SecretId='network/core-sw-01')
```

### 2.2 Enable TLS for API

```python
# Update docker-compose.yml or run with:
uvicorn src.api.main:app --ssl-keyfile=key.pem --ssl-certfile=cert.pem
```

### 2.3 Add Authentication

```python
# src/api/main.py - Add OAuth2 or API key auth
from fastapi.security import OAuth2PasswordBearer, APIKeyHeader

api_key_header = APIKeyHeader(name="X-API-Key")

@app.middleware("http")
async def verify_api_key(request: Request, call_next):
    api_key = request.headers.get("X-API-Key")
    if not verify_key(api_key):
        return JSONResponse(status_code=401, content={"error": "Invalid API key"})
    return await call_next(request)
```

## Phase 3: Enterprise Integration (Week 5-6)

### 3.1 SIEM Integration

Connect to Splunk:
```python
# src/integrations/splunk.py
import splunklib.client as client

conn = client.connect(host="splunk.example.com", port=8089, token="...")

# Forward events
def send_to_splunk(event: dict):
    index = conn.indexes["network_events"]
    index.submit(json.dumps(event), sourcetype="network_agent")
```

### 3.2 ITSM Integration

ServiceNow integration for change tickets:
```python
# src/integrations/servicenow.py
import requests

def create_change_request(change: ChangeRequest) -> str:
    response = requests.post(
        f"{SNOW_INSTANCE}/api/now/table/change_request",
        auth=(user, password),
        json={
            "short_description": change.title,
            "description": change.description,
            "assignment_group": "Network Operations"
        }
    )
    return response.json()["result"]["number"]
```

### 3.3 Network Source of Truth

Integrate with NetBox:
```python
# src/inventory/netbox.py
import pynetbox

nb = pynetbox.api("https://netbox.example.com", token="...")

def sync_inventory():
    devices = nb.dcim.devices.all()
    for device in devices:
        inventory.add_device(Device(
            name=device.name,
            ip=str(device.primary_ip4.address).split('/')[0],
            platform=map_platform(device.platform),
            site=device.site.name
        ))
```

## Phase 4: Advanced Features (Week 7-8)

### 4.1 LatentMAS Integration

When ready for latent-space agent communication:

```python
# src/agents/latent_bus.py
class LatentMessageBus:
    """Replace text-based inter-agent messaging with latent representations"""
    
    def __init__(self, encoder_model: str):
        self.encoder = load_encoder(encoder_model)
    
    async def send(self, from_agent: str, to_agent: str, content: Any):
        # Encode to latent space instead of text
        latent = self.encoder.encode(content)
        await self.deliver(to_agent, latent)
```

### 4.2 Edge Deployment

For air-gapped or latency-sensitive environments:

```python
# Deploy FunctionGemma or similar compact model
# src/llm/edge_provider.py
class EdgeLLMProvider:
    def __init__(self):
        self.model = load_model("function-gemma-270m")
    
    async def generate(self, prompt: str) -> str:
        # Local inference, no API calls
        return self.model.generate(prompt)
```

### 4.3 Multi-Tier SOC Architecture

```
┌─────────────────────────────────────────────────┐
│                   Tier 3 (Cloud)                │
│  Complex analysis, correlation, threat hunting  │
│  Model: Claude Opus / GPT-4                     │
└─────────────────────────────────────────────────┘
                        ▲
                        │
┌─────────────────────────────────────────────────┐
│                   Tier 2 (On-Prem)              │
│  Compliance checks, change management           │
│  Model: Claude Sonnet / Llama 70B               │
└─────────────────────────────────────────────────┘
                        ▲
                        │
┌─────────────────────────────────────────────────┐
│                   Tier 1 (Edge)                 │
│  Real-time alerting, quick diagnostics          │
│  Model: FunctionGemma / Phi-3                   │
└─────────────────────────────────────────────────┘
```

## Testing Strategy

### Unit Tests
```bash
pytest tests/test_agents.py -v
```

### Integration Tests with Containerlab
```bash
# Deploy test topology
containerlab deploy -t labs/test-lab.clab.yml

# Run integration tests
pytest tests/test_integration.py --lab-topology=labs/test-lab.clab.yml
```

### Load Testing
```bash
# Use locust for API load testing
pip install locust
locust -f tests/load_test.py --host=http://localhost:8000
```

## Monitoring Checklist

- [ ] Prometheus scraping `/metrics` endpoint
- [ ] Grafana dashboard imported
- [ ] Alert rules configured for:
  - [ ] High error rate (>1%)
  - [ ] Slow requests (p95 > 30s)
  - [ ] Low compliance scores (<70%)
  - [ ] Device connectivity failures
- [ ] Audit logs rotating properly
- [ ] Webhook notifications tested

## Security Checklist

- [ ] API authentication enabled
- [ ] TLS/HTTPS configured
- [ ] Credentials in vault (not files)
- [ ] Audit logging enabled
- [ ] Network segmentation (agents can only reach managed devices)
- [ ] Rate limiting on API endpoints
- [ ] Input validation on all user inputs
- [ ] Secrets not in git history

## Performance Tuning

```yaml
# config/config.yml optimizations
agents:
  orchestrator:
    max_concurrent_requests: 20  # Increase for higher throughput
    
device:
  connection_pool_size: 50  # More concurrent device connections
  default_timeout: 15  # Reduce for faster failure detection

redis:
  max_connections: 100
```

## Support

- GitHub Issues: https://github.com/eduardd76/netops_multi_agent_system/issues
- vExpertAI: [your contact info]
