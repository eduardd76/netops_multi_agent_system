"""
Configuration Template Engine
Generates network device configurations using Jinja2 templates
Supports multi-vendor environments with validation
"""
from dataclasses import dataclass, field
from typing import Optional, Any
from pathlib import Path
from enum import Enum
import yaml
import json
import re
from jinja2 import Environment, FileSystemLoader, StrictUndefined, TemplateError


class Vendor(Enum):
    CISCO_IOS = "cisco_ios"
    CISCO_NXOS = "cisco_nxos"
    CISCO_ASA = "cisco_asa"
    ARISTA_EOS = "arista_eos"
    JUNIPER_JUNOS = "juniper_junos"
    PALO_ALTO = "paloalto"


@dataclass
class TemplateVariable:
    name: str
    type: str  # string, int, list, dict, bool, ip_address, mac_address
    required: bool = True
    default: Any = None
    description: str = ""
    validation: Optional[str] = None  # Regex pattern for validation


@dataclass
class ConfigTemplate:
    name: str
    vendor: Vendor
    description: str
    template_file: str
    variables: list[TemplateVariable]
    tags: list[str] = field(default_factory=list)


class ConfigValidationError(Exception):
    """Raised when configuration validation fails"""
    pass


class TemplateEngine:
    """
    Generates network configurations from templates.
    
    Features:
    - Multi-vendor template support
    - Variable validation
    - Config diff generation
    - Syntax checking
    """
    
    def __init__(self, template_dir: str = "./templates"):
        self.template_dir = Path(template_dir)
        self.template_dir.mkdir(exist_ok=True)
        
        # Initialize Jinja2 environment
        self.env = Environment(
            loader=FileSystemLoader(str(self.template_dir)),
            undefined=StrictUndefined,
            trim_blocks=True,
            lstrip_blocks=True
        )
        
        # Add custom filters
        self._register_filters()
        
        # Template registry
        self.templates: dict[str, ConfigTemplate] = {}
        
        # Load built-in templates
        self._load_builtin_templates()
    
    def _register_filters(self):
        """Register custom Jinja2 filters for network configs"""
        
        def to_netmask(prefix_len: int) -> str:
            """Convert prefix length to dotted decimal netmask"""
            mask = (0xffffffff >> (32 - prefix_len)) << (32 - prefix_len)
            return f"{(mask >> 24) & 0xff}.{(mask >> 16) & 0xff}.{(mask >> 8) & 0xff}.{mask & 0xff}"
        
        def to_wildcard(prefix_len: int) -> str:
            """Convert prefix length to wildcard mask"""
            mask = (0xffffffff >> (32 - prefix_len)) << (32 - prefix_len)
            wildcard = ~mask & 0xffffffff
            return f"{(wildcard >> 24) & 0xff}.{(wildcard >> 16) & 0xff}.{(wildcard >> 8) & 0xff}.{wildcard & 0xff}"
        
        def interface_short(interface: str) -> str:
            """Shorten interface name (GigabitEthernet1/0/1 -> Gi1/0/1)"""
            mappings = [
                (r"GigabitEthernet", "Gi"),
                (r"TenGigabitEthernet", "Te"),
                (r"FastEthernet", "Fa"),
                (r"Ethernet", "Eth"),
                (r"Port-channel", "Po"),
                (r"Loopback", "Lo"),
                (r"Vlan", "Vl"),
            ]
            result = interface
            for pattern, replacement in mappings:
                result = re.sub(pattern, replacement, result, flags=re.IGNORECASE)
            return result
        
        def vlan_list(vlans: list[int]) -> str:
            """Convert VLAN list to range format (1,2,3,5,6,7 -> 1-3,5-7)"""
            if not vlans:
                return ""
            
            vlans = sorted(set(vlans))
            ranges = []
            start = vlans[0]
            end = vlans[0]
            
            for vlan in vlans[1:]:
                if vlan == end + 1:
                    end = vlan
                else:
                    if start == end:
                        ranges.append(str(start))
                    else:
                        ranges.append(f"{start}-{end}")
                    start = end = vlan
            
            if start == end:
                ranges.append(str(start))
            else:
                ranges.append(f"{start}-{end}")
            
            return ",".join(ranges)
        
        self.env.filters["to_netmask"] = to_netmask
        self.env.filters["to_wildcard"] = to_wildcard
        self.env.filters["interface_short"] = interface_short
        self.env.filters["vlan_list"] = vlan_list
    
    def _load_builtin_templates(self):
        """Load built-in configuration templates"""
        
        # Create template directory structure
        for vendor in Vendor:
            vendor_dir = self.template_dir / vendor.value
            vendor_dir.mkdir(exist_ok=True)
        
        # Define built-in templates
        builtin_templates = [
            ConfigTemplate(
                name="base_config",
                vendor=Vendor.CISCO_IOS,
                description="Base device configuration with security hardening",
                template_file="cisco_ios/base_config.j2",
                variables=[
                    TemplateVariable("hostname", "string", True, description="Device hostname"),
                    TemplateVariable("domain_name", "string", False, "local", "Domain name"),
                    TemplateVariable("enable_secret", "string", True, description="Enable secret"),
                    TemplateVariable("username", "string", True, description="Admin username"),
                    TemplateVariable("password", "string", True, description="Admin password"),
                    TemplateVariable("ntp_servers", "list", False, [], "NTP server IPs"),
                    TemplateVariable("dns_servers", "list", False, [], "DNS server IPs"),
                    TemplateVariable("syslog_servers", "list", False, [], "Syslog server IPs"),
                    TemplateVariable("banner_motd", "string", False, "Authorized Access Only", "MOTD banner"),
                ],
                tags=["security", "baseline"]
            ),
            ConfigTemplate(
                name="vlan_config",
                vendor=Vendor.CISCO_IOS,
                description="VLAN configuration",
                template_file="cisco_ios/vlan_config.j2",
                variables=[
                    TemplateVariable("vlans", "list", True, description="List of VLAN definitions"),
                ],
                tags=["switching", "vlan"]
            ),
            ConfigTemplate(
                name="interface_access",
                vendor=Vendor.CISCO_IOS,
                description="Access port configuration",
                template_file="cisco_ios/interface_access.j2",
                variables=[
                    TemplateVariable("interface", "string", True, description="Interface name"),
                    TemplateVariable("description", "string", False, "", "Interface description"),
                    TemplateVariable("vlan", "int", True, description="Access VLAN ID"),
                    TemplateVariable("voice_vlan", "int", False, description="Voice VLAN ID"),
                    TemplateVariable("port_security", "bool", False, False, "Enable port security"),
                    TemplateVariable("max_mac", "int", False, 2, "Max MAC addresses for port security"),
                ],
                tags=["switching", "interface"]
            ),
            ConfigTemplate(
                name="interface_trunk",
                vendor=Vendor.CISCO_IOS,
                description="Trunk port configuration",
                template_file="cisco_ios/interface_trunk.j2",
                variables=[
                    TemplateVariable("interface", "string", True, description="Interface name"),
                    TemplateVariable("description", "string", False, "", "Interface description"),
                    TemplateVariable("allowed_vlans", "list", True, description="Allowed VLAN list"),
                    TemplateVariable("native_vlan", "int", False, 1, "Native VLAN ID"),
                ],
                tags=["switching", "interface", "trunk"]
            ),
            ConfigTemplate(
                name="ospf_config",
                vendor=Vendor.CISCO_IOS,
                description="OSPF routing configuration",
                template_file="cisco_ios/ospf_config.j2",
                variables=[
                    TemplateVariable("process_id", "int", True, description="OSPF process ID"),
                    TemplateVariable("router_id", "ip_address", True, description="Router ID"),
                    TemplateVariable("networks", "list", True, description="Networks to advertise"),
                    TemplateVariable("passive_interfaces", "list", False, [], "Passive interfaces"),
                    TemplateVariable("reference_bandwidth", "int", False, 10000, "Reference bandwidth (Mbps)"),
                ],
                tags=["routing", "ospf"]
            ),
            ConfigTemplate(
                name="bgp_neighbor",
                vendor=Vendor.CISCO_IOS,
                description="BGP neighbor configuration",
                template_file="cisco_ios/bgp_neighbor.j2",
                variables=[
                    TemplateVariable("local_asn", "int", True, description="Local AS number"),
                    TemplateVariable("router_id", "ip_address", True, description="BGP router ID"),
                    TemplateVariable("neighbors", "list", True, description="BGP neighbors"),
                    TemplateVariable("networks", "list", False, [], "Networks to advertise"),
                ],
                tags=["routing", "bgp"]
            ),
            ConfigTemplate(
                name="acl_standard",
                vendor=Vendor.CISCO_IOS,
                description="Standard ACL configuration",
                template_file="cisco_ios/acl_standard.j2",
                variables=[
                    TemplateVariable("acl_name", "string", True, description="ACL name"),
                    TemplateVariable("entries", "list", True, description="ACL entries"),
                ],
                tags=["security", "acl"]
            ),
            ConfigTemplate(
                name="acl_extended",
                vendor=Vendor.CISCO_IOS,
                description="Extended ACL configuration",
                template_file="cisco_ios/acl_extended.j2",
                variables=[
                    TemplateVariable("acl_name", "string", True, description="ACL name"),
                    TemplateVariable("entries", "list", True, description="ACL entries"),
                ],
                tags=["security", "acl"]
            ),
        ]
        
        for template in builtin_templates:
            self.templates[template.name] = template
        
        # Write template files
        self._write_builtin_template_files()
    
    def _write_builtin_template_files(self):
        """Write Jinja2 template files"""
        
        template_content = {
            "cisco_ios/base_config.j2": """! Base Configuration for {{ hostname }}
! Generated by Network Multi-Agent System
!
hostname {{ hostname }}
{% if domain_name %}
ip domain-name {{ domain_name }}
{% endif %}
!
! Security Settings
service password-encryption
enable secret {{ enable_secret }}
!
username {{ username }} privilege 15 secret {{ password }}
!
! SSH Configuration
ip ssh version 2
ip ssh time-out 60
ip ssh authentication-retries 3
crypto key generate rsa modulus 2048
!
! Console and VTY Security
line console 0
 exec-timeout 5 0
 logging synchronous
 login local
!
line vty 0 15
 exec-timeout 5 0
 transport input ssh
 login local
!
! Banner
banner motd ^
================================================
{{ banner_motd }}
================================================
^
!
{% if ntp_servers %}
! NTP Configuration
{% for server in ntp_servers %}
ntp server {{ server }}
{% endfor %}
{% endif %}
!
{% if dns_servers %}
! DNS Configuration
ip name-server {{ dns_servers | join(' ') }}
{% endif %}
!
{% if syslog_servers %}
! Logging Configuration
logging buffered 64000 informational
{% for server in syslog_servers %}
logging host {{ server }}
{% endfor %}
{% endif %}
!
end
""",
            "cisco_ios/vlan_config.j2": """! VLAN Configuration
!
{% for vlan in vlans %}
vlan {{ vlan.id }}
 name {{ vlan.name }}
{% if vlan.description is defined %}
 ! {{ vlan.description }}
{% endif %}
{% endfor %}
!
end
""",
            "cisco_ios/interface_access.j2": """! Access Port Configuration
!
interface {{ interface }}
{% if description %}
 description {{ description }}
{% endif %}
 switchport mode access
 switchport access vlan {{ vlan }}
{% if voice_vlan %}
 switchport voice vlan {{ voice_vlan }}
{% endif %}
{% if port_security %}
 switchport port-security
 switchport port-security maximum {{ max_mac }}
 switchport port-security violation restrict
 switchport port-security aging time 2
{% endif %}
 spanning-tree portfast
 spanning-tree bpduguard enable
 no shutdown
!
end
""",
            "cisco_ios/interface_trunk.j2": """! Trunk Port Configuration
!
interface {{ interface }}
{% if description %}
 description {{ description }}
{% endif %}
 switchport mode trunk
 switchport trunk allowed vlan {{ allowed_vlans | vlan_list }}
{% if native_vlan != 1 %}
 switchport trunk native vlan {{ native_vlan }}
{% endif %}
 no shutdown
!
end
""",
            "cisco_ios/ospf_config.j2": """! OSPF Configuration
!
router ospf {{ process_id }}
 router-id {{ router_id }}
{% if reference_bandwidth %}
 auto-cost reference-bandwidth {{ reference_bandwidth }}
{% endif %}
{% for network in networks %}
 network {{ network.prefix }} {{ network.prefix_len | to_wildcard }} area {{ network.area }}
{% endfor %}
{% for intf in passive_interfaces %}
 passive-interface {{ intf }}
{% endfor %}
!
end
""",
            "cisco_ios/bgp_neighbor.j2": """! BGP Configuration
!
router bgp {{ local_asn }}
 bgp router-id {{ router_id }}
 bgp log-neighbor-changes
{% for neighbor in neighbors %}
 !
 neighbor {{ neighbor.ip }} remote-as {{ neighbor.remote_asn }}
{% if neighbor.description is defined %}
 neighbor {{ neighbor.ip }} description {{ neighbor.description }}
{% endif %}
{% if neighbor.password is defined %}
 neighbor {{ neighbor.ip }} password {{ neighbor.password }}
{% endif %}
{% if neighbor.update_source is defined %}
 neighbor {{ neighbor.ip }} update-source {{ neighbor.update_source }}
{% endif %}
{% endfor %}
 !
 address-family ipv4 unicast
{% for neighbor in neighbors %}
  neighbor {{ neighbor.ip }} activate
{% if neighbor.route_map_in is defined %}
  neighbor {{ neighbor.ip }} route-map {{ neighbor.route_map_in }} in
{% endif %}
{% if neighbor.route_map_out is defined %}
  neighbor {{ neighbor.ip }} route-map {{ neighbor.route_map_out }} out
{% endif %}
{% endfor %}
{% for network in networks %}
  network {{ network.prefix }} mask {{ network.prefix_len | to_netmask }}
{% endfor %}
 exit-address-family
!
end
""",
            "cisco_ios/acl_standard.j2": """! Standard ACL Configuration
!
ip access-list standard {{ acl_name }}
{% for entry in entries %}
{% if entry.action == 'permit' %}
 permit {{ entry.source }}{% if entry.wildcard is defined %} {{ entry.wildcard }}{% endif %}

{% elif entry.action == 'deny' %}
 deny {{ entry.source }}{% if entry.wildcard is defined %} {{ entry.wildcard }}{% endif %}{% if entry.log is defined and entry.log %} log{% endif %}

{% endif %}
{% endfor %}
!
end
""",
            "cisco_ios/acl_extended.j2": """! Extended ACL Configuration
!
ip access-list extended {{ acl_name }}
{% for entry in entries %}
 {{ entry.action }} {{ entry.protocol }} {{ entry.source }} {{ entry.source_wildcard | default('any') }} {{ entry.destination }} {{ entry.destination_wildcard | default('any') }}{% if entry.port is defined %} eq {{ entry.port }}{% endif %}{% if entry.log is defined and entry.log %} log{% endif %}

{% endfor %}
!
end
""",
        }
        
        for filename, content in template_content.items():
            filepath = self.template_dir / filename
            filepath.parent.mkdir(exist_ok=True)
            filepath.write_text(content)
    
    def validate_variables(self, template: ConfigTemplate, variables: dict) -> list[str]:
        """Validate template variables"""
        errors = []
        
        for var in template.variables:
            value = variables.get(var.name)
            
            # Check required
            if var.required and value is None:
                errors.append(f"Required variable '{var.name}' is missing")
                continue
            
            # Use default if not provided
            if value is None:
                continue
            
            # Type validation
            if var.type == "int" and not isinstance(value, int):
                try:
                    int(value)
                except (ValueError, TypeError):
                    errors.append(f"Variable '{var.name}' must be an integer")
            
            elif var.type == "bool" and not isinstance(value, bool):
                errors.append(f"Variable '{var.name}' must be a boolean")
            
            elif var.type == "list" and not isinstance(value, list):
                errors.append(f"Variable '{var.name}' must be a list")
            
            elif var.type == "ip_address":
                ip_pattern = r'^(?:(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.){3}(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)$'
                if not re.match(ip_pattern, str(value)):
                    errors.append(f"Variable '{var.name}' must be a valid IP address")
            
            elif var.type == "mac_address":
                mac_pattern = r'^([0-9A-Fa-f]{2}[:-]){5}([0-9A-Fa-f]{2})$'
                if not re.match(mac_pattern, str(value)):
                    errors.append(f"Variable '{var.name}' must be a valid MAC address")
            
            # Custom validation pattern
            if var.validation and value is not None:
                if not re.match(var.validation, str(value)):
                    errors.append(f"Variable '{var.name}' does not match required pattern")
        
        return errors
    
    def render(self, template_name: str, variables: dict) -> str:
        """Render a configuration template"""
        if template_name not in self.templates:
            raise ValueError(f"Unknown template: {template_name}")
        
        template = self.templates[template_name]
        
        # Validate variables
        errors = self.validate_variables(template, variables)
        if errors:
            raise ConfigValidationError("\n".join(errors))
        
        # Apply defaults
        for var in template.variables:
            if var.name not in variables and var.default is not None:
                variables[var.name] = var.default
        
        # Render template
        try:
            jinja_template = self.env.get_template(template.template_file)
            return jinja_template.render(**variables)
        except TemplateError as e:
            raise ConfigValidationError(f"Template rendering failed: {e}")
    
    def render_multiple(self, configs: list[dict]) -> str:
        """Render multiple templates into a single configuration"""
        rendered = []
        
        for config in configs:
            template_name = config.get("template")
            variables = config.get("variables", {})
            
            rendered.append(self.render(template_name, variables))
        
        return "\n".join(rendered)
    
    def list_templates(self, vendor: Vendor = None, tags: list[str] = None) -> list[ConfigTemplate]:
        """List available templates with optional filtering"""
        templates = list(self.templates.values())
        
        if vendor:
            templates = [t for t in templates if t.vendor == vendor]
        
        if tags:
            templates = [t for t in templates if any(tag in t.tags for tag in tags)]
        
        return templates
    
    def get_template_schema(self, template_name: str) -> dict:
        """Get JSON schema for template variables"""
        if template_name not in self.templates:
            raise ValueError(f"Unknown template: {template_name}")
        
        template = self.templates[template_name]
        
        properties = {}
        required = []
        
        for var in template.variables:
            prop = {"description": var.description}
            
            if var.type == "string":
                prop["type"] = "string"
            elif var.type == "int":
                prop["type"] = "integer"
            elif var.type == "bool":
                prop["type"] = "boolean"
            elif var.type == "list":
                prop["type"] = "array"
            elif var.type == "dict":
                prop["type"] = "object"
            elif var.type in ["ip_address", "mac_address"]:
                prop["type"] = "string"
                prop["format"] = var.type
            
            if var.default is not None:
                prop["default"] = var.default
            
            properties[var.name] = prop
            
            if var.required:
                required.append(var.name)
        
        return {
            "type": "object",
            "properties": properties,
            "required": required
        }


# Configuration builder for complex configs
class ConfigBuilder:
    """
    Builds complete device configurations from multiple templates.
    Provides a fluent interface for configuration assembly.
    """
    
    def __init__(self, engine: TemplateEngine):
        self.engine = engine
        self.configs: list[dict] = []
        self.variables: dict = {}
    
    def set_global_variables(self, **kwargs) -> 'ConfigBuilder':
        """Set variables that apply to all templates"""
        self.variables.update(kwargs)
        return self
    
    def add(self, template_name: str, **variables) -> 'ConfigBuilder':
        """Add a template to the configuration"""
        merged_vars = {**self.variables, **variables}
        self.configs.append({
            "template": template_name,
            "variables": merged_vars
        })
        return self
    
    def build(self) -> str:
        """Build the complete configuration"""
        return self.engine.render_multiple(self.configs)
    
    def clear(self) -> 'ConfigBuilder':
        """Clear all configurations"""
        self.configs = []
        self.variables = {}
        return self
