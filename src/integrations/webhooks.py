"""
Webhook and Notification Integrations
Supports Slack, PagerDuty, MS Teams, and generic webhooks
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, Any
from enum import Enum
import asyncio
import aiohttp
import json
import hmac
import hashlib
import logging

logger = logging.getLogger(__name__)


class NotificationChannel(Enum):
    SLACK = "slack"
    PAGERDUTY = "pagerduty"
    MSTEAMS = "msteams"
    WEBHOOK = "webhook"
    EMAIL = "email"


class NotificationSeverity(Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


@dataclass
class NotificationConfig:
    channel: NotificationChannel
    name: str
    enabled: bool = True
    url: Optional[str] = None
    api_key: Optional[str] = None
    secret: Optional[str] = None
    routing_key: Optional[str] = None  # PagerDuty
    channel_id: Optional[str] = None   # Slack channel
    min_severity: NotificationSeverity = NotificationSeverity.INFO
    rate_limit_seconds: int = 60
    custom_headers: dict = field(default_factory=dict)


@dataclass
class Notification:
    title: str
    message: str
    severity: NotificationSeverity
    source: str
    timestamp: datetime = field(default_factory=datetime.now)
    details: dict = field(default_factory=dict)
    dedup_key: Optional[str] = None
    links: list[dict] = field(default_factory=list)
    

class SlackNotifier:
    """Slack webhook integration"""
    
    def __init__(self, config: NotificationConfig):
        self.config = config
        self.last_sent: dict[str, datetime] = {}
    
    async def send(self, notification: Notification) -> dict:
        if not self.config.enabled:
            return {"status": "disabled"}
        
        # Rate limiting
        dedup_key = notification.dedup_key or notification.title
        if dedup_key in self.last_sent:
            elapsed = (datetime.now() - self.last_sent[dedup_key]).total_seconds()
            if elapsed < self.config.rate_limit_seconds:
                return {"status": "rate_limited", "retry_after": self.config.rate_limit_seconds - elapsed}
        
        # Build Slack message
        color = {
            NotificationSeverity.CRITICAL: "#FF0000",
            NotificationSeverity.HIGH: "#FF6600",
            NotificationSeverity.MEDIUM: "#FFCC00",
            NotificationSeverity.LOW: "#0066FF",
            NotificationSeverity.INFO: "#00CC00",
        }.get(notification.severity, "#808080")
        
        payload = {
            "attachments": [
                {
                    "color": color,
                    "title": notification.title,
                    "text": notification.message,
                    "fields": [
                        {"title": "Severity", "value": notification.severity.value, "short": True},
                        {"title": "Source", "value": notification.source, "short": True},
                    ],
                    "footer": "Network Agents",
                    "ts": int(notification.timestamp.timestamp())
                }
            ]
        }
        
        # Add details as fields
        for key, value in notification.details.items():
            payload["attachments"][0]["fields"].append({
                "title": key,
                "value": str(value),
                "short": True
            })
        
        # Add action buttons for links
        if notification.links:
            payload["attachments"][0]["actions"] = [
                {"type": "button", "text": link.get("text", "View"), "url": link.get("url")}
                for link in notification.links[:5]
            ]
        
        # Send to Slack
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    self.config.url,
                    json=payload,
                    headers={"Content-Type": "application/json"}
                ) as response:
                    self.last_sent[dedup_key] = datetime.now()
                    
                    if response.status == 200:
                        return {"status": "sent", "channel": "slack"}
                    else:
                        text = await response.text()
                        return {"status": "error", "error": text}
        
        except Exception as e:
            logger.error(f"Slack notification failed: {e}")
            return {"status": "error", "error": str(e)}


class PagerDutyNotifier:
    """PagerDuty Events API v2 integration"""
    
    EVENTS_URL = "https://events.pagerduty.com/v2/enqueue"
    
    def __init__(self, config: NotificationConfig):
        self.config = config
    
    async def send(self, notification: Notification) -> dict:
        if not self.config.enabled:
            return {"status": "disabled"}
        
        # Map severity to PagerDuty severity
        pd_severity = {
            NotificationSeverity.CRITICAL: "critical",
            NotificationSeverity.HIGH: "error",
            NotificationSeverity.MEDIUM: "warning",
            NotificationSeverity.LOW: "info",
            NotificationSeverity.INFO: "info",
        }.get(notification.severity, "info")
        
        # Build PagerDuty event
        payload = {
            "routing_key": self.config.routing_key,
            "event_action": "trigger",
            "dedup_key": notification.dedup_key or f"netops-{notification.title}",
            "payload": {
                "summary": f"[{notification.severity.value.upper()}] {notification.title}",
                "source": notification.source,
                "severity": pd_severity,
                "timestamp": notification.timestamp.isoformat(),
                "custom_details": {
                    "message": notification.message,
                    **notification.details
                }
            }
        }
        
        # Add links
        if notification.links:
            payload["links"] = [
                {"href": link.get("url"), "text": link.get("text", "View")}
                for link in notification.links[:5]
            ]
        
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    self.EVENTS_URL,
                    json=payload,
                    headers={"Content-Type": "application/json"}
                ) as response:
                    result = await response.json()
                    
                    if response.status == 202:
                        return {"status": "sent", "channel": "pagerduty", "dedup_key": result.get("dedup_key")}
                    else:
                        return {"status": "error", "error": result}
        
        except Exception as e:
            logger.error(f"PagerDuty notification failed: {e}")
            return {"status": "error", "error": str(e)}
    
    async def resolve(self, dedup_key: str) -> dict:
        """Resolve a PagerDuty incident"""
        payload = {
            "routing_key": self.config.routing_key,
            "event_action": "resolve",
            "dedup_key": dedup_key
        }
        
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    self.EVENTS_URL,
                    json=payload,
                    headers={"Content-Type": "application/json"}
                ) as response:
                    if response.status == 202:
                        return {"status": "resolved", "dedup_key": dedup_key}
                    else:
                        result = await response.json()
                        return {"status": "error", "error": result}
        
        except Exception as e:
            return {"status": "error", "error": str(e)}


class MSTeamsNotifier:
    """Microsoft Teams webhook integration"""
    
    def __init__(self, config: NotificationConfig):
        self.config = config
    
    async def send(self, notification: Notification) -> dict:
        if not self.config.enabled:
            return {"status": "disabled"}
        
        # Map severity to Teams theme color
        theme_color = {
            NotificationSeverity.CRITICAL: "FF0000",
            NotificationSeverity.HIGH: "FF6600",
            NotificationSeverity.MEDIUM: "FFCC00",
            NotificationSeverity.LOW: "0066FF",
            NotificationSeverity.INFO: "00CC00",
        }.get(notification.severity, "808080")
        
        # Build Teams Adaptive Card
        payload = {
            "@type": "MessageCard",
            "@context": "http://schema.org/extensions",
            "themeColor": theme_color,
            "summary": notification.title,
            "sections": [
                {
                    "activityTitle": notification.title,
                    "activitySubtitle": f"Severity: {notification.severity.value.upper()}",
                    "activityImage": "",
                    "facts": [
                        {"name": "Source", "value": notification.source},
                        {"name": "Time", "value": notification.timestamp.strftime("%Y-%m-%d %H:%M:%S UTC")},
                    ],
                    "text": notification.message,
                    "markdown": True
                }
            ]
        }
        
        # Add details as facts
        for key, value in notification.details.items():
            payload["sections"][0]["facts"].append({
                "name": key,
                "value": str(value)
            })
        
        # Add action buttons
        if notification.links:
            payload["potentialAction"] = [
                {
                    "@type": "OpenUri",
                    "name": link.get("text", "View"),
                    "targets": [{"os": "default", "uri": link.get("url")}]
                }
                for link in notification.links[:5]
            ]
        
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    self.config.url,
                    json=payload,
                    headers={"Content-Type": "application/json"}
                ) as response:
                    if response.status == 200:
                        return {"status": "sent", "channel": "msteams"}
                    else:
                        text = await response.text()
                        return {"status": "error", "error": text}
        
        except Exception as e:
            logger.error(f"MS Teams notification failed: {e}")
            return {"status": "error", "error": str(e)}


class GenericWebhookNotifier:
    """Generic webhook with HMAC signing support"""
    
    def __init__(self, config: NotificationConfig):
        self.config = config
    
    def _sign_payload(self, payload: str) -> str:
        """Generate HMAC signature for payload"""
        if not self.config.secret:
            return ""
        
        signature = hmac.new(
            self.config.secret.encode(),
            payload.encode(),
            hashlib.sha256
        ).hexdigest()
        
        return f"sha256={signature}"
    
    async def send(self, notification: Notification) -> dict:
        if not self.config.enabled:
            return {"status": "disabled"}
        
        payload = {
            "event": "notification",
            "timestamp": notification.timestamp.isoformat(),
            "severity": notification.severity.value,
            "title": notification.title,
            "message": notification.message,
            "source": notification.source,
            "details": notification.details,
            "dedup_key": notification.dedup_key,
            "links": notification.links
        }
        
        payload_str = json.dumps(payload)
        
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "NetworkAgents/1.0",
            **self.config.custom_headers
        }
        
        # Add signature if secret is configured
        if self.config.secret:
            headers["X-Signature"] = self._sign_payload(payload_str)
        
        # Add API key if configured
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    self.config.url,
                    data=payload_str,
                    headers=headers,
                    timeout=aiohttp.ClientTimeout(total=30)
                ) as response:
                    if response.status in (200, 201, 202, 204):
                        return {"status": "sent", "channel": "webhook", "status_code": response.status}
                    else:
                        text = await response.text()
                        return {"status": "error", "error": text, "status_code": response.status}
        
        except Exception as e:
            logger.error(f"Webhook notification failed: {e}")
            return {"status": "error", "error": str(e)}


class NotificationManager:
    """
    Central notification manager.
    Routes notifications to configured channels based on severity and rules.
    """
    
    def __init__(self):
        self.channels: dict[str, Any] = {}
        self.configs: dict[str, NotificationConfig] = {}
    
    def add_channel(self, config: NotificationConfig):
        """Add a notification channel"""
        self.configs[config.name] = config
        
        if config.channel == NotificationChannel.SLACK:
            self.channels[config.name] = SlackNotifier(config)
        elif config.channel == NotificationChannel.PAGERDUTY:
            self.channels[config.name] = PagerDutyNotifier(config)
        elif config.channel == NotificationChannel.MSTEAMS:
            self.channels[config.name] = MSTeamsNotifier(config)
        elif config.channel == NotificationChannel.WEBHOOK:
            self.channels[config.name] = GenericWebhookNotifier(config)
        
        logger.info(f"Added notification channel: {config.name} ({config.channel.value})")
    
    def remove_channel(self, name: str):
        """Remove a notification channel"""
        if name in self.channels:
            del self.channels[name]
            del self.configs[name]
    
    async def notify(
        self,
        notification: Notification,
        channels: list[str] = None
    ) -> dict[str, dict]:
        """
        Send notification to specified channels or all applicable channels.
        
        Args:
            notification: The notification to send
            channels: Specific channel names, or None for all applicable
        
        Returns:
            Dict of channel name -> result
        """
        results = {}
        
        target_channels = channels or list(self.channels.keys())
        
        tasks = []
        channel_names = []
        
        for name in target_channels:
            if name not in self.channels:
                results[name] = {"status": "error", "error": "Channel not found"}
                continue
            
            config = self.configs[name]
            
            # Check severity threshold
            severity_order = [
                NotificationSeverity.INFO,
                NotificationSeverity.LOW,
                NotificationSeverity.MEDIUM,
                NotificationSeverity.HIGH,
                NotificationSeverity.CRITICAL
            ]
            
            if severity_order.index(notification.severity) < severity_order.index(config.min_severity):
                results[name] = {"status": "skipped", "reason": "below_severity_threshold"}
                continue
            
            tasks.append(self.channels[name].send(notification))
            channel_names.append(name)
        
        # Send notifications concurrently
        if tasks:
            task_results = await asyncio.gather(*tasks, return_exceptions=True)
            
            for name, result in zip(channel_names, task_results):
                if isinstance(result, Exception):
                    results[name] = {"status": "error", "error": str(result)}
                else:
                    results[name] = result
        
        return results
    
    async def notify_all(self, notification: Notification) -> dict[str, dict]:
        """Send notification to all enabled channels"""
        return await self.notify(notification, channels=None)


# Convenience functions
async def send_alert(
    title: str,
    message: str,
    severity: NotificationSeverity = NotificationSeverity.MEDIUM,
    source: str = "network-agents",
    details: dict = None,
    manager: NotificationManager = None
) -> dict:
    """Quick function to send an alert"""
    notification = Notification(
        title=title,
        message=message,
        severity=severity,
        source=source,
        details=details or {}
    )
    
    if manager:
        return await manager.notify_all(notification)
    
    return {"status": "no_manager"}


# Pre-built notification templates
class NotificationTemplates:
    """Pre-built notification templates for common events"""
    
    @staticmethod
    def compliance_violation(
        device: str,
        rule_id: str,
        severity: str,
        description: str,
        remediation: str = None
    ) -> Notification:
        return Notification(
            title=f"Compliance Violation: {rule_id}",
            message=f"Device {device} failed compliance check: {description}",
            severity=NotificationSeverity(severity),
            source=device,
            details={
                "rule_id": rule_id,
                "device": device,
                "remediation": remediation or "See compliance report"
            },
            dedup_key=f"compliance-{device}-{rule_id}"
        )
    
    @staticmethod
    def device_unreachable(device: str, ip: str, last_seen: datetime = None) -> Notification:
        return Notification(
            title=f"Device Unreachable: {device}",
            message=f"Cannot connect to {device} ({ip})",
            severity=NotificationSeverity.CRITICAL,
            source=device,
            details={
                "device": device,
                "ip_address": ip,
                "last_seen": last_seen.isoformat() if last_seen else "Unknown"
            },
            dedup_key=f"unreachable-{device}"
        )
    
    @staticmethod
    def change_executed(
        change_id: str,
        title: str,
        devices: list[str],
        status: str,
        executed_by: str = None
    ) -> Notification:
        return Notification(
            title=f"Change Executed: {change_id}",
            message=f"{title} - Status: {status}",
            severity=NotificationSeverity.INFO if status == "success" else NotificationSeverity.HIGH,
            source="change-agent",
            details={
                "change_id": change_id,
                "devices": ", ".join(devices),
                "status": status,
                "executed_by": executed_by or "system"
            },
            dedup_key=f"change-{change_id}"
        )
    
    @staticmethod
    def bgp_neighbor_down(device: str, neighbor_ip: str, asn: int) -> Notification:
        return Notification(
            title=f"BGP Neighbor Down: {neighbor_ip}",
            message=f"BGP session to AS{asn} ({neighbor_ip}) is down on {device}",
            severity=NotificationSeverity.HIGH,
            source=device,
            details={
                "device": device,
                "neighbor_ip": neighbor_ip,
                "remote_asn": asn
            },
            dedup_key=f"bgp-down-{device}-{neighbor_ip}"
        )
    
    @staticmethod
    def interface_flapping(device: str, interface: str, flap_count: int) -> Notification:
        return Notification(
            title=f"Interface Flapping: {device} {interface}",
            message=f"Interface {interface} on {device} has flapped {flap_count} times",
            severity=NotificationSeverity.MEDIUM,
            source=device,
            details={
                "device": device,
                "interface": interface,
                "flap_count": flap_count
            },
            dedup_key=f"flapping-{device}-{interface}"
        )
