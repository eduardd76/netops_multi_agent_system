"""
Rollback Mechanism for Configuration Changes
Provides automatic and manual rollback capabilities
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional, Callable, Any
from enum import Enum
import asyncio
import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)


class RollbackReason(Enum):
    MANUAL = "manual"
    VALIDATION_FAILED = "validation_failed"
    HEALTH_CHECK_FAILED = "health_check_failed"
    TIMEOUT = "timeout"
    ERROR = "error"
    AUTO_REVERT = "auto_revert"


class RollbackStatus(Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


@dataclass
class ConfigCheckpoint:
    """Snapshot of device configuration at a point in time"""
    id: str
    device: str
    timestamp: datetime
    config: str
    config_hash: str
    change_id: Optional[str] = None
    description: str = ""
    metadata: dict = field(default_factory=dict)
    
    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "device": self.device,
            "timestamp": self.timestamp.isoformat(),
            "config_hash": self.config_hash,
            "change_id": self.change_id,
            "description": self.description,
            "metadata": self.metadata
        }


@dataclass
class RollbackPlan:
    """Plan for rolling back a change"""
    id: str
    change_id: str
    devices: list[str]
    checkpoints: dict[str, str]  # device -> checkpoint_id
    commands: dict[str, list[str]]  # device -> rollback commands
    status: RollbackStatus = RollbackStatus.PENDING
    created_at: datetime = field(default_factory=datetime.now)
    executed_at: Optional[datetime] = None
    reason: Optional[RollbackReason] = None
    results: dict = field(default_factory=dict)
    
    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "change_id": self.change_id,
            "devices": self.devices,
            "checkpoints": self.checkpoints,
            "status": self.status.value,
            "created_at": self.created_at.isoformat(),
            "executed_at": self.executed_at.isoformat() if self.executed_at else None,
            "reason": self.reason.value if self.reason else None,
            "results": self.results
        }


class CheckpointStore:
    """Stores configuration checkpoints"""
    
    def __init__(self, storage_path: str = "./checkpoints"):
        self.storage_path = Path(storage_path)
        self.storage_path.mkdir(exist_ok=True)
        self._index: dict[str, list[ConfigCheckpoint]] = {}  # device -> checkpoints
        self._load_index()
    
    def _load_index(self):
        """Load checkpoint index from disk"""
        index_file = self.storage_path / "index.json"
        if index_file.exists():
            try:
                with open(index_file) as f:
                    data = json.load(f)
                
                for device, checkpoints in data.items():
                    self._index[device] = [
                        ConfigCheckpoint(
                            id=cp["id"],
                            device=cp["device"],
                            timestamp=datetime.fromisoformat(cp["timestamp"]),
                            config="",  # Loaded on demand
                            config_hash=cp["config_hash"],
                            change_id=cp.get("change_id"),
                            description=cp.get("description", ""),
                            metadata=cp.get("metadata", {})
                        )
                        for cp in checkpoints
                    ]
            except Exception as e:
                logger.error(f"Failed to load checkpoint index: {e}")
    
    def _save_index(self):
        """Save checkpoint index to disk"""
        index_file = self.storage_path / "index.json"
        
        data = {
            device: [cp.to_dict() for cp in checkpoints]
            for device, checkpoints in self._index.items()
        }
        
        with open(index_file, "w") as f:
            json.dump(data, f, indent=2)
    
    def save_checkpoint(self, checkpoint: ConfigCheckpoint) -> str:
        """Save a configuration checkpoint"""
        # Save config file
        config_file = self.storage_path / f"{checkpoint.id}.cfg"
        with open(config_file, "w") as f:
            f.write(checkpoint.config)
        
        # Update index
        if checkpoint.device not in self._index:
            self._index[checkpoint.device] = []
        
        self._index[checkpoint.device].append(checkpoint)
        self._save_index()
        
        logger.info(f"Checkpoint saved: {checkpoint.id} for {checkpoint.device}")
        return checkpoint.id
    
    def get_checkpoint(self, checkpoint_id: str) -> Optional[ConfigCheckpoint]:
        """Get a checkpoint by ID"""
        for device, checkpoints in self._index.items():
            for cp in checkpoints:
                if cp.id == checkpoint_id:
                    # Load config from file
                    config_file = self.storage_path / f"{checkpoint_id}.cfg"
                    if config_file.exists():
                        cp.config = config_file.read_text()
                    return cp
        return None
    
    def get_latest(self, device: str) -> Optional[ConfigCheckpoint]:
        """Get the latest checkpoint for a device"""
        checkpoints = self._index.get(device, [])
        if checkpoints:
            latest = max(checkpoints, key=lambda x: x.timestamp)
            config_file = self.storage_path / f"{latest.id}.cfg"
            if config_file.exists():
                latest.config = config_file.read_text()
            return latest
        return None
    
    def get_by_change(self, change_id: str) -> list[ConfigCheckpoint]:
        """Get all checkpoints for a change"""
        result = []
        for checkpoints in self._index.values():
            for cp in checkpoints:
                if cp.change_id == change_id:
                    result.append(cp)
        return result
    
    def list_checkpoints(
        self,
        device: str = None,
        since: datetime = None,
        limit: int = 50
    ) -> list[ConfigCheckpoint]:
        """List checkpoints with optional filtering"""
        all_checkpoints = []
        
        for dev, checkpoints in self._index.items():
            if device and dev != device:
                continue
            all_checkpoints.extend(checkpoints)
        
        if since:
            all_checkpoints = [cp for cp in all_checkpoints if cp.timestamp >= since]
        
        all_checkpoints.sort(key=lambda x: x.timestamp, reverse=True)
        return all_checkpoints[:limit]
    
    def cleanup(self, max_age_days: int = 30, max_per_device: int = 100):
        """Clean up old checkpoints"""
        cutoff = datetime.now() - timedelta(days=max_age_days)
        removed = 0
        
        for device, checkpoints in self._index.items():
            # Remove old checkpoints
            old = [cp for cp in checkpoints if cp.timestamp < cutoff]
            
            # Keep only max_per_device recent checkpoints
            checkpoints.sort(key=lambda x: x.timestamp, reverse=True)
            excess = checkpoints[max_per_device:]
            
            to_remove = set(cp.id for cp in old + excess)
            
            for cp_id in to_remove:
                config_file = self.storage_path / f"{cp_id}.cfg"
                if config_file.exists():
                    config_file.unlink()
                removed += 1
            
            self._index[device] = [cp for cp in checkpoints if cp.id not in to_remove]
        
        self._save_index()
        logger.info(f"Cleaned up {removed} old checkpoints")


class RollbackManager:
    """
    Manages configuration rollbacks.
    
    Features:
    - Automatic checkpoint creation before changes
    - Manual and automatic rollback execution
    - Health check integration for automatic rollback
    - Rollback plan generation and validation
    """
    
    def __init__(
        self,
        checkpoint_store: CheckpointStore = None,
        device_connector=None,  # For executing rollback commands
        health_checker=None      # For validating rollback success
    ):
        self.checkpoints = checkpoint_store or CheckpointStore()
        self.connector = device_connector
        self.health_checker = health_checker
        self.rollback_plans: dict[str, RollbackPlan] = {}
        self._auto_rollback_tasks: dict[str, asyncio.Task] = {}
    
    async def create_checkpoint(
        self,
        device: str,
        change_id: str = None,
        description: str = ""
    ) -> ConfigCheckpoint:
        """Create a checkpoint of current device configuration"""
        import hashlib
        import uuid
        
        # Get current config
        config = await self._get_device_config(device)
        
        checkpoint = ConfigCheckpoint(
            id=str(uuid.uuid4())[:12],
            device=device,
            timestamp=datetime.now(),
            config=config,
            config_hash=hashlib.sha256(config.encode()).hexdigest()[:16],
            change_id=change_id,
            description=description
        )
        
        self.checkpoints.save_checkpoint(checkpoint)
        return checkpoint
    
    async def _get_device_config(self, device: str) -> str:
        """Get running configuration from device"""
        if self.connector:
            # Use actual connector
            return await self.connector.send_command(device, "show running-config")
        
        # Mock for testing
        return f"! Configuration for {device}\n! Generated at {datetime.now()}\n"
    
    async def _apply_config(self, device: str, config: str) -> dict:
        """Apply configuration to device"""
        if self.connector:
            return await self.connector.configure(device, config)
        
        # Mock for testing
        return {"success": True, "device": device}
    
    def create_rollback_plan(
        self,
        change_id: str,
        devices: list[str],
        checkpoint_ids: dict[str, str] = None,
        commands: dict[str, list[str]] = None
    ) -> RollbackPlan:
        """Create a rollback plan for a change"""
        import uuid
        
        plan = RollbackPlan(
            id=str(uuid.uuid4())[:12],
            change_id=change_id,
            devices=devices,
            checkpoints=checkpoint_ids or {},
            commands=commands or {}
        )
        
        # If no checkpoints specified, use latest for each device
        if not checkpoint_ids:
            for device in devices:
                latest = self.checkpoints.get_latest(device)
                if latest:
                    plan.checkpoints[device] = latest.id
        
        self.rollback_plans[plan.id] = plan
        logger.info(f"Rollback plan created: {plan.id} for change {change_id}")
        
        return plan
    
    async def execute_rollback(
        self,
        plan_id: str = None,
        plan: RollbackPlan = None,
        reason: RollbackReason = RollbackReason.MANUAL
    ) -> dict:
        """Execute a rollback plan"""
        if plan_id:
            plan = self.rollback_plans.get(plan_id)
        
        if not plan:
            return {"success": False, "error": "Rollback plan not found"}
        
        plan.status = RollbackStatus.IN_PROGRESS
        plan.executed_at = datetime.now()
        plan.reason = reason
        
        results = {"devices": {}, "success": True}
        
        for device in plan.devices:
            try:
                device_result = await self._rollback_device(device, plan)
                results["devices"][device] = device_result
                
                if not device_result.get("success"):
                    results["success"] = False
                    
            except Exception as e:
                logger.error(f"Rollback failed for {device}: {e}")
                results["devices"][device] = {"success": False, "error": str(e)}
                results["success"] = False
        
        plan.status = RollbackStatus.COMPLETED if results["success"] else RollbackStatus.FAILED
        plan.results = results
        
        return results
    
    async def _rollback_device(self, device: str, plan: RollbackPlan) -> dict:
        """Rollback a single device"""
        result = {"device": device, "method": None}
        
        # Method 1: Use pre-defined rollback commands
        if device in plan.commands and plan.commands[device]:
            result["method"] = "commands"
            config_result = await self._apply_config(
                device,
                "\n".join(plan.commands[device])
            )
            result["success"] = config_result.get("success", False)
            return result
        
        # Method 2: Restore from checkpoint
        if device in plan.checkpoints:
            checkpoint = self.checkpoints.get_checkpoint(plan.checkpoints[device])
            if checkpoint and checkpoint.config:
                result["method"] = "checkpoint"
                result["checkpoint_id"] = checkpoint.id
                
                # Apply checkpoint config
                config_result = await self._apply_config(device, checkpoint.config)
                result["success"] = config_result.get("success", False)
                return result
        
        # No rollback method available
        result["success"] = False
        result["error"] = "No rollback method available"
        return result
    
    async def schedule_auto_rollback(
        self,
        plan: RollbackPlan,
        timeout_minutes: int = 30,
        health_check_interval: int = 60
    ) -> str:
        """Schedule automatic rollback if health checks fail"""
        
        async def auto_rollback_task():
            start_time = datetime.now()
            timeout = timedelta(minutes=timeout_minutes)
            
            while datetime.now() - start_time < timeout:
                await asyncio.sleep(health_check_interval)
                
                # Check if manually cancelled
                if plan.status != RollbackStatus.PENDING:
                    logger.info(f"Auto-rollback cancelled for {plan.id}")
                    return
                
                # Run health checks
                if self.health_checker:
                    for device in plan.devices:
                        healthy = await self.health_checker.check_device(device)
                        
                        if not healthy:
                            logger.warning(f"Health check failed for {device}, triggering rollback")
                            await self.execute_rollback(
                                plan=plan,
                                reason=RollbackReason.HEALTH_CHECK_FAILED
                            )
                            return
            
            # Timeout reached without issues
            logger.info(f"Auto-rollback timer expired for {plan.id}, change is stable")
            plan.status = RollbackStatus.SKIPPED
        
        task = asyncio.create_task(auto_rollback_task())
        self._auto_rollback_tasks[plan.id] = task
        
        logger.info(f"Auto-rollback scheduled: {plan.id} (timeout: {timeout_minutes}min)")
        return plan.id
    
    def cancel_auto_rollback(self, plan_id: str):
        """Cancel a scheduled auto-rollback"""
        if plan_id in self._auto_rollback_tasks:
            self._auto_rollback_tasks[plan_id].cancel()
            del self._auto_rollback_tasks[plan_id]
            
            if plan_id in self.rollback_plans:
                self.rollback_plans[plan_id].status = RollbackStatus.SKIPPED
            
            logger.info(f"Auto-rollback cancelled: {plan_id}")
    
    def get_rollback_plan(self, plan_id: str) -> Optional[RollbackPlan]:
        """Get a rollback plan by ID"""
        return self.rollback_plans.get(plan_id)
    
    def get_plans_for_change(self, change_id: str) -> list[RollbackPlan]:
        """Get all rollback plans for a change"""
        return [p for p in self.rollback_plans.values() if p.change_id == change_id]
    
    async def test_rollback(self, plan: RollbackPlan) -> dict:
        """Test rollback plan without executing (dry run)"""
        results = {"valid": True, "devices": {}}
        
        for device in plan.devices:
            device_result = {"has_checkpoint": False, "has_commands": False}
            
            # Check checkpoint availability
            if device in plan.checkpoints:
                checkpoint = self.checkpoints.get_checkpoint(plan.checkpoints[device])
                if checkpoint:
                    device_result["has_checkpoint"] = True
                    device_result["checkpoint_age"] = str(datetime.now() - checkpoint.timestamp)
            
            # Check command availability
            if device in plan.commands and plan.commands[device]:
                device_result["has_commands"] = True
                device_result["command_count"] = len(plan.commands[device])
            
            device_result["rollback_available"] = device_result["has_checkpoint"] or device_result["has_commands"]
            
            if not device_result["rollback_available"]:
                results["valid"] = False
            
            results["devices"][device] = device_result
        
        return results


# Integration with change agent
class ChangeRollbackIntegration:
    """Integrates rollback manager with change workflow"""
    
    def __init__(self, rollback_manager: RollbackManager):
        self.rollback = rollback_manager
    
    async def pre_change_checkpoint(self, change_id: str, devices: list[str]) -> dict:
        """Create checkpoints before a change"""
        checkpoints = {}
        
        for device in devices:
            checkpoint = await self.rollback.create_checkpoint(
                device,
                change_id=change_id,
                description=f"Pre-change checkpoint for {change_id}"
            )
            checkpoints[device] = checkpoint.id
        
        return checkpoints
    
    async def prepare_rollback(
        self,
        change_id: str,
        devices: list[str],
        checkpoint_ids: dict[str, str]
    ) -> RollbackPlan:
        """Prepare rollback plan for a change"""
        return self.rollback.create_rollback_plan(
            change_id=change_id,
            devices=devices,
            checkpoint_ids=checkpoint_ids
        )
    
    async def enable_auto_rollback(
        self,
        plan: RollbackPlan,
        timeout_minutes: int = 30
    ):
        """Enable automatic rollback with timeout"""
        await self.rollback.schedule_auto_rollback(plan, timeout_minutes)
    
    async def confirm_change(self, plan_id: str):
        """Confirm change is successful, cancel auto-rollback"""
        self.rollback.cancel_auto_rollback(plan_id)
    
    async def trigger_rollback(
        self,
        plan_id: str,
        reason: RollbackReason = RollbackReason.MANUAL
    ) -> dict:
        """Manually trigger rollback"""
        return await self.rollback.execute_rollback(plan_id=plan_id, reason=reason)
