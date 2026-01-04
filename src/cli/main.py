#!/usr/bin/env python3
"""
Network Multi-Agent CLI
Command-line interface for network operations
"""
import asyncio
import click
import json
import yaml
from datetime import datetime
from pathlib import Path
from rich.console import Console
from rich.table import Table
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.panel import Panel
from rich.syntax import Syntax
from rich import print as rprint
import sys

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.agents.orchestrator import AgentOrchestrator, process_network_request
from src.agents.base import AgentRole, Priority
from src.config.templates import TemplateEngine, ConfigBuilder, Vendor

console = Console()


# =============================================================================
# CLI Group
# =============================================================================
@click.group()
@click.version_option(version="1.0.0")
@click.option("--config", "-c", type=click.Path(), help="Configuration file path")
@click.pass_context
def cli(ctx, config):
    """Network Multi-Agent System CLI
    
    AI-powered network operations through coordinated agents.
    """
    ctx.ensure_object(dict)
    
    # Load configuration
    if config:
        config_path = Path(config)
        if config_path.exists():
            with open(config_path) as f:
                ctx.obj["config"] = yaml.safe_load(f)
        else:
            console.print(f"[red]Config file not found: {config}[/red]")
            ctx.obj["config"] = {}
    else:
        ctx.obj["config"] = {}


# =============================================================================
# Request Command
# =============================================================================
@cli.command()
@click.argument("request", nargs=-1, required=True)
@click.option("--devices", "-d", multiple=True, help="Target devices")
@click.option("--priority", "-p", type=click.Choice(["critical", "high", "medium", "low"]), default="medium")
@click.option("--output", "-o", type=click.Choice(["json", "text", "table"]), default="text")
@click.pass_context
def request(ctx, request, devices, priority, output):
    """Send a natural language request to the agent system.
    
    Examples:
        netops request "Check compliance on core switches"
        netops request "Troubleshoot slow network" -d core-sw-01 -d core-sw-02
        netops request "Run health check" --output json
    """
    request_text = " ".join(request)
    
    async def run():
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
            transient=True,
        ) as progress:
            task = progress.add_task("Processing request...", total=None)
            
            result = await process_network_request(
                request_text,
                devices=list(devices),
                config=ctx.obj["config"]
            )
            
            progress.remove_task(task)
        
        return result
    
    result = asyncio.run(run())
    
    # Output formatting
    if output == "json":
        console.print_json(json.dumps(result, default=str))
    elif output == "table":
        _print_result_table(result)
    else:
        _print_result_text(result)


def _print_result_text(result):
    """Print result as formatted text"""
    status_color = "green" if result["status"] == "completed" else "red"
    
    console.print(Panel(
        f"Session: {result['session_id']}\n"
        f"Status: [{status_color}]{result['status']}[/{status_color}]",
        title="Result"
    ))
    
    if result.get("findings"):
        console.print("\n[bold]Findings:[/bold]")
        for i, finding in enumerate(result["findings"], 1):
            agent = finding.get("agent", "unknown")
            action = finding.get("action", "unknown")
            console.print(f"  {i}. [{agent}] {action}")
            
            r = finding.get("result", {})
            if "compliance_percentage" in r:
                pct = r["compliance_percentage"]
                color = "green" if pct >= 80 else "yellow" if pct >= 60 else "red"
                console.print(f"     Compliance: [{color}]{pct}%[/{color}]")
            
            if "root_cause" in r:
                console.print(f"     Root Cause: {r['root_cause'].get('description', 'N/A')}")
    
    if result.get("errors"):
        console.print("\n[red]Errors:[/red]")
        for error in result["errors"]:
            console.print(f"  • {error}")


def _print_result_table(result):
    """Print result as table"""
    table = Table(title="Agent Findings")
    table.add_column("Agent", style="cyan")
    table.add_column("Action", style="magenta")
    table.add_column("Details")
    
    for finding in result.get("findings", []):
        details = ""
        r = finding.get("result", {})
        if "compliance_percentage" in r:
            details = f"Compliance: {r['compliance_percentage']}%"
        elif "root_cause" in r:
            details = f"Root cause identified"
        elif "change_id" in r:
            details = f"Change: {r['change_id']}"
        
        table.add_row(
            finding.get("agent", "unknown"),
            finding.get("action", "unknown"),
            details
        )
    
    console.print(table)


# =============================================================================
# Compliance Commands
# =============================================================================
@cli.group()
def compliance():
    """Compliance checking commands"""
    pass


@compliance.command("check")
@click.argument("devices", nargs=-1, required=True)
@click.option("--framework", "-f", multiple=True, default=["cis", "stig"], help="Compliance frameworks")
@click.option("--output", "-o", type=click.Choice(["json", "table"]), default="table")
def compliance_check(devices, framework, output):
    """Run compliance check on devices.
    
    Examples:
        netops compliance check core-sw-01 core-sw-02
        netops compliance check core-sw-01 -f cis -f nist
    """
    async def run():
        orchestrator = AgentOrchestrator()
        compliance_agent = orchestrator.get_agent(AgentRole.COMPLIANCE)
        
        results = []
        with Progress(console=console) as progress:
            task = progress.add_task("Checking compliance...", total=len(devices))
            
            for device in devices:
                result = await compliance_agent.execute_tool("check_device_compliance", {
                    "hostname": device,
                    "frameworks": list(framework)
                })
                results.append(result.get("result", {}))
                progress.advance(task)
        
        return results
    
    results = asyncio.run(run())
    
    if output == "json":
        console.print_json(json.dumps(results, default=str))
    else:
        for result in results:
            table = Table(title=f"Compliance: {result.get('hostname', 'Unknown')}")
            table.add_column("Metric", style="cyan")
            table.add_column("Value")
            
            pct = result.get("compliance_percentage", 0)
            pct_color = "green" if pct >= 80 else "yellow" if pct >= 60 else "red"
            
            table.add_row("Compliance", f"[{pct_color}]{pct}%[/{pct_color}]")
            table.add_row("Passed", str(result.get("passed", 0)))
            table.add_row("Failed", str(result.get("failed", 0)))
            table.add_row("Frameworks", ", ".join(result.get("frameworks_checked", [])))
            
            console.print(table)
            
            # Show violations
            violations = result.get("violations", [])
            if violations:
                vtable = Table(title="Violations")
                vtable.add_column("Severity", style="bold")
                vtable.add_column("Rule")
                vtable.add_column("Title")
                
                for v in violations[:10]:  # Show top 10
                    sev = v.get("severity", "unknown")
                    sev_color = {"critical": "red", "high": "orange3", "medium": "yellow", "low": "blue"}.get(sev, "white")
                    vtable.add_row(
                        f"[{sev_color}]{sev}[/{sev_color}]",
                        v.get("rule_id", ""),
                        v.get("title", "")
                    )
                
                console.print(vtable)
                
                if len(violations) > 10:
                    console.print(f"  ... and {len(violations) - 10} more violations")


@compliance.command("rules")
@click.option("--framework", "-f", default="all", help="Filter by framework")
def compliance_rules(framework):
    """List available compliance rules."""
    async def run():
        orchestrator = AgentOrchestrator()
        compliance_agent = orchestrator.get_agent(AgentRole.COMPLIANCE)
        result = await compliance_agent.execute_tool("list_rules", {"framework": framework})
        return result.get("result", {})
    
    result = asyncio.run(run())
    
    table = Table(title=f"Compliance Rules ({framework})")
    table.add_column("ID", style="cyan")
    table.add_column("Framework")
    table.add_column("Severity")
    table.add_column("Title")
    
    for rule in result.get("rules", []):
        sev = rule.get("severity", "unknown")
        sev_color = {"critical": "red", "high": "orange3", "medium": "yellow", "low": "blue"}.get(sev, "white")
        table.add_row(
            rule.get("id", ""),
            rule.get("framework", ""),
            f"[{sev_color}]{sev}[/{sev_color}]",
            rule.get("title", "")
        )
    
    console.print(table)


# =============================================================================
# Troubleshoot Commands
# =============================================================================
@cli.group()
def troubleshoot():
    """Troubleshooting commands"""
    pass


@troubleshoot.command("diagnose")
@click.argument("symptom")
@click.option("--devices", "-d", multiple=True, help="Affected devices")
def diagnose(symptom, devices):
    """Run diagnostic workflow for a symptom.
    
    Examples:
        netops troubleshoot diagnose "slow network performance"
        netops troubleshoot diagnose "connectivity issues" -d core-sw-01
    """
    async def run():
        orchestrator = AgentOrchestrator()
        agent = orchestrator.get_agent(AgentRole.TROUBLESHOOT)
        
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
            transient=True,
        ) as progress:
            progress.add_task("Running diagnostics...", total=None)
            
            result = await agent.execute_tool("run_diagnostic_workflow", {
                "symptom": symptom,
                "affected_hosts": list(devices)
            })
        
        return result.get("result", {})
    
    result = asyncio.run(run())
    
    console.print(Panel(f"Symptom: {symptom}", title="Diagnostic Results"))
    
    console.print(f"\nWorkflow: {result.get('workflow_executed', 'N/A')}")
    console.print(f"Steps completed: {result.get('steps_completed', 0)}")
    
    # Root cause
    rc = result.get("root_cause", {})
    if rc:
        confidence = rc.get("confidence", 0) * 100
        conf_color = "green" if confidence >= 80 else "yellow" if confidence >= 50 else "red"
        
        console.print(f"\n[bold]Root Cause:[/bold]")
        console.print(f"  {rc.get('description', 'Unknown')}")
        console.print(f"  Confidence: [{conf_color}]{confidence:.0f}%[/{conf_color}]")
        
        if rc.get("remediation"):
            console.print(f"\n[bold]Recommended Actions:[/bold]")
            for i, action in enumerate(rc["remediation"], 1):
                console.print(f"  {i}. {action}")


@troubleshoot.command("ping")
@click.argument("source")
@click.argument("destination")
@click.option("--count", "-c", default=5, help="Ping count")
def ping(source, destination, count):
    """Run ping test from a network device."""
    async def run():
        orchestrator = AgentOrchestrator()
        agent = orchestrator.get_agent(AgentRole.TROUBLESHOOT)
        result = await agent.execute_tool("ping_test", {
            "source": source,
            "destination": destination,
            "count": count
        })
        return result.get("result", {})
    
    result = asyncio.run(run())
    
    console.print(f"\nPing from {source} to {destination}:")
    console.print(f"  Packets: {result.get('packets_sent', 0)} sent, {result.get('packets_received', 0)} received")
    console.print(f"  Packet loss: {result.get('packet_loss', 'N/A')}")
    console.print(f"  RTT: min={result.get('min_rtt', 'N/A')}, avg={result.get('avg_rtt', 'N/A')}, max={result.get('max_rtt', 'N/A')}")


@troubleshoot.command("traceroute")
@click.argument("source")
@click.argument("destination")
def traceroute(source, destination):
    """Run traceroute from a network device."""
    async def run():
        orchestrator = AgentOrchestrator()
        agent = orchestrator.get_agent(AgentRole.TROUBLESHOOT)
        result = await agent.execute_tool("traceroute", {
            "source": source,
            "destination": destination
        })
        return result.get("result", {})
    
    result = asyncio.run(run())
    
    table = Table(title=f"Traceroute: {source} → {destination}")
    table.add_column("Hop", style="cyan")
    table.add_column("IP")
    table.add_column("Hostname")
    table.add_column("RTT")
    
    for hop in result.get("hops", []):
        table.add_row(
            str(hop.get("hop", "")),
            hop.get("ip", ""),
            hop.get("hostname", ""),
            hop.get("rtt", "")
        )
    
    console.print(table)


# =============================================================================
# Config Commands
# =============================================================================
@cli.group()
def config():
    """Configuration management commands"""
    pass


@config.command("generate")
@click.argument("template")
@click.option("--vars", "-v", type=click.Path(exists=True), help="Variables file (YAML)")
@click.option("--output", "-o", type=click.Path(), help="Output file")
def config_generate(template, vars, output):
    """Generate configuration from template.
    
    Examples:
        netops config generate base_config -v vars.yml
        netops config generate vlan_config -v vars.yml -o output.cfg
    """
    engine = TemplateEngine()
    
    # Load variables
    variables = {}
    if vars:
        with open(vars) as f:
            variables = yaml.safe_load(f)
    
    try:
        rendered = engine.render(template, variables)
        
        if output:
            with open(output, "w") as f:
                f.write(rendered)
            console.print(f"[green]Configuration written to {output}[/green]")
        else:
            syntax = Syntax(rendered, "cisco", theme="monokai", line_numbers=True)
            console.print(syntax)
    
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")


@config.command("templates")
@click.option("--vendor", "-v", help="Filter by vendor")
@click.option("--tags", "-t", multiple=True, help="Filter by tags")
def config_templates(vendor, tags):
    """List available configuration templates."""
    engine = TemplateEngine()
    
    vendor_enum = None
    if vendor:
        try:
            vendor_enum = Vendor(vendor)
        except ValueError:
            console.print(f"[red]Unknown vendor: {vendor}[/red]")
            return
    
    templates = engine.list_templates(vendor=vendor_enum, tags=list(tags) if tags else None)
    
    table = Table(title="Configuration Templates")
    table.add_column("Name", style="cyan")
    table.add_column("Vendor")
    table.add_column("Description")
    table.add_column("Tags")
    
    for t in templates:
        table.add_row(
            t.name,
            t.vendor.value,
            t.description[:50] + "..." if len(t.description) > 50 else t.description,
            ", ".join(t.tags)
        )
    
    console.print(table)


@config.command("schema")
@click.argument("template")
def config_schema(template):
    """Show template variable schema."""
    engine = TemplateEngine()
    
    try:
        schema = engine.get_template_schema(template)
        console.print_json(json.dumps(schema, indent=2))
    except ValueError as e:
        console.print(f"[red]Error: {e}[/red]")


# =============================================================================
# Change Commands
# =============================================================================
@cli.group()
def change():
    """Change management commands"""
    pass


@change.command("create")
@click.option("--title", "-t", required=True, help="Change title")
@click.option("--devices", "-d", multiple=True, required=True, help="Target devices")
@click.option("--commands", "-c", multiple=True, required=True, help="Configuration commands")
@click.option("--description", help="Change description")
def change_create(title, devices, commands, description):
    """Create a new change request."""
    async def run():
        orchestrator = AgentOrchestrator()
        agent = orchestrator.get_agent(AgentRole.CHANGE)
        result = await agent.execute_tool("create_change_request", {
            "title": title,
            "description": description or title,
            "devices": list(devices),
            "commands": list(commands)
        })
        return result.get("result", {})
    
    result = asyncio.run(run())
    
    console.print(Panel(
        f"Change ID: [cyan]{result.get('change_id')}[/cyan]\n"
        f"Title: {result.get('title')}\n"
        f"Status: {result.get('status')}\n"
        f"Devices: {', '.join(result.get('devices', []))}\n"
        f"Commands: {result.get('commands_count', 0)}",
        title="Change Request Created"
    ))


@change.command("status")
@click.argument("change_id")
def change_status(change_id):
    """Get change request status."""
    async def run():
        orchestrator = AgentOrchestrator()
        agent = orchestrator.get_agent(AgentRole.CHANGE)
        result = await agent.execute_tool("get_change_status", {
            "change_id": change_id
        })
        return result.get("result", {})
    
    result = asyncio.run(run())
    
    if "error" in result:
        console.print(f"[red]{result['error']}[/red]")
        return
    
    status = result.get("status", "unknown")
    status_color = {
        "completed": "green",
        "approved": "cyan",
        "pending_approval": "yellow",
        "failed": "red",
        "rolled_back": "orange3"
    }.get(status, "white")
    
    console.print(Panel(
        f"Change ID: {result.get('change_id')}\n"
        f"Title: {result.get('title')}\n"
        f"Status: [{status_color}]{status}[/{status_color}]\n"
        f"Devices: {', '.join(result.get('devices', []))}\n"
        f"Created: {result.get('created_at', 'N/A')}\n"
        f"Executed: {result.get('executed_at', 'N/A')}",
        title="Change Request Status"
    ))


# =============================================================================
# Topology Commands
# =============================================================================
@cli.group()
def topology():
    """Topology management commands"""
    pass


@topology.command("discover")
@click.argument("seed_ips", nargs=-1, required=True)
@click.option("--max-hops", "-m", default=5, help="Maximum hops from seed")
def topology_discover(seed_ips, max_hops):
    """Discover network topology from seed devices."""
    async def run():
        orchestrator = AgentOrchestrator()
        agent = orchestrator.get_agent(AgentRole.TOPOLOGY)
        
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
            transient=True,
        ) as progress:
            progress.add_task("Discovering topology...", total=None)
            
            result = await agent.execute_tool("build_topology", {
                "seed_ips": list(seed_ips),
                "max_hops": max_hops
            })
        
        return result.get("result", {})
    
    result = asyncio.run(run())
    
    console.print(f"\n[bold]Discovery Results:[/bold]")
    console.print(f"  Devices discovered: {result.get('devices_discovered', 0)}")
    console.print(f"  Links discovered: {result.get('edges_discovered', 0)}")
    
    if result.get("devices"):
        console.print(f"\n[bold]Devices:[/bold]")
        for device in result["devices"]:
            console.print(f"  • {device}")


@topology.command("device")
@click.argument("hostname")
def topology_device(hostname):
    """Get device information from topology."""
    async def run():
        orchestrator = AgentOrchestrator()
        agent = orchestrator.get_agent(AgentRole.TOPOLOGY)
        result = await agent.execute_tool("get_device_info", {
            "hostname": hostname
        })
        return result.get("result", {})
    
    result = asyncio.run(run())
    
    if "error" in result:
        console.print(f"[red]{result['error']}[/red]")
        return
    
    console.print_json(json.dumps(result, default=str))


# =============================================================================
# Main Entry Point
# =============================================================================
def main():
    """Main entry point"""
    try:
        cli()
    except KeyboardInterrupt:
        console.print("\n[yellow]Interrupted[/yellow]")
        sys.exit(1)
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")
        sys.exit(1)


if __name__ == "__main__":
    main()
