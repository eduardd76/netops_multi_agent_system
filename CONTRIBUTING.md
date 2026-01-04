# Contributing to Network Multi-Agent System

## Development Setup

```bash
# Clone the repo
git clone https://github.com/eduardd76/netops_multi_agent_system.git
cd netops_multi_agent_system

# Create virtual environment
python -m venv venv
source venv/bin/activate  # Linux/Mac
# or: venv\Scripts\activate  # Windows

# Install in development mode
pip install -e ".[dev]"

# Run tests
pytest tests/ -v
```

## Project Structure

```
src/
├── agents/           # Core agent implementations
├── api/              # FastAPI REST endpoints
├── mcp/              # Model Context Protocol server
├── llm/              # LLM provider integration
├── cli/              # Command-line interface
├── config/           # Configuration templates
├── events/           # Event-driven automation
├── inventory/        # Device inventory management
├── observability/    # Metrics and health checks
├── testing/          # Containerlab integration
├── integrations/     # Webhook notifications
├── audit/            # Audit logging
└── diff/             # Configuration diff engine
```

## Adding a New Agent

1. Create `src/agents/your_agent.py`
2. Inherit from `BaseAgent` in `src/agents/base.py`
3. Implement required methods: `execute()`, `get_tools()`
4. Register in orchestrator's agent registry
5. Add tests in `tests/test_agents.py`

## Adding a New Compliance Rule

Edit `src/agents/compliance_agent.py`:

```python
ComplianceRule(
    id="YOUR-001",
    framework="your_framework",
    severity="high",
    title="Rule Title",
    description="What this rule checks",
    check_commands=["show command"],
    check_pattern=r"regex_pattern",
    expected=True,
    remediation="config command to fix"
)
```

## Code Style

- Python 3.11+
- Type hints required
- Docstrings for public methods
- Black formatting (line length 100)
- isort for imports

## Pull Request Process

1. Fork the repository
2. Create a feature branch
3. Add tests for new functionality
4. Ensure all tests pass
5. Submit PR with clear description
