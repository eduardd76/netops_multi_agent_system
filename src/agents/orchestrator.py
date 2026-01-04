"""
Agent Orchestrator
Coordinates multi-agent workflows and manages agent communication
Supports both hierarchical and peer-to-peer coordination patterns
"""
from .base import BaseAgent, AgentRole, AgentContext, AgentMessage, Priority
from .topology_agent import TopologyAgent
from .compliance_agent import ComplianceAgent
from .troubleshoot_agent import TroubleshootingAgent
from .change_agent import ChangeAgent
from .interface_agent import InterfaceAgent
from dataclasses import dataclass
from enum import Enum
from typing import Optional, Callable
import asyncio
import uuid
import logging

logger = logging.getLogger(__name__)


class CoordinationPattern(Enum):
    SEQUENTIAL = "sequential"      # Agents run one after another
    PARALLEL = "parallel"          # Agents run simultaneously
    HIERARCHICAL = "hierarchical"  # Orchestrator delegates to sub-agents
    REACTIVE = "reactive"          # Agents respond to events


@dataclass
class Workflow:
    name: str
    description: str
    steps: list[dict]  # Each step: {agent, action, depends_on, parallel_with}
    pattern: CoordinationPattern


class AgentOrchestrator:
    """
    Central coordinator for the multi-agent network operations system.
    
    Responsibilities:
    - Agent lifecycle management
    - Workflow orchestration
    - Message routing
    - Context management
    - Human-in-the-loop coordination
    """
    
    def __init__(self, config: dict = None):
        self.config = config or {}
        self.agents: dict[AgentRole, BaseAgent] = {}
        self.message_bus: list[AgentMessage] = []
        self.active_contexts: dict[str, AgentContext] = {}
        self.workflows: dict[str, Workflow] = {}
        self.human_approval_callback: Optional[Callable] = None
        
        # Initialize agents
        self._initialize_agents()
        self._register_workflows()
    
    def _initialize_agents(self):
        """Initialize all specialized agents"""
        credentials = self.config.get("device_credentials", {})
        
        self.agents = {
            AgentRole.INTERFACE: InterfaceAgent(),
            AgentRole.TOPOLOGY: TopologyAgent(credentials),
            AgentRole.COMPLIANCE: ComplianceAgent(),
            AgentRole.TROUBLESHOOT: TroubleshootingAgent(),
            AgentRole.CHANGE: ChangeAgent(
                require_approval=self.config.get("require_change_approval", True)
            ),
        }
        
        logger.info(f"Initialized {len(self.agents)} agents")
    
    def _register_workflows(self):
        """Register predefined workflows"""
        self.workflows = {
            "full_audit": Workflow(
                name="Full Network Audit",
                description="Complete network discovery, compliance check, and health report",
                steps=[
                    {"agent": AgentRole.TOPOLOGY, "action": "discover", "depends_on": None},
                    {"agent": AgentRole.COMPLIANCE, "action": "check", "depends_on": "topology"},
                    {"agent": AgentRole.INTERFACE, "action": "report", "depends_on": "compliance"}
                ],
                pattern=CoordinationPattern.SEQUENTIAL
            ),
            "incident_response": Workflow(
                name="Incident Response",
                description="Rapid troubleshooting and remediation workflow",
                steps=[
                    {"agent": AgentRole.TROUBLESHOOT, "action": "diagnose", "depends_on": None},
                    {"agent": AgentRole.CHANGE, "action": "remediate", "depends_on": "troubleshoot", "requires_approval": True},
                    {"agent": AgentRole.TROUBLESHOOT, "action": "verify", "depends_on": "change"}
                ],
                pattern=CoordinationPattern.SEQUENTIAL
            ),
            "change_deployment": Workflow(
                name="Change Deployment",
                description="Safe change deployment with validation",
                steps=[
                    {"agent": AgentRole.TOPOLOGY, "action": "baseline", "parallel_with": "compliance_pre"},
                    {"agent": AgentRole.COMPLIANCE, "action": "pre_check", "id": "compliance_pre", "parallel_with": "baseline"},
                    {"agent": AgentRole.CHANGE, "action": "execute", "depends_on": ["baseline", "compliance_pre"], "requires_approval": True},
                    {"agent": AgentRole.COMPLIANCE, "action": "post_check", "depends_on": "change"},
                    {"agent": AgentRole.TOPOLOGY, "action": "verify", "depends_on": "compliance_post"}
                ],
                pattern=CoordinationPattern.HIERARCHICAL
            ),
            "health_check": Workflow(
                name="Network Health Check",
                description="Quick health assessment of network devices",
                steps=[
                    {"agent": AgentRole.TOPOLOGY, "action": "status", "parallel_with": "compliance"},
                    {"agent": AgentRole.COMPLIANCE, "action": "quick_check", "parallel_with": "topology"},
                    {"agent": AgentRole.INTERFACE, "action": "summarize", "depends_on": ["topology", "compliance"]}
                ],
                pattern=CoordinationPattern.PARALLEL
            )
        }
    
    async def process_request(self, user_input: str, devices: list[str] = None) -> dict:
        """
        Main entry point for processing user requests.
        Routes through interface agent for intent parsing, then orchestrates appropriate workflow.
        """
        # Create session context
        session_id = str(uuid.uuid4())[:8]
        context = AgentContext(
            session_id=session_id,
            user_intent=user_input,
            devices=devices or []
        )
        self.active_contexts[session_id] = context
        
        try:
            # Step 1: Interface agent parses intent
            interface_agent = self.agents[AgentRole.INTERFACE]
            context = await interface_agent.process(context)
            
            # Extract parsed intent
            intent_finding = next(
                (f for f in context.findings if f.get("action", "").startswith("route_to")),
                None
            )
            
            if intent_finding:
                intent = intent_finding.get("intent", {})
                action = intent.get("action", "unknown")
                
                # Step 2: Route to appropriate workflow or agent
                if action == "discover":
                    context = await self._run_discovery_workflow(context)
                elif action == "troubleshoot":
                    context = await self._run_troubleshooting_workflow(context)
                elif action == "compliance":
                    context = await self._run_compliance_workflow(context)
                elif action == "change":
                    context = await self._run_change_workflow(context)
                elif action == "report":
                    context = await self._run_report_workflow(context)
                else:
                    # Default: run through all relevant agents
                    context = await self._run_general_workflow(context)
            
            # Step 3: Generate final response through interface agent
            context = await interface_agent.process(context)
            
            # Collect results
            return {
                "session_id": session_id,
                "status": "completed",
                "findings": context.findings,
                "actions_taken": context.actions_taken,
                "errors": context.errors
            }
            
        except Exception as e:
            logger.error(f"Error processing request: {e}")
            context.errors.append(str(e))
            return {
                "session_id": session_id,
                "status": "error",
                "error": str(e),
                "findings": context.findings
            }
    
    async def run_workflow(self, workflow_name: str, context: AgentContext) -> AgentContext:
        """Execute a predefined workflow"""
        if workflow_name not in self.workflows:
            context.errors.append(f"Unknown workflow: {workflow_name}")
            return context
        
        workflow = self.workflows[workflow_name]
        logger.info(f"Starting workflow: {workflow.name}")
        
        completed_steps = {}
        
        for step in workflow.steps:
            # Check dependencies
            depends_on = step.get("depends_on")
            if depends_on:
                if isinstance(depends_on, str):
                    depends_on = [depends_on]
                for dep in depends_on:
                    if dep not in completed_steps:
                        context.errors.append(f"Dependency not met: {dep}")
                        return context
            
            # Check for human approval requirement
            if step.get("requires_approval"):
                approved = await self._request_human_approval(step, context)
                if not approved:
                    context.findings.append({
                        "agent": "orchestrator",
                        "action": "workflow_paused",
                        "reason": "Awaiting human approval",
                        "step": step
                    })
                    return context
            
            # Execute step
            agent = self.agents.get(step["agent"])
            if agent:
                context.user_intent = step.get("action", context.user_intent)
                context = await agent.process(context)
                completed_steps[step.get("id", step["action"])] = True
                
                # Process inter-agent messages
                await self._route_messages()
        
        logger.info(f"Workflow {workflow.name} completed")
        return context
    
    async def _run_discovery_workflow(self, context: AgentContext) -> AgentContext:
        """Run network discovery workflow"""
        topology_agent = self.agents[AgentRole.TOPOLOGY]
        context.user_intent = "discover network topology"
        return await topology_agent.process(context)
    
    async def _run_troubleshooting_workflow(self, context: AgentContext) -> AgentContext:
        """Run troubleshooting workflow"""
        # First: Topology check
        topology_agent = self.agents[AgentRole.TOPOLOGY]
        context = await topology_agent.process(context)
        
        # Second: Diagnostic workflow
        troubleshoot_agent = self.agents[AgentRole.TROUBLESHOOT]
        context = await troubleshoot_agent.process(context)
        
        # Route messages (e.g., remediation recommendations)
        await self._route_messages()
        
        # Third: If remediation recommended, prepare change request
        change_agent = self.agents[AgentRole.CHANGE]
        context = await change_agent.process(context)
        
        return context
    
    async def _run_compliance_workflow(self, context: AgentContext) -> AgentContext:
        """Run compliance check workflow"""
        # Get device inventory if not provided
        if not context.devices:
            topology_agent = self.agents[AgentRole.TOPOLOGY]
            context.user_intent = "get device inventory"
            context = await topology_agent.process(context)
            
            # Extract devices from topology
            for finding in context.findings:
                if "devices" in finding.get("result", {}):
                    context.devices = finding["result"]["devices"]
                    break
        
        # Run compliance checks
        compliance_agent = self.agents[AgentRole.COMPLIANCE]
        context.user_intent = "check compliance"
        context = await compliance_agent.process(context)
        
        return context
    
    async def _run_change_workflow(self, context: AgentContext) -> AgentContext:
        """Run change management workflow"""
        change_agent = self.agents[AgentRole.CHANGE]
        
        # Pre-change compliance check
        compliance_agent = self.agents[AgentRole.COMPLIANCE]
        context.user_intent = "pre-change compliance check"
        context = await compliance_agent.process(context)
        
        # Create and execute change
        context.user_intent = "create and execute change"
        context = await change_agent.process(context)
        
        return context
    
    async def _run_report_workflow(self, context: AgentContext) -> AgentContext:
        """Generate network report"""
        # Gather data from multiple agents in parallel
        tasks = [
            self.agents[AgentRole.TOPOLOGY].process(AgentContext(
                session_id=context.session_id,
                user_intent="get topology status",
                devices=context.devices
            )),
            self.agents[AgentRole.COMPLIANCE].process(AgentContext(
                session_id=context.session_id,
                user_intent="compliance report",
                devices=context.devices
            ))
        ]
        
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Merge findings
        for result in results:
            if isinstance(result, AgentContext):
                context.findings.extend(result.findings)
            elif isinstance(result, Exception):
                context.errors.append(str(result))
        
        return context
    
    async def _run_general_workflow(self, context: AgentContext) -> AgentContext:
        """General-purpose workflow when intent is unclear"""
        # Run through relevant agents based on context
        for role in [AgentRole.TOPOLOGY, AgentRole.TROUBLESHOOT]:
            agent = self.agents[role]
            context = await agent.process(context)
            await self._route_messages()
        
        return context
    
    async def _route_messages(self):
        """Route messages between agents"""
        # Collect all pending messages
        all_messages = []
        for agent in self.agents.values():
            messages = agent.receive_messages()
            all_messages.extend(messages)
        
        # Deliver to recipients
        for msg in all_messages:
            if msg.recipient:
                recipient = self.agents.get(msg.recipient)
                if recipient:
                    recipient.message_queue.append(msg)
            else:
                # Broadcast to all agents
                for agent in self.agents.values():
                    if agent.role != msg.sender:
                        agent.message_queue.append(msg)
    
    async def _request_human_approval(self, step: dict, context: AgentContext) -> bool:
        """Request human approval for sensitive operations"""
        if self.human_approval_callback:
            return await self.human_approval_callback(step, context)
        
        # Default: Log and auto-approve in non-production
        logger.warning(f"Human approval requested for: {step}")
        if self.config.get("environment") == "production":
            return False  # Block in production without approval callback
        return True  # Auto-approve in dev/test
    
    def set_approval_callback(self, callback: Callable):
        """Set callback for human-in-the-loop approvals"""
        self.human_approval_callback = callback
    
    def get_agent(self, role: AgentRole) -> Optional[BaseAgent]:
        """Get agent by role"""
        return self.agents.get(role)
    
    def get_context(self, session_id: str) -> Optional[AgentContext]:
        """Get context by session ID"""
        return self.active_contexts.get(session_id)


# Convenience function for quick usage
async def process_network_request(
    request: str,
    devices: list[str] = None,
    config: dict = None
) -> dict:
    """
    Quick helper to process a network operations request.
    
    Example:
        result = await process_network_request(
            "Check compliance on core switches",
            devices=["core-sw-01", "core-sw-02"]
        )
    """
    orchestrator = AgentOrchestrator(config or {})
    return await orchestrator.process_request(request, devices)
