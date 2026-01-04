"""
Human Interface Agent
Translates natural language to structured tasks and explains technical findings
Acts as the primary interface between network engineers and the agent system
"""
from .base import BaseAgent, AgentRole, AgentContext, ToolDefinition, AgentMessage, Priority
from dataclasses import dataclass
from typing import Optional
import re


@dataclass
class ParsedIntent:
    action: str  # discover, troubleshoot, check_compliance, change, report
    targets: list[str]  # devices, networks, services
    constraints: dict  # time ranges, severity filters, etc.
    urgency: Priority
    clarifications_needed: list[str]


class InterfaceAgent(BaseAgent):
    """
    Responsible for:
    - Natural language understanding
    - Intent extraction and routing
    - Technical explanation generation
    - Report formatting
    - Conversation management
    """
    
    def __init__(self):
        tools = [
            ToolDefinition(
                name="parse_intent",
                description="Parse natural language request into structured intent",
                parameters={
                    "type": "object",
                    "properties": {
                        "user_input": {"type": "string"}
                    },
                    "required": ["user_input"]
                },
                handler=self._parse_intent
            ),
            ToolDefinition(
                name="explain_finding",
                description="Generate human-readable explanation of technical findings",
                parameters={
                    "type": "object",
                    "properties": {
                        "finding": {"type": "object"},
                        "audience": {"type": "string", "enum": ["technical", "management", "executive"]}
                    },
                    "required": ["finding"]
                },
                handler=self._explain_finding
            ),
            ToolDefinition(
                name="generate_summary",
                description="Generate summary of agent activities and findings",
                parameters={
                    "type": "object",
                    "properties": {
                        "context": {"type": "object"},
                        "format": {"type": "string", "enum": ["brief", "detailed", "executive"]}
                    },
                    "required": ["context"]
                },
                handler=self._generate_summary
            ),
            ToolDefinition(
                name="suggest_next_actions",
                description="Suggest follow-up actions based on current state",
                parameters={
                    "type": "object",
                    "properties": {
                        "context": {"type": "object"}
                    },
                    "required": ["context"]
                },
                handler=self._suggest_next_actions
            ),
            ToolDefinition(
                name="format_report",
                description="Format findings into structured report",
                parameters={
                    "type": "object",
                    "properties": {
                        "findings": {"type": "array"},
                        "report_type": {"type": "string", "enum": ["incident", "compliance", "change", "health"]}
                    },
                    "required": ["findings", "report_type"]
                },
                handler=self._format_report
            )
        ]
        super().__init__(AgentRole.INTERFACE, tools)
        
        # Intent patterns for classification
        self.intent_patterns = {
            "discover": [
                r"discover", r"scan", r"find.*device", r"inventory",
                r"what.*network", r"show.*topology"
            ],
            "troubleshoot": [
                r"troubleshoot", r"diagnose", r"why.*not", r"can't.*reach",
                r"slow", r"latency", r"down", r"not working", r"issue",
                r"problem", r"debug"
            ],
            "compliance": [
                r"compliance", r"audit", r"security.*check", r"cis",
                r"stig", r"policy", r"standard", r"benchmark"
            ],
            "change": [
                r"change", r"configure", r"update", r"modify", r"add",
                r"remove", r"enable", r"disable", r"deploy"
            ],
            "report": [
                r"report", r"summary", r"status", r"overview", r"health"
            ]
        }
    
    def get_system_prompt(self) -> str:
        return """You are a Network Interface Agent that bridges human network engineers 
with AI-powered network operations.

Your responsibilities:
1. Understand natural language requests about network operations
2. Translate requests into structured tasks for specialized agents
3. Explain technical findings in appropriate terms
4. Manage conversation flow and gather clarifications

Communication guidelines:
- Match technical depth to the audience
- Lead with impact/action items
- Use concrete examples
- Acknowledge uncertainty appropriately
- Suggest next steps proactively

When parsing requests:
- Extract specific devices, IPs, interfaces mentioned
- Identify urgency/priority indicators
- Note any time constraints or scope limits
- Ask clarifying questions when ambiguous

When explaining findings:
- Technical audience: Include CLI commands, counters, protocol details
- Management: Focus on impact, risk, timeline
- Executive: Business impact, cost, strategic implications"""
    
    async def process(self, context: AgentContext) -> AgentContext:
        """Process user request and coordinate response"""
        # Parse the user's intent
        intent = await self._parse_intent(context.user_intent)
        
        # Check for critical alerts from other agents
        messages = self.receive_messages()
        for msg in messages:
            if msg.priority == Priority.CRITICAL:
                # Critical alerts get immediate attention
                alert_explanation = await self._explain_finding(
                    finding=msg.payload,
                    audience="technical"
                )
                context.findings.insert(0, {
                    "agent": self.role.value,
                    "action": "critical_alert",
                    "source_agent": msg.sender.value,
                    "explanation": alert_explanation
                })
        
        # Route to appropriate agents based on intent
        if intent["action"] in ["discover", "inventory"]:
            context.findings.append({
                "agent": self.role.value,
                "action": "route_to_topology",
                "intent": intent
            })
            # In full system: Send message to topology agent
            
        elif intent["action"] == "troubleshoot":
            context.findings.append({
                "agent": self.role.value,
                "action": "route_to_troubleshoot",
                "intent": intent
            })
            
        elif intent["action"] == "compliance":
            context.findings.append({
                "agent": self.role.value,
                "action": "route_to_compliance",
                "intent": intent
            })
            
        elif intent["action"] == "change":
            context.findings.append({
                "agent": self.role.value,
                "action": "route_to_change",
                "intent": intent
            })
        
        # Generate summary if we have findings from other agents
        other_findings = [f for f in context.findings if f.get("agent") != self.role.value]
        if other_findings:
            summary = await self._generate_summary(
                context={"findings": other_findings},
                format="detailed"
            )
            context.findings.append({
                "agent": self.role.value,
                "action": "summary",
                "result": summary
            })
            
            # Suggest next actions
            suggestions = await self._suggest_next_actions(
                context={"findings": other_findings}
            )
            context.findings.append({
                "agent": self.role.value,
                "action": "suggestions",
                "result": suggestions
            })
        
        return context
    
    # Tool implementations
    async def _parse_intent(self, user_input: str) -> dict:
        """Parse natural language into structured intent"""
        user_lower = user_input.lower()
        
        # Determine action type
        action = "unknown"
        for intent_type, patterns in self.intent_patterns.items():
            for pattern in patterns:
                if re.search(pattern, user_lower):
                    action = intent_type
                    break
            if action != "unknown":
                break
        
        # Extract device/network targets
        targets = []
        
        # IP addresses
        ip_pattern = r'\b(?:\d{1,3}\.){3}\d{1,3}(?:/\d{1,2})?\b'
        targets.extend(re.findall(ip_pattern, user_input))
        
        # Hostnames (common patterns)
        hostname_pattern = r'\b(?:sw|rtr|fw|core|access|dist|edge)[-_]?\w+[-_]?\d*\b'
        targets.extend(re.findall(hostname_pattern, user_lower))
        
        # Interface references
        interface_pattern = r'\b(?:Gi|Te|Eth|Po|Vlan)\d+(?:/\d+)*(?:/\d+)?\b'
        targets.extend(re.findall(interface_pattern, user_input, re.IGNORECASE))
        
        # Determine urgency
        if any(word in user_lower for word in ["urgent", "critical", "emergency", "down", "outage"]):
            urgency = Priority.CRITICAL
        elif any(word in user_lower for word in ["important", "asap", "soon"]):
            urgency = Priority.HIGH
        else:
            urgency = Priority.MEDIUM
        
        # Extract constraints
        constraints = {}
        
        # Time references
        if "last hour" in user_lower:
            constraints["time_range"] = "1h"
        elif "last day" in user_lower or "24 hour" in user_lower:
            constraints["time_range"] = "24h"
        elif "last week" in user_lower:
            constraints["time_range"] = "7d"
        
        # Severity filters
        if "critical" in user_lower:
            constraints["severity"] = "critical"
        elif "error" in user_lower:
            constraints["severity"] = "errors"
        
        # Identify clarifications needed
        clarifications = []
        if not targets and action in ["troubleshoot", "compliance", "change"]:
            clarifications.append("Which device(s) should I focus on?")
        if action == "change" and "what" not in user_lower:
            clarifications.append("What specific change would you like to make?")
        
        return {
            "action": action,
            "targets": list(set(targets)),  # Dedupe
            "constraints": constraints,
            "urgency": urgency.value,
            "clarifications_needed": clarifications,
            "original_input": user_input
        }
    
    async def _explain_finding(
        self, 
        finding: dict, 
        audience: str = "technical"
    ) -> dict:
        """Generate human-readable explanation"""
        explanation = {
            "audience": audience,
            "finding_type": finding.get("action", "unknown")
        }
        
        if audience == "technical":
            # Detailed technical explanation
            explanation["summary"] = self._format_technical(finding)
            explanation["details"] = finding
            explanation["commands_to_verify"] = self._suggest_verification_commands(finding)
            
        elif audience == "management":
            # Impact-focused explanation
            explanation["summary"] = self._format_management(finding)
            explanation["impact"] = self._assess_impact(finding)
            explanation["timeline"] = self._estimate_timeline(finding)
            
        else:  # executive
            # Business impact summary
            explanation["summary"] = self._format_executive(finding)
            explanation["business_impact"] = self._assess_business_impact(finding)
            explanation["recommendation"] = self._format_recommendation(finding)
        
        return explanation
    
    async def _generate_summary(
        self, 
        context: dict, 
        format: str = "brief"
    ) -> dict:
        """Generate summary of activities"""
        findings = context.get("findings", [])
        
        # Categorize findings
        by_agent = {}
        for f in findings:
            agent = f.get("agent", "unknown")
            if agent not in by_agent:
                by_agent[agent] = []
            by_agent[agent].append(f)
        
        # Build summary
        summary = {
            "format": format,
            "total_findings": len(findings),
            "agents_involved": list(by_agent.keys()),
            "highlights": []
        }
        
        # Extract key highlights
        for agent, agent_findings in by_agent.items():
            for f in agent_findings:
                result = f.get("result", {})
                
                # Compliance findings
                if "violations" in result:
                    violation_count = len(result["violations"])
                    if violation_count > 0:
                        summary["highlights"].append({
                            "type": "compliance",
                            "message": f"Found {violation_count} compliance violations",
                            "severity": "high" if any(v["severity"] == "critical" for v in result["violations"]) else "medium"
                        })
                
                # Troubleshooting findings
                if "root_cause" in result:
                    summary["highlights"].append({
                        "type": "diagnostic",
                        "message": f"Root cause identified: {result['root_cause'].get('description', 'Unknown')}",
                        "confidence": result['root_cause'].get('confidence', 0)
                    })
                
                # Change findings
                if "change_id" in result:
                    summary["highlights"].append({
                        "type": "change",
                        "message": f"Change request {result['change_id']} - {result.get('status', 'unknown')}",
                        "status": result.get("status")
                    })
        
        if format == "detailed":
            summary["by_agent"] = by_agent
        
        return summary
    
    async def _suggest_next_actions(self, context: dict) -> dict:
        """Suggest follow-up actions"""
        findings = context.get("findings", [])
        suggestions = []
        
        for f in findings:
            result = f.get("result", {})
            
            # Compliance violations -> remediation
            if "violations" in result and result["violations"]:
                suggestions.append({
                    "action": "Generate remediation commands",
                    "reason": f"{len(result['violations'])} compliance violations found",
                    "command": "generate remediation for the compliance violations"
                })
            
            # Diagnostic root cause -> change request
            if "root_cause" in result:
                rc = result["root_cause"]
                if rc.get("confidence", 0) > 0.7 and rc.get("remediation"):
                    suggestions.append({
                        "action": "Create change request for remediation",
                        "reason": f"High confidence root cause: {rc['description']}",
                        "command": "create change request to implement the recommended fix"
                    })
            
            # Successful change -> verify
            if result.get("status") == "executed":
                suggestions.append({
                    "action": "Run post-change verification",
                    "reason": "Ensure change was applied correctly",
                    "command": "verify the change was successful"
                })
        
        # Always suggest health check if no issues found
        if not suggestions:
            suggestions.append({
                "action": "Run network health check",
                "reason": "Proactive monitoring",
                "command": "run a health check on the network"
            })
        
        return {
            "suggestions": suggestions[:5],  # Top 5 suggestions
            "context_based": True
        }
    
    async def _format_report(
        self, 
        findings: list, 
        report_type: str
    ) -> dict:
        """Format findings into structured report"""
        report = {
            "type": report_type,
            "generated_at": "2025-01-04T12:00:00Z",
            "sections": []
        }
        
        if report_type == "incident":
            report["sections"] = [
                {"name": "Executive Summary", "content": ""},
                {"name": "Timeline", "content": ""},
                {"name": "Impact Assessment", "content": ""},
                {"name": "Root Cause Analysis", "content": ""},
                {"name": "Resolution Steps", "content": ""},
                {"name": "Prevention Measures", "content": ""}
            ]
        elif report_type == "compliance":
            report["sections"] = [
                {"name": "Compliance Score", "content": ""},
                {"name": "Critical Findings", "content": ""},
                {"name": "High Priority Items", "content": ""},
                {"name": "Remediation Plan", "content": ""},
                {"name": "Timeline for Compliance", "content": ""}
            ]
        elif report_type == "change":
            report["sections"] = [
                {"name": "Change Summary", "content": ""},
                {"name": "Devices Affected", "content": ""},
                {"name": "Pre-Change State", "content": ""},
                {"name": "Changes Applied", "content": ""},
                {"name": "Verification Results", "content": ""}
            ]
        elif report_type == "health":
            report["sections"] = [
                {"name": "Network Health Score", "content": ""},
                {"name": "Device Status Summary", "content": ""},
                {"name": "Performance Metrics", "content": ""},
                {"name": "Alerts and Warnings", "content": ""},
                {"name": "Recommendations", "content": ""}
            ]
        
        return report
    
    # Helper methods for explanation formatting
    def _format_technical(self, finding: dict) -> str:
        result = finding.get("result", {})
        if "violations" in result:
            return f"Compliance scan completed: {result.get('passed', 0)} passed, {result.get('failed', 0)} failed"
        if "root_cause" in result:
            return f"Diagnostic complete: {result['root_cause'].get('description', 'Analysis pending')}"
        return str(result)
    
    def _format_management(self, finding: dict) -> str:
        result = finding.get("result", {})
        if "violations" in result:
            critical = len([v for v in result.get("violations", []) if v.get("severity") == "critical"])
            return f"Security compliance audit found {critical} critical issues requiring immediate attention"
        return "Analysis completed - see details"
    
    def _format_executive(self, finding: dict) -> str:
        result = finding.get("result", {})
        if "compliance_percentage" in result:
            return f"Network compliance at {result['compliance_percentage']}%"
        return "Network operations update available"
    
    def _suggest_verification_commands(self, finding: dict) -> list[str]:
        return [
            "show running-config | section <affected>",
            "show interfaces status",
            "show ip route",
            "show logging last 100"
        ]
    
    def _assess_impact(self, finding: dict) -> dict:
        return {
            "affected_users": "Estimated 50-100 users",
            "affected_services": ["Email", "File shares"],
            "business_impact": "Medium - workarounds available"
        }
    
    def _estimate_timeline(self, finding: dict) -> dict:
        return {
            "diagnosis": "Completed",
            "remediation": "1-2 hours",
            "verification": "30 minutes",
            "total": "2-3 hours"
        }
    
    def _assess_business_impact(self, finding: dict) -> str:
        return "Moderate impact on productivity; no revenue-affecting services impacted"
    
    def _format_recommendation(self, finding: dict) -> str:
        return "Approve remediation plan and schedule maintenance window"
