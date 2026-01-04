# Claude Code Slash Commands for Network Operations
# Save to ~/.claude/commands/ directory

# Each file represents a slash command that can be invoked with /command-name

---
# /network-check
name: network-check
description: Quick network health check
prompt: |
  Run a quick health check on the specified network devices.
  
  Devices: $ARGUMENTS
  
  Steps:
  1. Verify device reachability (ping)
  2. Check interface status
  3. Verify routing protocols
  4. Check for recent errors in logs
  
  Provide a summary of findings with any concerns highlighted.

---
# /compliance-scan
name: compliance-scan
description: Run compliance scan against CIS/STIG
prompt: |
  Run a compliance scan on the specified devices against security benchmarks.
  
  Devices: $ARGUMENTS
  
  Frameworks to check:
  - CIS Benchmarks for Network Devices
  - DISA STIG requirements
  
  For each violation found:
  1. Explain the risk
  2. Provide remediation commands
  3. Note any dependencies
  
  Generate a summary with compliance percentage.

---
# /troubleshoot
name: troubleshoot
description: Systematic network troubleshooting
prompt: |
  Troubleshoot the following network issue:
  
  Issue: $ARGUMENTS
  
  Follow this diagnostic approach:
  1. Verify physical/link layer connectivity
  2. Check L2 (VLAN, STP, MAC learning)
  3. Verify L3 (IP, routing, ACLs)
  4. Check L4+ (NAT, firewall, load balancer)
  
  For each step:
  - Explain what you're checking
  - Show the commands used
  - Interpret the results
  - Draw conclusions
  
  Identify root cause with confidence level.

---
# /change-request
name: change-request
description: Create network change request
prompt: |
  Create a change request for the following:
  
  Change: $ARGUMENTS
  
  Generate:
  1. Change description and justification
  2. Affected devices and scope
  3. Pre-change validation checks
  4. Step-by-step implementation commands
  5. Post-change validation checks
  6. Rollback procedure
  
  Format as a complete change ticket.

---
# /config-diff
name: config-diff
description: Compare network configurations
prompt: |
  Compare configurations for: $ARGUMENTS
  
  Show:
  1. Differences between running and startup config
  2. Any uncommitted changes
  3. Configuration drift from baseline
  
  Highlight security-relevant differences.

---
# /topology-map
name: topology-map
description: Map network topology from device
prompt: |
  Starting from device: $ARGUMENTS
  
  1. Discover all connected neighbors via CDP/LLDP
  2. Build topology graph
  3. Identify:
     - Redundant paths
     - Single points of failure
     - Loop prevention (STP root, VPC)
  
  Generate ASCII topology diagram.

---
# /interface-check
name: interface-check
description: Deep interface analysis
prompt: |
  Analyze interface: $ARGUMENTS
  
  Check:
  1. Physical status (speed, duplex, errors)
  2. Error counters (CRC, drops, overruns)
  3. Traffic statistics
  4. Connected device (CDP/LLDP neighbor)
  5. VLAN/trunk configuration
  
  Identify any issues and recommend fixes.

---
# /routing-verify
name: routing-verify
description: Verify routing path
prompt: |
  Verify routing between: $ARGUMENTS
  
  Check:
  1. Routing table entries
  2. Next-hop reachability
  3. Protocol-specific status (BGP/OSPF/EIGRP)
  4. Path redundancy
  5. Traceroute analysis
  
  Confirm path is optimal or identify issues.

---
# /acl-audit
name: acl-audit
description: Audit access control lists
prompt: |
  Audit ACLs on: $ARGUMENTS
  
  Check for:
  1. Overly permissive rules
  2. Shadowed rules (unreachable)
  3. Missing deny logging
  4. Deprecated or unused rules
  5. Compliance with security policy
  
  Recommend improvements.

---
# /backup-configs
name: backup-configs
description: Backup device configurations
prompt: |
  Backup configurations from: $ARGUMENTS
  
  For each device:
  1. Capture running-config
  2. Generate config hash
  3. Compare to previous backup
  4. Store with timestamp
  
  Report any changes since last backup.

---
# /incident-response
name: incident-response
description: Network incident response
prompt: |
  INCIDENT: $ARGUMENTS
  
  Execute incident response:
  1. Assess scope and impact
  2. Gather diagnostic data immediately
  3. Identify affected services/users
  4. Determine root cause
  5. Implement fix (with approval)
  6. Verify resolution
  7. Document incident
  
  Prioritize speed while maintaining safety.

---
# /deploy-vlan
name: deploy-vlan
description: Deploy VLAN to devices
prompt: |
  Deploy VLAN: $ARGUMENTS
  
  Generate configuration for:
  1. VLAN creation with name/description
  2. Trunk port allowed VLANs
  3. Access port assignments
  4. SVI configuration (if L3)
  5. DHCP relay (if needed)
  
  Include pre/post verification commands.

---
# /bgp-check
name: bgp-check
description: BGP session verification
prompt: |
  Check BGP on: $ARGUMENTS
  
  Verify:
  1. Neighbor state (Established)
  2. Prefixes received/advertised
  3. Route filtering (in/out)
  4. AS path analysis
  5. Recent flaps or errors
  
  Report any issues with recommendations.

---
# /ospf-check
name: ospf-check
description: OSPF verification
prompt: |
  Check OSPF on: $ARGUMENTS
  
  Verify:
  1. Neighbor adjacencies
  2. Interface participation
  3. Area configuration
  4. Route redistribution
  5. SPF calculations
  
  Identify any convergence issues.

---
# /security-audit
name: security-audit
description: Network security audit
prompt: |
  Security audit for: $ARGUMENTS
  
  Check:
  1. Management plane security (SSH, AAA, banners)
  2. Control plane protection (CoPP, routing auth)
  3. Data plane security (ACLs, port security)
  4. Logging and monitoring
  5. Firmware/patch status
  
  Generate security score and remediation plan.
