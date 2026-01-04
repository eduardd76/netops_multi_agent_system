"""
FastAPI Backend for Network Multi-Agent System
Provides REST API for agent interactions
"""
from fastapi import FastAPI, HTTPException, BackgroundTasks, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import Optional
import asyncio
import uuid
from datetime import datetime

# Import agents (adjust path as needed)
import sys
sys.path.insert(0, '/home/claude/network-agents')
from src.agents.orchestrator import AgentOrchestrator
from src.agents.base import AgentRole, Priority


# =============================================================================
# API Models
# =============================================================================
class NetworkRequest(BaseModel):
    """Request model for network operations"""
    request: str = Field(..., description="Natural language request")
    devices: list[str] = Field(default=[], description="Target devices")
    priority: str = Field(default="medium", description="Request priority")
    workflow: Optional[str] = Field(default=None, description="Specific workflow to run")


class ChangeApproval(BaseModel):
    """Model for change approval/rejection"""
    change_id: str
    approved: bool
    approver: str
    comments: Optional[str] = None


class ComplianceRequest(BaseModel):
    """Request model for compliance checks"""
    devices: list[str]
    frameworks: list[str] = Field(default=["cis", "stig"])
    generate_remediation: bool = Field(default=True)


class TroubleshootRequest(BaseModel):
    """Request model for troubleshooting"""
    symptom: str
    affected_hosts: list[str] = Field(default=[])
    affected_services: list[str] = Field(default=[])
    priority: str = Field(default="medium")


# =============================================================================
# Application Setup
# =============================================================================
app = FastAPI(
    title="Network Multi-Agent API",
    description="AI-powered network operations through coordinated agents",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Global orchestrator instance
orchestrator = AgentOrchestrator({
    "require_change_approval": True,
    "environment": "development"
})

# Session storage
sessions = {}
pending_approvals = {}
websocket_connections = {}


# =============================================================================
# WebSocket for Real-time Updates
# =============================================================================
@app.websocket("/ws/{session_id}")
async def websocket_endpoint(websocket: WebSocket, session_id: str):
    """WebSocket for real-time session updates"""
    await websocket.accept()
    websocket_connections[session_id] = websocket
    
    try:
        while True:
            # Keep connection alive
            data = await websocket.receive_text()
            # Handle any client messages if needed
    except WebSocketDisconnect:
        if session_id in websocket_connections:
            del websocket_connections[session_id]


async def notify_session(session_id: str, message: dict):
    """Send update to connected WebSocket client"""
    if session_id in websocket_connections:
        try:
            await websocket_connections[session_id].send_json(message)
        except:
            pass


# =============================================================================
# Core Endpoints
# =============================================================================
@app.get("/")
async def root():
    """API health check"""
    return {
        "status": "healthy",
        "service": "Network Multi-Agent API",
        "version": "1.0.0",
        "agents": list(orchestrator.agents.keys())
    }


@app.post("/api/v1/request")
async def process_request(request: NetworkRequest, background_tasks: BackgroundTasks):
    """
    Process a natural language network operations request.
    
    The request is parsed by the Interface Agent and routed to appropriate
    specialized agents based on intent.
    """
    session_id = str(uuid.uuid4())[:8]
    
    # Store session
    sessions[session_id] = {
        "id": session_id,
        "request": request.request,
        "status": "processing",
        "created_at": datetime.now().isoformat(),
        "findings": []
    }
    
    # Process in background for long-running operations
    async def process_async():
        result = await orchestrator.process_request(
            request.request,
            request.devices
        )
        sessions[session_id].update({
            "status": result["status"],
            "findings": result["findings"],
            "completed_at": datetime.now().isoformat()
        })
        await notify_session(session_id, {"type": "complete", "data": result})
    
    background_tasks.add_task(process_async)
    
    return {
        "session_id": session_id,
        "status": "accepted",
        "message": "Request is being processed",
        "websocket": f"/ws/{session_id}"
    }


@app.get("/api/v1/session/{session_id}")
async def get_session(session_id: str):
    """Get session status and results"""
    if session_id not in sessions:
        raise HTTPException(status_code=404, detail="Session not found")
    return sessions[session_id]


# =============================================================================
# Agent-Specific Endpoints
# =============================================================================
@app.get("/api/v1/topology/discover")
async def discover_topology(seed_ips: str = "10.0.0.1"):
    """
    Trigger network topology discovery.
    
    Args:
        seed_ips: Comma-separated list of seed device IPs
    """
    seeds = [ip.strip() for ip in seed_ips.split(",")]
    
    topology_agent = orchestrator.get_agent(AgentRole.TOPOLOGY)
    result = await topology_agent.execute_tool("build_topology", {
        "seed_ips": seeds,
        "max_hops": 5
    })
    
    return result


@app.get("/api/v1/topology/device/{hostname}")
async def get_device(hostname: str):
    """Get device information from topology cache"""
    topology_agent = orchestrator.get_agent(AgentRole.TOPOLOGY)
    result = await topology_agent.execute_tool("get_device_info", {
        "hostname": hostname
    })
    
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result


@app.post("/api/v1/compliance/check")
async def check_compliance(request: ComplianceRequest):
    """
    Run compliance checks against specified frameworks.
    
    Supports: CIS, STIG, NIST, PCI-DSS, Custom
    """
    compliance_agent = orchestrator.get_agent(AgentRole.COMPLIANCE)
    
    results = []
    for device in request.devices:
        result = await compliance_agent.execute_tool("check_device_compliance", {
            "hostname": device,
            "frameworks": request.frameworks
        })
        results.append(result)
    
    # Generate remediation if requested
    remediation = None
    if request.generate_remediation:
        all_violations = []
        for r in results:
            if "result" in r:
                all_violations.extend(r["result"].get("violations", []))
        
        if all_violations:
            remediation = await compliance_agent.execute_tool("generate_remediation", {
                "violations": all_violations
            })
    
    return {
        "devices_checked": len(request.devices),
        "frameworks": request.frameworks,
        "results": results,
        "remediation": remediation
    }


@app.get("/api/v1/compliance/rules")
async def list_compliance_rules(framework: str = "all"):
    """List available compliance rules by framework"""
    compliance_agent = orchestrator.get_agent(AgentRole.COMPLIANCE)
    result = await compliance_agent.execute_tool("list_rules", {
        "framework": framework
    })
    return result


@app.post("/api/v1/troubleshoot")
async def troubleshoot(request: TroubleshootRequest):
    """
    Run diagnostic workflow for a reported issue.
    
    The troubleshooting agent will:
    1. Parse the symptom
    2. Select appropriate diagnostic workflow
    3. Execute systematic tests
    4. Identify root cause with confidence level
    """
    troubleshoot_agent = orchestrator.get_agent(AgentRole.TROUBLESHOOT)
    
    result = await troubleshoot_agent.execute_tool("run_diagnostic_workflow", {
        "symptom": request.symptom,
        "affected_hosts": request.affected_hosts,
        "affected_services": request.affected_services
    })
    
    return result


@app.post("/api/v1/troubleshoot/ping")
async def run_ping(source: str, destination: str, count: int = 5):
    """Execute ping test from network device"""
    troubleshoot_agent = orchestrator.get_agent(AgentRole.TROUBLESHOOT)
    result = await troubleshoot_agent.execute_tool("ping_test", {
        "source": source,
        "destination": destination,
        "count": count
    })
    return result


@app.post("/api/v1/troubleshoot/traceroute")
async def run_traceroute(source: str, destination: str):
    """Execute traceroute from network device"""
    troubleshoot_agent = orchestrator.get_agent(AgentRole.TROUBLESHOOT)
    result = await troubleshoot_agent.execute_tool("traceroute", {
        "source": source,
        "destination": destination
    })
    return result


# =============================================================================
# Change Management Endpoints
# =============================================================================
@app.post("/api/v1/change/create")
async def create_change(
    title: str,
    description: str,
    devices: list[str],
    commands: list[str],
    change_type: str = "configuration"
):
    """Create a new change request"""
    change_agent = orchestrator.get_agent(AgentRole.CHANGE)
    
    result = await change_agent.execute_tool("create_change_request", {
        "title": title,
        "description": description,
        "devices": devices,
        "commands": commands,
        "change_type": change_type
    })
    
    if result.get("result", {}).get("change_id"):
        change_id = result["result"]["change_id"]
        pending_approvals[change_id] = {
            "change_id": change_id,
            "title": title,
            "devices": devices,
            "status": "pending_approval"
        }
    
    return result


@app.post("/api/v1/change/approve")
async def approve_change(approval: ChangeApproval):
    """Approve or reject a change request"""
    if approval.change_id not in pending_approvals:
        raise HTTPException(status_code=404, detail="Change request not found")
    
    pending_approvals[approval.change_id].update({
        "status": "approved" if approval.approved else "rejected",
        "approver": approval.approver,
        "comments": approval.comments,
        "approved_at": datetime.now().isoformat()
    })
    
    return pending_approvals[approval.change_id]


@app.post("/api/v1/change/{change_id}/execute")
async def execute_change(change_id: str, dry_run: bool = False):
    """Execute an approved change request"""
    change_agent = orchestrator.get_agent(AgentRole.CHANGE)
    
    # Run pre-checks
    pre_result = await change_agent.execute_tool("run_pre_checks", {
        "change_id": change_id
    })
    
    if not pre_result.get("result", {}).get("all_passed"):
        return {
            "status": "blocked",
            "reason": "Pre-checks failed",
            "pre_checks": pre_result
        }
    
    # Execute change
    exec_result = await change_agent.execute_tool("execute_change", {
        "change_id": change_id,
        "dry_run": dry_run
    })
    
    # Run post-checks
    post_result = await change_agent.execute_tool("run_post_checks", {
        "change_id": change_id
    })
    
    return {
        "pre_checks": pre_result,
        "execution": exec_result,
        "post_checks": post_result
    }


@app.post("/api/v1/change/{change_id}/rollback")
async def rollback_change(change_id: str, reason: str):
    """Rollback a change"""
    change_agent = orchestrator.get_agent(AgentRole.CHANGE)
    
    result = await change_agent.execute_tool("rollback_change", {
        "change_id": change_id,
        "reason": reason
    })
    
    return result


@app.get("/api/v1/change/{change_id}")
async def get_change_status(change_id: str):
    """Get change request status"""
    change_agent = orchestrator.get_agent(AgentRole.CHANGE)
    result = await change_agent.execute_tool("get_change_status", {
        "change_id": change_id
    })
    return result


@app.get("/api/v1/change/pending")
async def get_pending_changes():
    """Get all pending change requests"""
    return {
        "pending_count": len([c for c in pending_approvals.values() if c["status"] == "pending_approval"]),
        "changes": list(pending_approvals.values())
    }


# =============================================================================
# Workflow Endpoints
# =============================================================================
@app.get("/api/v1/workflows")
async def list_workflows():
    """List available predefined workflows"""
    return {
        "workflows": [
            {
                "name": name,
                "description": wf.description,
                "pattern": wf.pattern.value,
                "steps": len(wf.steps)
            }
            for name, wf in orchestrator.workflows.items()
        ]
    }


@app.post("/api/v1/workflows/{workflow_name}/run")
async def run_workflow(
    workflow_name: str,
    devices: list[str],
    background_tasks: BackgroundTasks
):
    """Execute a predefined workflow"""
    if workflow_name not in orchestrator.workflows:
        raise HTTPException(status_code=404, detail=f"Workflow not found: {workflow_name}")
    
    session_id = str(uuid.uuid4())[:8]
    
    from src.agents.base import AgentContext
    context = AgentContext(
        session_id=session_id,
        user_intent=f"Run {workflow_name} workflow",
        devices=devices
    )
    
    sessions[session_id] = {
        "id": session_id,
        "workflow": workflow_name,
        "status": "running",
        "created_at": datetime.now().isoformat()
    }
    
    async def run_async():
        result = await orchestrator.run_workflow(workflow_name, context)
        sessions[session_id].update({
            "status": "completed",
            "findings": result.findings,
            "completed_at": datetime.now().isoformat()
        })
        await notify_session(session_id, {"type": "complete", "workflow": workflow_name})
    
    background_tasks.add_task(run_async)
    
    return {
        "session_id": session_id,
        "workflow": workflow_name,
        "status": "started"
    }


# =============================================================================
# Run Server
# =============================================================================
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
