"""
Change Orchestration Agent
Manages network changes with pre/post validation and rollback capability
"""
from .base import BaseAgent, AgentRole, AgentContext, ToolDefinition, AgentMessage, Priority
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional
from datetime import datetime
import hashlib


class ChangeType(Enum):
    CONFIG = "configuration"
    FIRMWARE = "firmware"
    TOPOLOGY = "topology"
    SECURITY = "security"
    MAINTENANCE = "maintenance"


class ChangeStatus(Enum):
    DRAFT = "draft"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    IN_PROGRESS = "in_progress"
    VALIDATING = "validating"
    COMPLETED = "completed"
    ROLLED_BACK = "rolled_back"
    FAILED = "failed"


@dataclass
class ChangeRequest:
    id: str
    title: str
    description: str
    change_type: ChangeType
    devices: list[str]
    commands: list[str]
    pre_checks: list[dict]
    post_checks: list[dict]
    rollback_commands: list[str]
    status: ChangeStatus = ChangeStatus.DRAFT
    created_at: str = ""
    executed_at: str = ""
    executed_by: str = ""
    pre_check_results: list[dict] = field(default_factory=list)
    post_check_results: list[dict] = field(default_factory=list)
    config_backup: dict = field(default_factory=dict)


class ChangeAgent(BaseAgent):
    """
    Responsible for:
    - Change request management
    - Pre/post validation
    - Configuration backup
    - Change execution with rollback
    - Audit trail maintenance
    """
    
    def __init__(self, require_approval: bool = True):
        self.require_approval = require_approval
        self.change_requests: dict[str, ChangeRequest] = {}
        self.config_backups: dict[str, dict] = {}
        
        tools = [
            ToolDefinition(
                name="create_change_request",
                description="Create a new change request with validation checks",
                parameters={
                    "type": "object",
                    "properties": {
                        "title": {"type": "string"},
                        "description": {"type": "string"},
                        "change_type": {"type": "string", "enum": ["configuration", "firmware", "topology", "security"]},
                        "devices": {"type": "array", "items": {"type": "string"}},
                        "commands": {"type": "array", "items": {"type": "string"}}
                    },
                    "required": ["title", "devices", "commands"]
                },
                handler=self._create_change_request
            ),
            ToolDefinition(
                name="backup_config",
                description="Backup current configuration before changes",
                parameters={
                    "type": "object",
                    "properties": {
                        "hostname": {"type": "string"}
                    },
                    "required": ["hostname"]
                },
                handler=self._backup_config
            ),
            ToolDefinition(
                name="run_pre_checks",
                description="Execute pre-change validation checks",
                parameters={
                    "type": "object",
                    "properties": {
                        "change_id": {"type": "string"}
                    },
                    "required": ["change_id"]
                },
                handler=self._run_pre_checks
            ),
            ToolDefinition(
                name="execute_change",
                description="Execute the change commands on target devices",
                parameters={
                    "type": "object",
                    "properties": {
                        "change_id": {"type": "string"},
                        "dry_run": {"type": "boolean", "default": False}
                    },
                    "required": ["change_id"]
                },
                handler=self._execute_change,
                requires_approval=True
            ),
            ToolDefinition(
                name="run_post_checks",
                description="Execute post-change validation checks",
                parameters={
                    "type": "object",
                    "properties": {
                        "change_id": {"type": "string"}
                    },
                    "required": ["change_id"]
                },
                handler=self._run_post_checks
            ),
            ToolDefinition(
                name="rollback_change",
                description="Rollback a change using backed up configuration",
                parameters={
                    "type": "object",
                    "properties": {
                        "change_id": {"type": "string"},
                        "reason": {"type": "string"}
                    },
                    "required": ["change_id", "reason"]
                },
                handler=self._rollback_change,
                requires_approval=True
            ),
            ToolDefinition(
                name="get_change_status",
                description="Get current status of a change request",
                parameters={
                    "type": "object",
                    "properties": {
                        "change_id": {"type": "string"}
                    },
                    "required": ["change_id"]
                },
                handler=self._get_change_status
            ),
            ToolDefinition(
                name="compare_configs",
                description="Compare current config to backup",
                parameters={
                    "type": "object",
                    "properties": {
                        "hostname": {"type": "string"}
                    },
                    "required": ["hostname"]
                },
                handler=self._compare_configs
            )
        ]
        super().__init__(AgentRole.CHANGE, tools)
    
    def get_system_prompt(self) -> str:
        return """You are a Network Change Orchestration Agent responsible for 
safe, validated network changes.

Change Management Process:
1. Create change request with clear scope
2. Generate pre-checks (connectivity, services, baselines)
3. Backup current configurations
4. Execute pre-checks and verify passing
5. Apply changes (with approval if required)
6. Execute post-checks
7. Confirm success or initiate rollback

Safety Principles:
- Always backup before changes
- Verify pre-checks pass before proceeding
- Use smallest change scope possible
- Have rollback plan ready
- Validate post-change state matches expectations

For each change:
- Document what will change and why
- Identify potential impact and risk
- Define success criteria
- Prepare rollback procedure

Human approval is required for:
- Production environment changes
- Security-related changes
- Changes affecting multiple devices
- Firmware upgrades"""
    
    async def process(self, context: AgentContext) -> AgentContext:
        """Process change-related requests"""
        intent = context.user_intent.lower()
        
        # Check for remediation recommendations from troubleshooting agent
        messages = self.receive_messages(AgentRole.TROUBLESHOOT)
        for msg in messages:
            if msg.action == "remediation_recommended":
                # Create change request from remediation
                change = await self._create_change_request(
                    title=f"Remediation: {msg.payload['root_cause'][:50]}",
                    description=f"Auto-generated from troubleshooting.\nRoot cause: {msg.payload['root_cause']}",
                    change_type="configuration",
                    devices=context.devices,
                    commands=msg.payload.get("remediation", [])
                )
                context.findings.append({
                    "agent": self.role.value,
                    "action": "change_request_created",
                    "source": "troubleshooting_remediation",
                    "result": change
                })
        
        if "change" in intent and "create" in intent:
            # Extract commands from context if available
            commands = []
            for finding in context.findings:
                if "remediation" in finding.get("result", {}):
                    for step in finding["result"]["remediation"].get("steps", []):
                        commands.extend(step.get("commands", []))
            
            change = await self._create_change_request(
                title=f"Change request: {context.user_intent[:50]}",
                description=context.user_intent,
                change_type="configuration",
                devices=context.devices,
                commands=commands or ["! Placeholder - specify actual commands"]
            )
            context.findings.append({
                "agent": self.role.value,
                "action": "change_request_created",
                "result": change
            })
        
        elif "execute" in intent or "apply" in intent:
            # Find pending change requests
            pending = [c for c in self.change_requests.values() 
                      if c.status == ChangeStatus.APPROVED]
            
            for change in pending:
                # Run pre-checks
                pre_result = await self._run_pre_checks(change.id)
                
                if pre_result["all_passed"]:
                    # Execute change
                    exec_result = await self._execute_change(change.id)
                    
                    # Run post-checks
                    post_result = await self._run_post_checks(change.id)
                    
                    context.findings.append({
                        "agent": self.role.value,
                        "action": "change_executed",
                        "change_id": change.id,
                        "pre_checks": pre_result,
                        "execution": exec_result,
                        "post_checks": post_result
                    })
                else:
                    context.findings.append({
                        "agent": self.role.value,
                        "action": "change_blocked",
                        "change_id": change.id,
                        "reason": "Pre-checks failed",
                        "pre_checks": pre_result
                    })
        
        elif "rollback" in intent:
            # Find the most recent change to rollback
            recent_changes = sorted(
                [c for c in self.change_requests.values() 
                 if c.status == ChangeStatus.COMPLETED],
                key=lambda x: x.executed_at,
                reverse=True
            )
            
            if recent_changes:
                change = recent_changes[0]
                rollback_result = await self._rollback_change(
                    change.id,
                    reason="User requested rollback"
                )
                context.findings.append({
                    "agent": self.role.value,
                    "action": "rollback_executed",
                    "result": rollback_result
                })
        
        return context
    
    # Tool implementations
    async def _create_change_request(
        self,
        title: str,
        devices: list[str],
        commands: list[str],
        description: str = "",
        change_type: str = "configuration"
    ) -> dict:
        """Create a new change request"""
        change_id = hashlib.md5(
            f"{title}{datetime.now().isoformat()}".encode()
        ).hexdigest()[:12]
        
        # Auto-generate pre/post checks
        pre_checks = [
            {"name": "connectivity", "command": "ping 8.8.8.8", "expected": "0% packet loss"},
            {"name": "interface_status", "command": "show interfaces status", "expected": "up"},
        ]
        
        post_checks = pre_checks.copy()
        post_checks.append({
            "name": "verify_config",
            "command": "show running-config | include changed_setting",
            "expected": "configuration applied"
        })
        
        # Generate rollback commands (reverse of applied commands)
        rollback_commands = [f"no {cmd}" for cmd in commands if not cmd.startswith("!")]
        
        change = ChangeRequest(
            id=change_id,
            title=title,
            description=description,
            change_type=ChangeType(change_type),
            devices=devices,
            commands=commands,
            pre_checks=pre_checks,
            post_checks=post_checks,
            rollback_commands=rollback_commands,
            status=ChangeStatus.PENDING_APPROVAL if self.require_approval else ChangeStatus.APPROVED,
            created_at=datetime.now().isoformat()
        )
        
        self.change_requests[change_id] = change
        
        return {
            "change_id": change_id,
            "title": title,
            "status": change.status.value,
            "devices": devices,
            "commands_count": len(commands),
            "pre_checks_count": len(pre_checks),
            "requires_approval": self.require_approval,
            "message": "Change request created. Awaiting approval." if self.require_approval else "Change request ready for execution."
        }
    
    async def _backup_config(self, hostname: str) -> dict:
        """Backup device configuration"""
        # In production: Run 'show running-config' via Netmiko
        config = f"""! Configuration backup for {hostname}
! Backed up: {datetime.now().isoformat()}
hostname {hostname}
!
interface GigabitEthernet1/0/1
 description Uplink
 switchport mode trunk
!
interface GigabitEthernet1/0/2
 description User Port
 switchport access vlan 100
!
end"""
        
        config_hash = hashlib.md5(config.encode()).hexdigest()
        
        self.config_backups[hostname] = {
            "config": config,
            "hash": config_hash,
            "timestamp": datetime.now().isoformat()
        }
        
        return {
            "hostname": hostname,
            "backup_status": "success",
            "config_hash": config_hash,
            "config_size": len(config),
            "timestamp": datetime.now().isoformat()
        }
    
    async def _run_pre_checks(self, change_id: str) -> dict:
        """Execute pre-change validation"""
        if change_id not in self.change_requests:
            return {"error": f"Change {change_id} not found"}
        
        change = self.change_requests[change_id]
        results = []
        
        for check in change.pre_checks:
            # In production: Execute actual commands
            result = {
                "check": check["name"],
                "command": check["command"],
                "expected": check["expected"],
                "actual": check["expected"],  # Simulated pass
                "passed": True
            }
            results.append(result)
        
        change.pre_check_results = results
        all_passed = all(r["passed"] for r in results)
        
        return {
            "change_id": change_id,
            "checks_run": len(results),
            "all_passed": all_passed,
            "results": results
        }
    
    async def _execute_change(self, change_id: str, dry_run: bool = False) -> dict:
        """Execute change commands"""
        if change_id not in self.change_requests:
            return {"error": f"Change {change_id} not found"}
        
        change = self.change_requests[change_id]
        
        if change.status not in [ChangeStatus.APPROVED, ChangeStatus.PENDING_APPROVAL]:
            return {"error": f"Change not in executable state: {change.status.value}"}
        
        # Backup configs first
        for device in change.devices:
            await self._backup_config(device)
        
        if dry_run:
            return {
                "change_id": change_id,
                "mode": "dry_run",
                "devices": change.devices,
                "commands": change.commands,
                "message": "Dry run - no changes applied"
            }
        
        # Execute commands
        change.status = ChangeStatus.IN_PROGRESS
        execution_results = []
        
        for device in change.devices:
            device_result = {
                "device": device,
                "commands_executed": len(change.commands),
                "status": "success",
                "output": "Configuration applied successfully"
            }
            execution_results.append(device_result)
        
        change.status = ChangeStatus.VALIDATING
        change.executed_at = datetime.now().isoformat()
        
        return {
            "change_id": change_id,
            "status": "executed",
            "devices_updated": len(change.devices),
            "results": execution_results,
            "next_step": "Run post-checks to verify"
        }
    
    async def _run_post_checks(self, change_id: str) -> dict:
        """Execute post-change validation"""
        if change_id not in self.change_requests:
            return {"error": f"Change {change_id} not found"}
        
        change = self.change_requests[change_id]
        results = []
        
        for check in change.post_checks:
            result = {
                "check": check["name"],
                "command": check["command"],
                "expected": check["expected"],
                "actual": check["expected"],  # Simulated pass
                "passed": True
            }
            results.append(result)
        
        change.post_check_results = results
        all_passed = all(r["passed"] for r in results)
        
        if all_passed:
            change.status = ChangeStatus.COMPLETED
        else:
            change.status = ChangeStatus.FAILED
        
        return {
            "change_id": change_id,
            "checks_run": len(results),
            "all_passed": all_passed,
            "final_status": change.status.value,
            "results": results,
            "recommendation": "Change successful" if all_passed else "Consider rollback"
        }
    
    async def _rollback_change(self, change_id: str, reason: str) -> dict:
        """Rollback a change"""
        if change_id not in self.change_requests:
            return {"error": f"Change {change_id} not found"}
        
        change = self.change_requests[change_id]
        
        rollback_results = []
        for device in change.devices:
            if device in self.config_backups:
                # In production: Restore backed up config
                result = {
                    "device": device,
                    "status": "restored",
                    "config_hash": self.config_backups[device]["hash"]
                }
            else:
                result = {
                    "device": device,
                    "status": "rollback_commands_applied",
                    "commands": change.rollback_commands
                }
            rollback_results.append(result)
        
        change.status = ChangeStatus.ROLLED_BACK
        
        return {
            "change_id": change_id,
            "status": "rolled_back",
            "reason": reason,
            "devices_rolled_back": len(change.devices),
            "results": rollback_results
        }
    
    async def _get_change_status(self, change_id: str) -> dict:
        """Get change request status"""
        if change_id not in self.change_requests:
            return {"error": f"Change {change_id} not found"}
        
        change = self.change_requests[change_id]
        return {
            "change_id": change_id,
            "title": change.title,
            "status": change.status.value,
            "devices": change.devices,
            "created_at": change.created_at,
            "executed_at": change.executed_at,
            "pre_checks_passed": all(r["passed"] for r in change.pre_check_results) if change.pre_check_results else None,
            "post_checks_passed": all(r["passed"] for r in change.post_check_results) if change.post_check_results else None
        }
    
    async def _compare_configs(self, hostname: str) -> dict:
        """Compare current config to backup"""
        if hostname not in self.config_backups:
            return {"error": f"No backup found for {hostname}"}
        
        backup = self.config_backups[hostname]
        # In production: Get current config and diff
        
        return {
            "hostname": hostname,
            "backup_timestamp": backup["timestamp"],
            "backup_hash": backup["hash"],
            "current_hash": backup["hash"],  # Simulated - would be actual current
            "differences": [],
            "config_changed": False
        }
