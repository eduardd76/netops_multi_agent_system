"""
Base Agent Class for Network Operations
Provides common functionality for all specialized agents
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable
from enum import Enum
import json
import logging

logger = logging.getLogger(__name__)


class AgentRole(Enum):
    TOPOLOGY = "topology"
    COMPLIANCE = "compliance"
    TROUBLESHOOT = "troubleshoot"
    CHANGE = "change"
    INTERFACE = "interface"
    ORCHESTRATOR = "orchestrator"


class Priority(Enum):
    CRITICAL = 1  # P1 - Outage, security breach
    HIGH = 2      # P2 - Degraded service
    MEDIUM = 3    # P3 - Non-urgent issues
    LOW = 4       # P4 - Informational


@dataclass
class AgentMessage:
    """Message format for inter-agent communication"""
    sender: AgentRole
    recipient: AgentRole | None  # None = broadcast
    action: str
    payload: dict
    priority: Priority = Priority.MEDIUM
    correlation_id: str = ""
    requires_response: bool = False


@dataclass
class AgentContext:
    """Shared context passed between agents"""
    session_id: str
    user_intent: str
    devices: list[str] = field(default_factory=list)
    findings: list[dict] = field(default_factory=list)
    actions_taken: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


@dataclass
class ToolDefinition:
    """Tool that an agent can use"""
    name: str
    description: str
    parameters: dict
    handler: Callable
    requires_approval: bool = False


class BaseAgent(ABC):
    """Abstract base class for all network operations agents"""
    
    def __init__(self, role: AgentRole, tools: list[ToolDefinition] = None):
        self.role = role
        self.tools = {t.name: t for t in (tools or [])}
        self.message_queue: list[AgentMessage] = []
        self.logger = logging.getLogger(f"agent.{role.value}")
    
    @abstractmethod
    async def process(self, context: AgentContext) -> AgentContext:
        """Main processing logic - must be implemented by each agent"""
        pass
    
    @abstractmethod
    def get_system_prompt(self) -> str:
        """Return the agent's system prompt for LLM calls"""
        pass
    
    def get_tools_schema(self) -> list[dict]:
        """Return OpenAI-compatible tool schemas"""
        return [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.parameters
                }
            }
            for tool in self.tools.values()
        ]
    
    async def execute_tool(self, name: str, arguments: dict) -> dict:
        """Execute a tool by name with given arguments"""
        if name not in self.tools:
            return {"error": f"Unknown tool: {name}"}
        
        tool = self.tools[name]
        if tool.requires_approval:
            self.logger.info(f"Tool {name} requires approval")
            # In production: await human approval
        
        try:
            result = await tool.handler(**arguments)
            return {"success": True, "result": result}
        except Exception as e:
            self.logger.error(f"Tool {name} failed: {e}")
            return {"error": str(e)}
    
    def send_message(self, msg: AgentMessage):
        """Send message to message bus (simplified - direct queue)"""
        self.message_queue.append(msg)
    
    def receive_messages(self, role_filter: AgentRole = None) -> list[AgentMessage]:
        """Receive messages from queue"""
        if role_filter:
            msgs = [m for m in self.message_queue if m.sender == role_filter]
        else:
            msgs = self.message_queue.copy()
        self.message_queue.clear()
        return msgs
