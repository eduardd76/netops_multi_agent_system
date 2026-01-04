"""
Audit Logging System
Comprehensive logging for compliance, security, and operational auditing
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional
from enum import Enum
from pathlib import Path
import json
import gzip
import hashlib
import asyncio
import logging
from collections import deque

logger = logging.getLogger(__name__)


class AuditAction(Enum):
    # Authentication
    LOGIN = "auth.login"
    LOGOUT = "auth.logout"
    LOGIN_FAILED = "auth.login_failed"
    
    # Device Operations
    DEVICE_CONNECT = "device.connect"
    DEVICE_DISCONNECT = "device.disconnect"
    DEVICE_COMMAND = "device.command"
    DEVICE_CONFIG_READ = "device.config_read"
    DEVICE_CONFIG_WRITE = "device.config_write"
    
    # Configuration Changes
    CONFIG_BACKUP = "config.backup"
    CONFIG_RESTORE = "config.restore"
    CONFIG_DIFF = "config.diff"
    
    # Change Management
    CHANGE_CREATE = "change.create"
    CHANGE_APPROVE = "change.approve"
    CHANGE_REJECT = "change.reject"
    CHANGE_EXECUTE = "change.execute"
    CHANGE_ROLLBACK = "change.rollback"
    CHANGE_COMPLETE = "change.complete"
    
    # Compliance
    COMPLIANCE_CHECK = "compliance.check"
    COMPLIANCE_REMEDIATE = "compliance.remediate"
    COMPLIANCE_EXCEPTION = "compliance.exception"
    
    # Agent Operations
    AGENT_REQUEST = "agent.request"
    AGENT_RESPONSE = "agent.response"
    AGENT_ERROR = "agent.error"
    TOOL_EXECUTE = "agent.tool_execute"
    
    # System
    SYSTEM_START = "system.start"
    SYSTEM_STOP = "system.stop"
    SYSTEM_CONFIG_CHANGE = "system.config_change"
    
    # Security
    ACCESS_DENIED = "security.access_denied"
    PRIVILEGE_ESCALATION = "security.privilege_escalation"
    SUSPICIOUS_ACTIVITY = "security.suspicious_activity"


class AuditSeverity(Enum):
    DEBUG = "debug"
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


@dataclass
class AuditEntry:
    """Single audit log entry"""
    timestamp: datetime
    action: AuditAction
    severity: AuditSeverity
    actor: str
    target: str
    details: dict = field(default_factory=dict)
    session_id: Optional[str] = None
    source_ip: Optional[str] = None
    success: bool = True
    error_message: Optional[str] = None
    correlation_id: Optional[str] = None
    
    def __post_init__(self):
        self.id = self._generate_id()
    
    def _generate_id(self) -> str:
        content = f"{self.timestamp.isoformat()}{self.action.value}{self.actor}{self.target}"
        return hashlib.sha256(content.encode()).hexdigest()[:16]
    
    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "timestamp": self.timestamp.isoformat(),
            "action": self.action.value,
            "severity": self.severity.value,
            "actor": self.actor,
            "target": self.target,
            "details": self.details,
            "session_id": self.session_id,
            "source_ip": self.source_ip,
            "success": self.success,
            "error_message": self.error_message,
            "correlation_id": self.correlation_id
        }
    
    def to_json(self) -> str:
        return json.dumps(self.to_dict())
    
    @classmethod
    def from_dict(cls, data: dict) -> 'AuditEntry':
        entry = cls(
            timestamp=datetime.fromisoformat(data["timestamp"]),
            action=AuditAction(data["action"]),
            severity=AuditSeverity(data["severity"]),
            actor=data["actor"],
            target=data["target"],
            details=data.get("details", {}),
            session_id=data.get("session_id"),
            source_ip=data.get("source_ip"),
            success=data.get("success", True),
            error_message=data.get("error_message"),
            correlation_id=data.get("correlation_id")
        )
        return entry


class AuditStore:
    """Abstract base for audit storage backends"""
    
    async def write(self, entry: AuditEntry):
        raise NotImplementedError
    
    async def query(
        self,
        start_time: datetime = None,
        end_time: datetime = None,
        action: AuditAction = None,
        actor: str = None,
        target: str = None,
        limit: int = 100
    ) -> list[AuditEntry]:
        raise NotImplementedError


class FileAuditStore(AuditStore):
    """File-based audit storage with rotation and compression"""
    
    def __init__(
        self,
        log_dir: str = "./audit_logs",
        max_file_size: int = 10 * 1024 * 1024,
        max_files: int = 30,
        compress_old: bool = True
    ):
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(exist_ok=True)
        self.max_file_size = max_file_size
        self.max_files = max_files
        self.compress_old = compress_old
        self._lock = asyncio.Lock()
    
    def _get_current_filename(self) -> Path:
        date_str = datetime.now().strftime("%Y-%m-%d")
        return self.log_dir / f"audit-{date_str}.jsonl"
    
    async def write(self, entry: AuditEntry):
        async with self._lock:
            filename = self._get_current_filename()
            
            if filename.exists() and filename.stat().st_size > self.max_file_size:
                await self._rotate_file(filename)
            
            line = entry.to_json() + "\n"
            with open(filename, "a") as f:
                f.write(line)
    
    async def _rotate_file(self, filename: Path):
        timestamp = datetime.now().strftime("%H%M%S")
        rotated_name = filename.with_suffix(f".{timestamp}.jsonl")
        filename.rename(rotated_name)
        
        if self.compress_old:
            await self._compress_file(rotated_name)
        
        await self._cleanup_old_files()
    
    async def _compress_file(self, filename: Path):
        compressed_name = filename.with_suffix(filename.suffix + ".gz")
        with open(filename, "rb") as f_in:
            with gzip.open(compressed_name, "wb") as f_out:
                f_out.writelines(f_in)
        filename.unlink()
    
    async def _cleanup_old_files(self):
        files = sorted(self.log_dir.glob("audit-*.jsonl*"), key=lambda f: f.stat().st_mtime)
        while len(files) > self.max_files:
            oldest = files.pop(0)
            oldest.unlink()
    
    async def query(
        self,
        start_time: datetime = None,
        end_time: datetime = None,
        action: AuditAction = None,
        actor: str = None,
        target: str = None,
        limit: int = 100
    ) -> list[AuditEntry]:
        results = []
        files = sorted(self.log_dir.glob("audit-*.jsonl*"), reverse=True)
        
        for filename in files:
            if len(results) >= limit:
                break
            
            if filename.suffix == ".gz":
                with gzip.open(filename, "rt") as f:
                    lines = f.readlines()
            else:
                with open(filename) as f:
                    lines = f.readlines()
            
            for line in reversed(lines):
                if len(results) >= limit:
                    break
                try:
                    data = json.loads(line.strip())
                    entry = AuditEntry.from_dict(data)
                    
                    if start_time and entry.timestamp < start_time:
                        continue
                    if end_time and entry.timestamp > end_time:
                        continue
                    if action and entry.action != action:
                        continue
                    if actor and entry.actor != actor:
                        continue
                    if target and entry.target != target:
                        continue
                    
                    results.append(entry)
                except (json.JSONDecodeError, KeyError):
                    pass
        
        return results


class MemoryAuditStore(AuditStore):
    """In-memory audit store for testing"""
    
    def __init__(self, max_entries: int = 10000):
        self.entries: deque = deque(maxlen=max_entries)
    
    async def write(self, entry: AuditEntry):
        self.entries.append(entry)
    
    async def query(
        self,
        start_time: datetime = None,
        end_time: datetime = None,
        action: AuditAction = None,
        actor: str = None,
        target: str = None,
        limit: int = 100
    ) -> list[AuditEntry]:
        results = []
        for entry in reversed(self.entries):
            if len(results) >= limit:
                break
            if start_time and entry.timestamp < start_time:
                continue
            if end_time and entry.timestamp > end_time:
                continue
            if action and entry.action != action:
                continue
            if actor and entry.actor != actor:
                continue
            if target and entry.target != target:
                continue
            results.append(entry)
        return results


class AuditLogger:
    """Main audit logging interface"""
    
    def __init__(self, store: AuditStore = None):
        self.store = store or MemoryAuditStore()
        self._context: dict = {}
    
    def set_context(self, **kwargs):
        self._context.update(kwargs)
    
    def clear_context(self):
        self._context = {}
    
    async def log(
        self,
        action: AuditAction,
        actor: str,
        target: str,
        severity: AuditSeverity = AuditSeverity.INFO,
        success: bool = True,
        error_message: str = None,
        **details
    ):
        entry = AuditEntry(
            timestamp=datetime.now(),
            action=action,
            severity=severity,
            actor=actor,
            target=target,
            details={**self._context, **details},
            success=success,
            error_message=error_message,
            session_id=self._context.get("session_id"),
            source_ip=self._context.get("source_ip"),
            correlation_id=self._context.get("correlation_id")
        )
        
        await self.store.write(entry)
        
        log_level = {
            AuditSeverity.DEBUG: logging.DEBUG,
            AuditSeverity.INFO: logging.INFO,
            AuditSeverity.WARNING: logging.WARNING,
            AuditSeverity.ERROR: logging.ERROR,
            AuditSeverity.CRITICAL: logging.CRITICAL
        }.get(severity, logging.INFO)
        
        logger.log(log_level, f"AUDIT: {action.value} by {actor} on {target}")
        return entry
    
    async def log_device_command(
        self,
        actor: str,
        device: str,
        command: str,
        success: bool = True,
        error: str = None
    ):
        return await self.log(
            action=AuditAction.DEVICE_COMMAND,
            actor=actor,
            target=device,
            severity=AuditSeverity.INFO,
            success=success,
            error_message=error,
            command=self._sanitize_command(command)
        )
    
    async def log_config_change(
        self,
        actor: str,
        device: str,
        change_type: str,
        commands: list[str],
        success: bool = True,
        error: str = None
    ):
        return await self.log(
            action=AuditAction.DEVICE_CONFIG_WRITE,
            actor=actor,
            target=device,
            severity=AuditSeverity.WARNING,
            success=success,
            error_message=error,
            change_type=change_type,
            command_count=len(commands)
        )
    
    async def log_compliance_check(
        self,
        actor: str,
        device: str,
        frameworks: list[str],
        passed: int,
        failed: int,
        compliance_pct: float
    ):
        severity = AuditSeverity.INFO
        if compliance_pct < 70:
            severity = AuditSeverity.WARNING
        if compliance_pct < 50:
            severity = AuditSeverity.ERROR
        
        return await self.log(
            action=AuditAction.COMPLIANCE_CHECK,
            actor=actor,
            target=device,
            severity=severity,
            frameworks=frameworks,
            rules_passed=passed,
            rules_failed=failed,
            compliance_percentage=compliance_pct
        )
    
    def _sanitize_command(self, command: str) -> str:
        import re
        patterns = [
            (r'(password\s+)\S+', r'\1***'),
            (r'(secret\s+)\S+', r'\1***'),
            (r'(community\s+)\S+', r'\1***'),
        ]
        result = command
        for pattern, replacement in patterns:
            result = re.sub(pattern, replacement, result, flags=re.IGNORECASE)
        return result
    
    async def query(self, **kwargs) -> list[AuditEntry]:
        return await self.store.query(**kwargs)


_audit_logger: Optional[AuditLogger] = None


def get_audit_logger() -> AuditLogger:
    global _audit_logger
    if _audit_logger is None:
        _audit_logger = AuditLogger(FileAuditStore())
    return _audit_logger
