import React, { useState, useEffect, useRef } from 'react';
import { 
  Send, 
  Network, 
  Shield, 
  Search, 
  Settings, 
  AlertTriangle,
  CheckCircle,
  Clock,
  Server,
  Activity,
  Terminal,
  FileText,
  ChevronRight,
  Loader2
} from 'lucide-react';

// Agent status badge component
const AgentBadge = ({ agent, status }) => {
  const colors = {
    topology: 'bg-blue-100 text-blue-800',
    compliance: 'bg-green-100 text-green-800',
    troubleshoot: 'bg-orange-100 text-orange-800',
    change: 'bg-purple-100 text-purple-800',
    interface: 'bg-gray-100 text-gray-800',
    orchestrator: 'bg-indigo-100 text-indigo-800'
  };
  
  return (
    <span className={`px-2 py-1 rounded-full text-xs font-medium ${colors[agent] || 'bg-gray-100'}`}>
      {agent}
    </span>
  );
};

// Finding card component
const FindingCard = ({ finding }) => {
  const [expanded, setExpanded] = useState(false);
  const result = finding.result || {};
  
  const getSeverityColor = (severity) => {
    const colors = {
      critical: 'border-red-500 bg-red-50',
      high: 'border-orange-500 bg-orange-50',
      medium: 'border-yellow-500 bg-yellow-50',
      low: 'border-blue-500 bg-blue-50'
    };
    return colors[severity] || 'border-gray-300';
  };
  
  return (
    <div className={`border-l-4 ${getSeverityColor(result.severity)} rounded-r-lg p-4 mb-3`}>
      <div 
        className="flex items-center justify-between cursor-pointer"
        onClick={() => setExpanded(!expanded)}
      >
        <div className="flex items-center gap-3">
          <AgentBadge agent={finding.agent} />
          <span className="font-medium">{finding.action}</span>
        </div>
        <ChevronRight className={`w-4 h-4 transition-transform ${expanded ? 'rotate-90' : ''}`} />
      </div>
      
      {expanded && (
        <div className="mt-3 pt-3 border-t border-gray-200">
          <pre className="text-sm bg-gray-900 text-gray-100 p-3 rounded overflow-x-auto">
            {JSON.stringify(result, null, 2)}
          </pre>
        </div>
      )}
    </div>
  );
};

// Compliance summary component
const ComplianceSummary = ({ data }) => {
  if (!data?.compliance_percentage) return null;
  
  const pct = data.compliance_percentage;
  const color = pct >= 80 ? 'text-green-600' : pct >= 60 ? 'text-yellow-600' : 'text-red-600';
  
  return (
    <div className="bg-white rounded-lg shadow p-4 mb-4">
      <h3 className="font-semibold mb-3 flex items-center gap-2">
        <Shield className="w-5 h-5" />
        Compliance Summary
      </h3>
      <div className="grid grid-cols-3 gap-4">
        <div className="text-center">
          <div className={`text-3xl font-bold ${color}`}>{pct}%</div>
          <div className="text-sm text-gray-500">Compliance</div>
        </div>
        <div className="text-center">
          <div className="text-3xl font-bold text-green-600">{data.passed || 0}</div>
          <div className="text-sm text-gray-500">Passed</div>
        </div>
        <div className="text-center">
          <div className="text-3xl font-bold text-red-600">{data.failed || 0}</div>
          <div className="text-sm text-gray-500">Failed</div>
        </div>
      </div>
      
      {data.violations?.length > 0 && (
        <div className="mt-4">
          <h4 className="text-sm font-medium text-gray-700 mb-2">Top Violations</h4>
          {data.violations.slice(0, 3).map((v, i) => (
            <div key={i} className="flex items-center gap-2 text-sm py-1">
              <AlertTriangle className={`w-4 h-4 ${
                v.severity === 'critical' ? 'text-red-500' : 'text-orange-500'
              }`} />
              <span>{v.title}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

// Main chat interface component
const NetworkAgentChat = () => {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [sessionId, setSessionId] = useState(null);
  const [devices, setDevices] = useState(['core-sw-01', 'core-sw-02']);
  const messagesEndRef = useRef(null);
  
  // Sample quick actions
  const quickActions = [
    { label: 'Check Compliance', prompt: 'Run compliance audit on all core switches' },
    { label: 'Troubleshoot', prompt: 'Troubleshoot connectivity issues' },
    { label: 'Discover Topology', prompt: 'Discover network topology' },
    { label: 'Health Check', prompt: 'Run network health check' },
  ];
  
  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  };
  
  useEffect(() => {
    scrollToBottom();
  }, [messages]);
  
  const sendMessage = async (text) => {
    if (!text.trim()) return;
    
    // Add user message
    setMessages(prev => [...prev, { role: 'user', content: text }]);
    setInput('');
    setLoading(true);
    
    try {
      // Send to API
      const response = await fetch('/api/v1/request', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          request: text,
          devices: devices,
          priority: 'medium'
        })
      });
      
      const data = await response.json();
      setSessionId(data.session_id);
      
      // Poll for results (in production, use WebSocket)
      const pollResults = async () => {
        const resultResponse = await fetch(`/api/v1/session/${data.session_id}`);
        const result = await resultResponse.json();
        
        if (result.status === 'completed' || result.status === 'error') {
          setMessages(prev => [...prev, {
            role: 'assistant',
            content: result,
            findings: result.findings || []
          }]);
          setLoading(false);
        } else {
          setTimeout(pollResults, 1000);
        }
      };
      
      setTimeout(pollResults, 500);
      
    } catch (error) {
      setMessages(prev => [...prev, {
        role: 'assistant',
        content: { error: error.message },
        findings: []
      }]);
      setLoading(false);
    }
  };
  
  const handleSubmit = (e) => {
    e.preventDefault();
    sendMessage(input);
  };
  
  return (
    <div className="flex h-screen bg-gray-100">
      {/* Sidebar */}
      <div className="w-64 bg-white border-r border-gray-200 p-4">
        <h1 className="text-xl font-bold mb-6 flex items-center gap-2">
          <Network className="w-6 h-6 text-blue-600" />
          NetOps AI
        </h1>
        
        {/* Quick Actions */}
        <div className="mb-6">
          <h3 className="text-sm font-medium text-gray-500 mb-2">Quick Actions</h3>
          {quickActions.map((action, i) => (
            <button
              key={i}
              onClick={() => sendMessage(action.prompt)}
              className="w-full text-left px-3 py-2 rounded hover:bg-gray-100 text-sm mb-1"
            >
              {action.label}
            </button>
          ))}
        </div>
        
        {/* Device Selection */}
        <div className="mb-6">
          <h3 className="text-sm font-medium text-gray-500 mb-2">Target Devices</h3>
          <div className="space-y-1">
            {devices.map((device, i) => (
              <div key={i} className="flex items-center gap-2 text-sm">
                <Server className="w-4 h-4 text-gray-400" />
                {device}
              </div>
            ))}
          </div>
        </div>
        
        {/* Session Info */}
        {sessionId && (
          <div className="text-xs text-gray-500">
            Session: {sessionId}
          </div>
        )}
      </div>
      
      {/* Main Chat Area */}
      <div className="flex-1 flex flex-col">
        {/* Messages */}
        <div className="flex-1 overflow-y-auto p-6">
          {messages.length === 0 && (
            <div className="text-center text-gray-500 mt-20">
              <Network className="w-16 h-16 mx-auto mb-4 text-gray-300" />
              <h2 className="text-xl font-medium mb-2">Network Operations Assistant</h2>
              <p className="text-sm">Ask me to troubleshoot issues, check compliance, or manage changes.</p>
            </div>
          )}
          
          {messages.map((msg, i) => (
            <div key={i} className={`mb-6 ${msg.role === 'user' ? 'text-right' : ''}`}>
              {msg.role === 'user' ? (
                <div className="inline-block bg-blue-600 text-white rounded-lg px-4 py-2 max-w-2xl">
                  {msg.content}
                </div>
              ) : (
                <div className="max-w-3xl">
                  {/* Compliance summary if present */}
                  {msg.findings?.map((f, j) => {
                    if (f.result?.compliance_percentage !== undefined) {
                      return <ComplianceSummary key={j} data={f.result} />;
                    }
                    return null;
                  })}
                  
                  {/* Findings */}
                  <div className="bg-white rounded-lg shadow p-4">
                    <div className="flex items-center gap-2 mb-3">
                      <Activity className="w-5 h-5 text-gray-400" />
                      <span className="font-medium">Agent Response</span>
                      {msg.content?.status && (
                        <span className={`ml-auto px-2 py-1 rounded text-xs ${
                          msg.content.status === 'completed' 
                            ? 'bg-green-100 text-green-800' 
                            : 'bg-red-100 text-red-800'
                        }`}>
                          {msg.content.status}
                        </span>
                      )}
                    </div>
                    
                    {msg.findings?.map((finding, j) => (
                      <FindingCard key={j} finding={finding} />
                    ))}
                    
                    {msg.content?.errors?.length > 0 && (
                      <div className="mt-3 p-3 bg-red-50 rounded border border-red-200">
                        <div className="flex items-center gap-2 text-red-800">
                          <AlertTriangle className="w-4 h-4" />
                          <span className="font-medium">Errors</span>
                        </div>
                        {msg.content.errors.map((err, j) => (
                          <div key={j} className="text-sm text-red-700 mt-1">{err}</div>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              )}
            </div>
          ))}
          
          {loading && (
            <div className="flex items-center gap-3 text-gray-500">
              <Loader2 className="w-5 h-5 animate-spin" />
              <span>Agents working...</span>
            </div>
          )}
          
          <div ref={messagesEndRef} />
        </div>
        
        {/* Input */}
        <div className="border-t border-gray-200 bg-white p-4">
          <form onSubmit={handleSubmit} className="flex gap-3">
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask about network issues, compliance, or request changes..."
              className="flex-1 px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
              disabled={loading}
            />
            <button
              type="submit"
              disabled={loading || !input.trim()}
              className="px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:opacity-50 disabled:cursor-not-allowed flex items-center gap-2"
            >
              <Send className="w-4 h-4" />
              Send
            </button>
          </form>
        </div>
      </div>
      
      {/* Right Panel - could show topology/device details */}
      <div className="w-80 bg-white border-l border-gray-200 p-4 hidden lg:block">
        <h3 className="font-semibold mb-4 flex items-center gap-2">
          <Terminal className="w-5 h-5" />
          Agent Activity
        </h3>
        
        <div className="space-y-3">
          {['interface', 'topology', 'compliance', 'troubleshoot', 'change'].map(agent => (
            <div key={agent} className="flex items-center justify-between p-2 rounded bg-gray-50">
              <AgentBadge agent={agent} />
              <span className="text-xs text-gray-500">Ready</span>
            </div>
          ))}
        </div>
        
        <h3 className="font-semibold mt-6 mb-4 flex items-center gap-2">
          <FileText className="w-5 h-5" />
          Recent Sessions
        </h3>
        
        <div className="text-sm text-gray-500">
          {sessionId ? (
            <div className="p-2 bg-gray-50 rounded">
              <div className="font-medium">Current: {sessionId}</div>
              <div className="text-xs">Active</div>
            </div>
          ) : (
            <div>No active sessions</div>
          )}
        </div>
      </div>
    </div>
  );
};

export default NetworkAgentChat;
