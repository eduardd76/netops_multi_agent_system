"""
Compliance Agent
Validates network configurations against security standards and policies
Supports CIS, STIG, NIST, and custom organizational policies
"""
from .base import BaseAgent, AgentRole, AgentContext, ToolDefinition, AgentMessage, Priority
from dataclasses import dataclass
from enum import Enum
from typing import Optional


class ComplianceFramework(Enum):
    CIS = "cis"
    STIG = "stig"
    NIST = "nist"
    PCI_DSS = "pci-dss"
    CUSTOM = "custom"


class Severity(Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "informational"


@dataclass
class ComplianceRule:
    id: str
    framework: ComplianceFramework
    title: str
    description: str
    severity: Severity
    check_command: str  # Command to verify compliance
    remediation: str    # How to fix
    regex_pass: str     # Regex pattern that indicates compliance
    regex_fail: str     # Regex pattern that indicates violation


@dataclass
class ComplianceViolation:
    rule_id: str
    device: str
    severity: Severity
    finding: str
    evidence: str
    remediation: str
    auto_remediate: bool


# Common compliance rules for network devices
COMPLIANCE_RULES = [
    ComplianceRule(
        id="CIS-CISCO-1.1.1",
        framework=ComplianceFramework.CIS,
        title="Enable password encryption",
        description="Ensure service password-encryption is enabled",
        severity=Severity.HIGH,
        check_command="show running-config | include service password-encryption",
        remediation="service password-encryption",
        regex_pass=r"service password-encryption",
        regex_fail=r"^$"
    ),
    ComplianceRule(
        id="CIS-CISCO-1.1.2", 
        framework=ComplianceFramework.CIS,
        title="Enable secret for privileged mode",
        description="Ensure enable secret is configured (not enable password)",
        severity=Severity.CRITICAL,
        check_command="show running-config | include enable",
        remediation="enable secret <strong-password>",
        regex_pass=r"enable secret",
        regex_fail=r"enable password"
    ),
    ComplianceRule(
        id="CIS-CISCO-2.1.1",
        framework=ComplianceFramework.CIS,
        title="Disable unused services - CDP",
        description="CDP should be disabled on external-facing interfaces",
        severity=Severity.MEDIUM,
        check_command="show cdp interface",
        remediation="interface <int>\n no cdp enable",
        regex_pass=r"CDP is not enabled",
        regex_fail=r"CDP is enabled"
    ),
    ComplianceRule(
        id="STIG-NET-000100",
        framework=ComplianceFramework.STIG,
        title="SSH Protocol Version 2",
        description="Ensure only SSH version 2 is enabled",
        severity=Severity.HIGH,
        check_command="show ip ssh",
        remediation="ip ssh version 2",
        regex_pass=r"SSH.*version 2",
        regex_fail=r"SSH.*version 1"
    ),
    ComplianceRule(
        id="STIG-NET-000200",
        framework=ComplianceFramework.STIG,
        title="Authentication timeout",
        description="Set authentication timeout to 60 seconds or less",
        severity=Severity.MEDIUM,
        check_command="show running-config | include exec-timeout",
        remediation="line vty 0 15\n exec-timeout 5 0",
        regex_pass=r"exec-timeout [0-5] ",
        regex_fail=r"exec-timeout ([6-9]|[1-9]\d)"
    ),
    ComplianceRule(
        id="CUSTOM-SEC-001",
        framework=ComplianceFramework.CUSTOM,
        title="NTP Authentication",
        description="Ensure NTP authentication is enabled",
        severity=Severity.HIGH,
        check_command="show running-config | section ntp",
        remediation="ntp authenticate\nntp authentication-key 1 md5 <key>\nntp trusted-key 1",
        regex_pass=r"ntp authenticate",
        regex_fail=r"^(?!.*ntp authenticate)"
    ),
    ComplianceRule(
        id="PCI-NET-001",
        framework=ComplianceFramework.PCI_DSS,
        title="Disable Telnet",
        description="Telnet must be disabled - SSH only",
        severity=Severity.CRITICAL,
        check_command="show running-config | section line vty",
        remediation="line vty 0 15\n transport input ssh",
        regex_pass=r"transport input ssh$",
        regex_fail=r"transport input.*(telnet|all)"
    )
]


class ComplianceAgent(BaseAgent):
    """
    Responsible for:
    - Configuration compliance checking
    - Multi-framework support (CIS, STIG, NIST, PCI-DSS)
    - Automated remediation recommendations
    - Compliance reporting and trending
    """
    
    def __init__(self, custom_rules: list[ComplianceRule] = None):
        self.rules = {r.id: r for r in COMPLIANCE_RULES}
        if custom_rules:
            for rule in custom_rules:
                self.rules[rule.id] = rule
        
        tools = [
            ToolDefinition(
                name="check_device_compliance",
                description="Run all compliance checks against a device",
                parameters={
                    "type": "object",
                    "properties": {
                        "hostname": {"type": "string"},
                        "frameworks": {
                            "type": "array",
                            "items": {"type": "string", "enum": ["cis", "stig", "nist", "pci-dss", "custom"]},
                            "default": ["cis", "stig"]
                        }
                    },
                    "required": ["hostname"]
                },
                handler=self._check_device_compliance
            ),
            ToolDefinition(
                name="check_specific_rule",
                description="Check a specific compliance rule against a device",
                parameters={
                    "type": "object",
                    "properties": {
                        "hostname": {"type": "string"},
                        "rule_id": {"type": "string"}
                    },
                    "required": ["hostname", "rule_id"]
                },
                handler=self._check_specific_rule
            ),
            ToolDefinition(
                name="generate_remediation",
                description="Generate remediation commands for violations",
                parameters={
                    "type": "object",
                    "properties": {
                        "violations": {"type": "array", "items": {"type": "object"}}
                    },
                    "required": ["violations"]
                },
                handler=self._generate_remediation
            ),
            ToolDefinition(
                name="compliance_report",
                description="Generate compliance report for device or network",
                parameters={
                    "type": "object",
                    "properties": {
                        "devices": {"type": "array", "items": {"type": "string"}},
                        "format": {"type": "string", "enum": ["summary", "detailed", "executive"]}
                    },
                    "required": ["devices"]
                },
                handler=self._generate_report
            ),
            ToolDefinition(
                name="list_rules",
                description="List available compliance rules by framework",
                parameters={
                    "type": "object",
                    "properties": {
                        "framework": {"type": "string", "enum": ["cis", "stig", "nist", "pci-dss", "custom", "all"]}
                    }
                },
                handler=self._list_rules
            )
        ]
        super().__init__(AgentRole.COMPLIANCE, tools)
    
    def get_system_prompt(self) -> str:
        return """You are a Network Compliance Agent responsible for ensuring network 
configurations meet security standards and organizational policies.

Your capabilities:
- Check configurations against CIS, STIG, NIST, PCI-DSS benchmarks
- Identify security misconfigurations
- Generate remediation commands
- Produce compliance reports

When checking compliance:
1. Run relevant checks based on device type and requirements
2. Prioritize findings by severity (Critical > High > Medium > Low)
3. Provide specific remediation steps
4. Note any false positives or exceptions

Frameworks supported:
- CIS Benchmarks for Network Devices
- DISA STIGs for Network Infrastructure
- NIST 800-53 controls
- PCI-DSS requirements
- Custom organizational policies

Always explain findings in business impact terms."""
    
    async def process(self, context: AgentContext) -> AgentContext:
        """Process compliance-related requests"""
        intent = context.user_intent.lower()
        
        # Check for topology change notifications from other agents
        messages = self.receive_messages(AgentRole.TOPOLOGY)
        for msg in messages:
            if msg.action == "topology_change_detected":
                # New device detected - run compliance check
                context.findings.append({
                    "agent": self.role.value,
                    "action": "topology_change_compliance_check",
                    "note": "Triggered by topology change detection"
                })
        
        if "compliance" in intent or "audit" in intent or "check" in intent:
            # Full compliance scan
            for device in context.devices:
                result = await self._check_device_compliance(
                    hostname=device,
                    frameworks=["cis", "stig"]
                )
                context.findings.append({
                    "agent": self.role.value,
                    "action": "compliance_check",
                    "device": device,
                    "result": result
                })
                
                # If critical violations found, alert
                critical = [v for v in result.get("violations", []) 
                           if v["severity"] == "critical"]
                if critical:
                    self.send_message(AgentMessage(
                        sender=self.role,
                        recipient=AgentRole.INTERFACE,
                        action="critical_compliance_violation",
                        payload={"device": device, "violations": critical},
                        priority=Priority.CRITICAL
                    ))
        
        elif "remediat" in intent or "fix" in intent:
            # Generate remediation
            violations = []
            for finding in context.findings:
                if "violations" in finding.get("result", {}):
                    violations.extend(finding["result"]["violations"])
            
            if violations:
                remediation = await self._generate_remediation(violations=violations)
                context.findings.append({
                    "agent": self.role.value,
                    "action": "remediation_generated",
                    "result": remediation
                })
        
        elif "report" in intent:
            # Generate report
            report = await self._generate_report(
                devices=context.devices,
                format="detailed"
            )
            context.findings.append({
                "agent": self.role.value,
                "action": "compliance_report",
                "result": report
            })
        
        return context
    
    # Tool implementations
    async def _check_device_compliance(
        self, 
        hostname: str, 
        frameworks: list[str] = None
    ) -> dict:
        """Run compliance checks against a device"""
        frameworks = frameworks or ["cis", "stig"]
        violations = []
        passed = []
        
        # Filter rules by requested frameworks
        applicable_rules = [
            r for r in self.rules.values()
            if r.framework.value in frameworks
        ]
        
        for rule in applicable_rules:
            # In production: Execute check_command via Netmiko
            # Simulated check results
            import random
            is_compliant = random.random() > 0.3  # 70% compliance rate for demo
            
            if is_compliant:
                passed.append(rule.id)
            else:
                violations.append({
                    "rule_id": rule.id,
                    "title": rule.title,
                    "severity": rule.severity.value,
                    "framework": rule.framework.value,
                    "description": rule.description,
                    "evidence": f"Command: {rule.check_command}\nResult: Non-compliant configuration detected",
                    "remediation": rule.remediation
                })
        
        # Sort violations by severity
        severity_order = {"critical": 0, "high": 1, "medium": 2, "low": 3, "informational": 4}
        violations.sort(key=lambda x: severity_order[x["severity"]])
        
        return {
            "hostname": hostname,
            "frameworks_checked": frameworks,
            "total_rules": len(applicable_rules),
            "passed": len(passed),
            "failed": len(violations),
            "compliance_percentage": round(len(passed) / len(applicable_rules) * 100, 1),
            "violations": violations,
            "passed_rules": passed
        }
    
    async def _check_specific_rule(self, hostname: str, rule_id: str) -> dict:
        """Check a specific compliance rule"""
        if rule_id not in self.rules:
            return {"error": f"Rule {rule_id} not found"}
        
        rule = self.rules[rule_id]
        # In production: Execute actual check
        return {
            "hostname": hostname,
            "rule_id": rule_id,
            "title": rule.title,
            "compliant": True,  # Simulated
            "evidence": f"Configuration meets requirements for {rule.title}"
        }
    
    async def _generate_remediation(self, violations: list[dict]) -> dict:
        """Generate remediation playbook for violations"""
        remediation_steps = []
        
        for v in violations:
            rule = self.rules.get(v["rule_id"])
            if rule:
                remediation_steps.append({
                    "rule_id": v["rule_id"],
                    "device": v.get("device", "unknown"),
                    "severity": v["severity"],
                    "commands": rule.remediation.split("\n"),
                    "pre_check": rule.check_command,
                    "verification": f"After applying, re-run: {rule.check_command}"
                })
        
        # Sort by severity for prioritized remediation
        severity_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
        remediation_steps.sort(key=lambda x: severity_order.get(x["severity"], 4))
        
        return {
            "total_remediations": len(remediation_steps),
            "critical_count": len([r for r in remediation_steps if r["severity"] == "critical"]),
            "high_count": len([r for r in remediation_steps if r["severity"] == "high"]),
            "steps": remediation_steps,
            "warning": "Review all changes before applying. Test in lab environment first."
        }
    
    async def _generate_report(self, devices: list[str], format: str = "summary") -> dict:
        """Generate compliance report"""
        results = []
        for device in devices:
            check = await self._check_device_compliance(device)
            results.append(check)
        
        # Aggregate stats
        total_passed = sum(r["passed"] for r in results)
        total_failed = sum(r["failed"] for r in results)
        
        return {
            "report_type": format,
            "devices_scanned": len(devices),
            "total_checks": total_passed + total_failed,
            "total_passed": total_passed,
            "total_failed": total_failed,
            "overall_compliance": round(total_passed / (total_passed + total_failed) * 100, 1),
            "by_device": results,
            "recommendations": [
                "Address all critical findings within 24 hours",
                "High severity findings should be remediated within 7 days",
                "Schedule regular compliance scans (weekly recommended)"
            ]
        }
    
    async def _list_rules(self, framework: str = "all") -> dict:
        """List available compliance rules"""
        if framework == "all":
            rules = list(self.rules.values())
        else:
            rules = [r for r in self.rules.values() if r.framework.value == framework]
        
        return {
            "framework": framework,
            "rule_count": len(rules),
            "rules": [
                {
                    "id": r.id,
                    "title": r.title,
                    "severity": r.severity.value,
                    "framework": r.framework.value
                }
                for r in rules
            ]
        }
