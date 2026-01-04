"""
Device Inventory and Credential Management
Secure storage and retrieval of device information
"""
from dataclasses import dataclass, field
from typing import Optional
from enum import Enum
from pathlib import Path
import yaml
import json
import os
from datetime import datetime
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
import base64
import logging

logger = logging.getLogger(__name__)


class DeviceRole(Enum):
    CORE = "core"
    DISTRIBUTION = "distribution"
    ACCESS = "access"
    EDGE = "edge"
    FIREWALL = "firewall"
    LOAD_BALANCER = "load_balancer"
    WIRELESS_CONTROLLER = "wireless_controller"
    ROUTER = "router"
    SWITCH = "switch"
    OTHER = "other"


class DeviceStatus(Enum):
    ACTIVE = "active"
    MAINTENANCE = "maintenance"
    DECOMMISSIONED = "decommissioned"
    UNKNOWN = "unknown"


@dataclass
class DeviceCredential:
    username: str
    password: str = ""
    enable_secret: str = ""
    ssh_key_path: Optional[str] = None
    snmp_community: str = ""
    snmp_v3_user: str = ""
    snmp_v3_auth: str = ""
    snmp_v3_priv: str = ""


@dataclass
class Device:
    hostname: str
    ip_address: str
    device_type: str  # Netmiko device type
    vendor: str
    model: str = ""
    serial_number: str = ""
    os_version: str = ""
    role: DeviceRole = DeviceRole.OTHER
    site: str = ""
    rack: str = ""
    status: DeviceStatus = DeviceStatus.ACTIVE
    tags: list[str] = field(default_factory=list)
    custom_fields: dict = field(default_factory=dict)
    last_seen: Optional[datetime] = None
    last_backup: Optional[datetime] = None
    credential_id: str = "default"  # Reference to credential set
    
    def to_dict(self) -> dict:
        return {
            "hostname": self.hostname,
            "ip_address": self.ip_address,
            "device_type": self.device_type,
            "vendor": self.vendor,
            "model": self.model,
            "serial_number": self.serial_number,
            "os_version": self.os_version,
            "role": self.role.value,
            "site": self.site,
            "rack": self.rack,
            "status": self.status.value,
            "tags": self.tags,
            "custom_fields": self.custom_fields,
            "last_seen": self.last_seen.isoformat() if self.last_seen else None,
            "last_backup": self.last_backup.isoformat() if self.last_backup else None,
            "credential_id": self.credential_id
        }
    
    @classmethod
    def from_dict(cls, data: dict) -> 'Device':
        return cls(
            hostname=data["hostname"],
            ip_address=data["ip_address"],
            device_type=data["device_type"],
            vendor=data["vendor"],
            model=data.get("model", ""),
            serial_number=data.get("serial_number", ""),
            os_version=data.get("os_version", ""),
            role=DeviceRole(data.get("role", "other")),
            site=data.get("site", ""),
            rack=data.get("rack", ""),
            status=DeviceStatus(data.get("status", "active")),
            tags=data.get("tags", []),
            custom_fields=data.get("custom_fields", {}),
            last_seen=datetime.fromisoformat(data["last_seen"]) if data.get("last_seen") else None,
            last_backup=datetime.fromisoformat(data["last_backup"]) if data.get("last_backup") else None,
            credential_id=data.get("credential_id", "default")
        )


class CredentialVault:
    """
    Secure credential storage using Fernet encryption.
    Credentials are encrypted at rest and decrypted only when needed.
    """
    
    def __init__(self, vault_path: str = "./credentials.vault", master_password: str = None):
        self.vault_path = Path(vault_path)
        self._credentials: dict[str, DeviceCredential] = {}
        self._fernet = None
        
        if master_password:
            self._init_encryption(master_password)
        
        if self.vault_path.exists():
            self._load_vault()
    
    def _init_encryption(self, master_password: str):
        """Initialize Fernet encryption with master password"""
        # Derive key from password
        salt = b"network_agents_salt"  # In production: Use random salt stored separately
        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt,
            iterations=100000,
        )
        key = base64.urlsafe_b64encode(kdf.derive(master_password.encode()))
        self._fernet = Fernet(key)
    
    def _load_vault(self):
        """Load credentials from encrypted vault"""
        if not self._fernet:
            logger.warning("Cannot load vault without master password")
            return
        
        try:
            with open(self.vault_path, "rb") as f:
                encrypted_data = f.read()
            
            decrypted = self._fernet.decrypt(encrypted_data)
            data = json.loads(decrypted.decode())
            
            for cred_id, cred_data in data.items():
                self._credentials[cred_id] = DeviceCredential(**cred_data)
            
            logger.info(f"Loaded {len(self._credentials)} credential sets")
        
        except Exception as e:
            logger.error(f"Failed to load vault: {e}")
    
    def _save_vault(self):
        """Save credentials to encrypted vault"""
        if not self._fernet:
            raise ValueError("Cannot save vault without master password")
        
        data = {
            cred_id: {
                "username": cred.username,
                "password": cred.password,
                "enable_secret": cred.enable_secret,
                "ssh_key_path": cred.ssh_key_path,
                "snmp_community": cred.snmp_community,
                "snmp_v3_user": cred.snmp_v3_user,
                "snmp_v3_auth": cred.snmp_v3_auth,
                "snmp_v3_priv": cred.snmp_v3_priv,
            }
            for cred_id, cred in self._credentials.items()
        }
        
        encrypted = self._fernet.encrypt(json.dumps(data).encode())
        
        with open(self.vault_path, "wb") as f:
            f.write(encrypted)
        
        logger.info("Credential vault saved")
    
    def add_credential(self, cred_id: str, credential: DeviceCredential):
        """Add or update a credential set"""
        self._credentials[cred_id] = credential
        self._save_vault()
    
    def get_credential(self, cred_id: str) -> Optional[DeviceCredential]:
        """Get a credential set by ID"""
        return self._credentials.get(cred_id)
    
    def delete_credential(self, cred_id: str):
        """Delete a credential set"""
        if cred_id in self._credentials:
            del self._credentials[cred_id]
            self._save_vault()
    
    def list_credentials(self) -> list[str]:
        """List all credential set IDs"""
        return list(self._credentials.keys())


class DeviceInventory:
    """
    Manages device inventory with persistence.
    Integrates with credential vault for secure credential retrieval.
    """
    
    def __init__(
        self, 
        inventory_path: str = "./inventory.yml",
        credential_vault: CredentialVault = None
    ):
        self.inventory_path = Path(inventory_path)
        self.devices: dict[str, Device] = {}
        self.credential_vault = credential_vault
        
        if self.inventory_path.exists():
            self._load_inventory()
    
    def _load_inventory(self):
        """Load inventory from YAML file"""
        try:
            with open(self.inventory_path) as f:
                data = yaml.safe_load(f)
            
            for device_data in data.get("devices", []):
                device = Device.from_dict(device_data)
                self.devices[device.hostname] = device
            
            logger.info(f"Loaded {len(self.devices)} devices")
        
        except Exception as e:
            logger.error(f"Failed to load inventory: {e}")
    
    def _save_inventory(self):
        """Save inventory to YAML file"""
        data = {
            "devices": [d.to_dict() for d in self.devices.values()]
        }
        
        with open(self.inventory_path, "w") as f:
            yaml.dump(data, f, default_flow_style=False)
        
        logger.info("Inventory saved")
    
    def add_device(self, device: Device):
        """Add or update a device"""
        self.devices[device.hostname] = device
        self._save_inventory()
    
    def get_device(self, hostname: str) -> Optional[Device]:
        """Get a device by hostname"""
        return self.devices.get(hostname)
    
    def delete_device(self, hostname: str):
        """Delete a device"""
        if hostname in self.devices:
            del self.devices[hostname]
            self._save_inventory()
    
    def search(
        self,
        role: DeviceRole = None,
        vendor: str = None,
        site: str = None,
        status: DeviceStatus = None,
        tags: list[str] = None,
        device_type: str = None
    ) -> list[Device]:
        """Search devices with filters"""
        results = list(self.devices.values())
        
        if role:
            results = [d for d in results if d.role == role]
        
        if vendor:
            results = [d for d in results if d.vendor.lower() == vendor.lower()]
        
        if site:
            results = [d for d in results if d.site.lower() == site.lower()]
        
        if status:
            results = [d for d in results if d.status == status]
        
        if tags:
            results = [d for d in results if any(t in d.tags for t in tags)]
        
        if device_type:
            results = [d for d in results if d.device_type == device_type]
        
        return results
    
    def get_connection_params(self, hostname: str) -> Optional[dict]:
        """Get Netmiko connection parameters for a device"""
        device = self.get_device(hostname)
        if not device:
            return None
        
        params = {
            "device_type": device.device_type,
            "host": device.ip_address,
        }
        
        # Get credentials
        if self.credential_vault:
            cred = self.credential_vault.get_credential(device.credential_id)
            if cred:
                params["username"] = cred.username
                params["password"] = cred.password
                if cred.enable_secret:
                    params["secret"] = cred.enable_secret
                if cred.ssh_key_path:
                    params["use_keys"] = True
                    params["key_file"] = cred.ssh_key_path
        
        return params
    
    def get_all_hostnames(self) -> list[str]:
        """Get list of all device hostnames"""
        return list(self.devices.keys())
    
    def get_by_role(self, role: DeviceRole) -> list[Device]:
        """Get all devices with a specific role"""
        return [d for d in self.devices.values() if d.role == role]
    
    def get_by_site(self, site: str) -> list[Device]:
        """Get all devices at a specific site"""
        return [d for d in self.devices.values() if d.site.lower() == site.lower()]
    
    def update_last_seen(self, hostname: str, timestamp: datetime = None):
        """Update last_seen timestamp for a device"""
        device = self.get_device(hostname)
        if device:
            device.last_seen = timestamp or datetime.now()
            self._save_inventory()
    
    def update_status(self, hostname: str, status: DeviceStatus):
        """Update device status"""
        device = self.get_device(hostname)
        if device:
            device.status = status
            self._save_inventory()
    
    def export_csv(self, output_path: str):
        """Export inventory to CSV"""
        import csv
        
        with open(output_path, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow([
                "hostname", "ip_address", "device_type", "vendor", "model",
                "role", "site", "status", "tags"
            ])
            
            for device in self.devices.values():
                writer.writerow([
                    device.hostname,
                    device.ip_address,
                    device.device_type,
                    device.vendor,
                    device.model,
                    device.role.value,
                    device.site,
                    device.status.value,
                    ",".join(device.tags)
                ])
    
    def import_csv(self, input_path: str):
        """Import inventory from CSV"""
        import csv
        
        with open(input_path, newline="") as f:
            reader = csv.DictReader(f)
            
            for row in reader:
                device = Device(
                    hostname=row["hostname"],
                    ip_address=row["ip_address"],
                    device_type=row["device_type"],
                    vendor=row["vendor"],
                    model=row.get("model", ""),
                    role=DeviceRole(row.get("role", "other")),
                    site=row.get("site", ""),
                    status=DeviceStatus(row.get("status", "active")),
                    tags=row.get("tags", "").split(",") if row.get("tags") else []
                )
                self.add_device(device)


# Device groups for batch operations
@dataclass
class DeviceGroup:
    name: str
    description: str
    devices: list[str]  # List of hostnames
    tags: list[str] = field(default_factory=list)


class DeviceGroupManager:
    """Manages device groups for batch operations"""
    
    def __init__(self, groups_path: str = "./groups.yml"):
        self.groups_path = Path(groups_path)
        self.groups: dict[str, DeviceGroup] = {}
        
        if self.groups_path.exists():
            self._load_groups()
    
    def _load_groups(self):
        with open(self.groups_path) as f:
            data = yaml.safe_load(f) or {}
        
        for name, group_data in data.get("groups", {}).items():
            self.groups[name] = DeviceGroup(
                name=name,
                description=group_data.get("description", ""),
                devices=group_data.get("devices", []),
                tags=group_data.get("tags", [])
            )
    
    def _save_groups(self):
        data = {
            "groups": {
                name: {
                    "description": g.description,
                    "devices": g.devices,
                    "tags": g.tags
                }
                for name, g in self.groups.items()
            }
        }
        
        with open(self.groups_path, "w") as f:
            yaml.dump(data, f, default_flow_style=False)
    
    def create_group(self, name: str, description: str = "", devices: list[str] = None):
        """Create a new device group"""
        self.groups[name] = DeviceGroup(
            name=name,
            description=description,
            devices=devices or []
        )
        self._save_groups()
    
    def add_to_group(self, group_name: str, hostname: str):
        """Add a device to a group"""
        if group_name in self.groups:
            if hostname not in self.groups[group_name].devices:
                self.groups[group_name].devices.append(hostname)
                self._save_groups()
    
    def remove_from_group(self, group_name: str, hostname: str):
        """Remove a device from a group"""
        if group_name in self.groups:
            if hostname in self.groups[group_name].devices:
                self.groups[group_name].devices.remove(hostname)
                self._save_groups()
    
    def get_group_devices(self, group_name: str) -> list[str]:
        """Get all devices in a group"""
        if group_name in self.groups:
            return self.groups[group_name].devices
        return []
    
    def delete_group(self, group_name: str):
        """Delete a group"""
        if group_name in self.groups:
            del self.groups[group_name]
            self._save_groups()
