"""
LLM Integration for Agent Reasoning
Provides structured LLM calls for agent decision-making
Supports Anthropic Claude and OpenAI models
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional, Callable, Any
import json
import os
import logging

logger = logging.getLogger(__name__)


@dataclass
class LLMMessage:
    role: str  # system, user, assistant
    content: str


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass
class LLMResponse:
    content: str
    tool_calls: list[ToolCall]
    usage: dict
    stop_reason: str


class LLMProvider(ABC):
    """Abstract base for LLM providers"""
    
    @abstractmethod
    async def complete(
        self,
        messages: list[LLMMessage],
        tools: list[dict] = None,
        temperature: float = 0.0,
        max_tokens: int = 4096
    ) -> LLMResponse:
        pass


class AnthropicProvider(LLMProvider):
    """Claude integration via Anthropic API"""
    
    def __init__(self, api_key: str = None, model: str = "claude-sonnet-4-20250514"):
        self.api_key = api_key or os.getenv("ANTHROPIC_API_KEY")
        self.model = model
        self._client = None
    
    @property
    def client(self):
        if self._client is None:
            try:
                import anthropic
                self._client = anthropic.AsyncAnthropic(api_key=self.api_key)
            except ImportError:
                raise ImportError("pip install anthropic")
        return self._client
    
    async def complete(
        self,
        messages: list[LLMMessage],
        tools: list[dict] = None,
        temperature: float = 0.0,
        max_tokens: int = 4096
    ) -> LLMResponse:
        # Convert messages to Anthropic format
        system_msg = None
        anthropic_messages = []
        
        for msg in messages:
            if msg.role == "system":
                system_msg = msg.content
            else:
                anthropic_messages.append({
                    "role": msg.role,
                    "content": msg.content
                })
        
        # Convert tools to Anthropic format
        anthropic_tools = None
        if tools:
            anthropic_tools = [
                {
                    "name": t["function"]["name"],
                    "description": t["function"]["description"],
                    "input_schema": t["function"]["parameters"]
                }
                for t in tools
            ]
        
        # Make API call
        kwargs = {
            "model": self.model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": anthropic_messages
        }
        if system_msg:
            kwargs["system"] = system_msg
        if anthropic_tools:
            kwargs["tools"] = anthropic_tools
        
        response = await self.client.messages.create(**kwargs)
        
        # Parse response
        content = ""
        tool_calls = []
        
        for block in response.content:
            if block.type == "text":
                content = block.text
            elif block.type == "tool_use":
                tool_calls.append(ToolCall(
                    id=block.id,
                    name=block.name,
                    arguments=block.input
                ))
        
        return LLMResponse(
            content=content,
            tool_calls=tool_calls,
            usage={
                "input_tokens": response.usage.input_tokens,
                "output_tokens": response.usage.output_tokens
            },
            stop_reason=response.stop_reason
        )


class OpenAIProvider(LLMProvider):
    """OpenAI/Azure OpenAI integration"""
    
    def __init__(
        self, 
        api_key: str = None, 
        model: str = "gpt-4-turbo-preview",
        base_url: str = None
    ):
        self.api_key = api_key or os.getenv("OPENAI_API_KEY")
        self.model = model
        self.base_url = base_url
        self._client = None
    
    @property
    def client(self):
        if self._client is None:
            try:
                import openai
                kwargs = {"api_key": self.api_key}
                if self.base_url:
                    kwargs["base_url"] = self.base_url
                self._client = openai.AsyncOpenAI(**kwargs)
            except ImportError:
                raise ImportError("pip install openai")
        return self._client
    
    async def complete(
        self,
        messages: list[LLMMessage],
        tools: list[dict] = None,
        temperature: float = 0.0,
        max_tokens: int = 4096
    ) -> LLMResponse:
        # Convert to OpenAI format
        openai_messages = [
            {"role": m.role, "content": m.content}
            for m in messages
        ]
        
        kwargs = {
            "model": self.model,
            "messages": openai_messages,
            "temperature": temperature,
            "max_tokens": max_tokens
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        
        response = await self.client.chat.completions.create(**kwargs)
        
        # Parse response
        message = response.choices[0].message
        content = message.content or ""
        tool_calls = []
        
        if message.tool_calls:
            for tc in message.tool_calls:
                tool_calls.append(ToolCall(
                    id=tc.id,
                    name=tc.function.name,
                    arguments=json.loads(tc.function.arguments)
                ))
        
        return LLMResponse(
            content=content,
            tool_calls=tool_calls,
            usage={
                "input_tokens": response.usage.prompt_tokens,
                "output_tokens": response.usage.completion_tokens
            },
            stop_reason=response.choices[0].finish_reason
        )


class AgentLLM:
    """
    LLM wrapper for agent reasoning with tool execution loop.
    Handles the complete cycle of:
    1. Send prompt with tools
    2. Execute any tool calls
    3. Return results to LLM
    4. Repeat until done
    """
    
    def __init__(
        self,
        provider: LLMProvider,
        system_prompt: str,
        tools: list[dict] = None,
        tool_handlers: dict[str, Callable] = None,
        max_iterations: int = 10
    ):
        self.provider = provider
        self.system_prompt = system_prompt
        self.tools = tools or []
        self.tool_handlers = tool_handlers or {}
        self.max_iterations = max_iterations
    
    async def run(self, user_message: str, context: dict = None) -> dict:
        """
        Run agent reasoning loop.
        
        Returns:
            {
                "response": str,
                "tool_results": list[dict],
                "iterations": int
            }
        """
        messages = [
            LLMMessage(role="system", content=self.system_prompt)
        ]
        
        # Add context if provided
        if context:
            context_str = f"Current context:\n{json.dumps(context, indent=2)}"
            messages.append(LLMMessage(role="user", content=context_str))
            messages.append(LLMMessage(role="assistant", content="I understand the context. What would you like me to do?"))
        
        messages.append(LLMMessage(role="user", content=user_message))
        
        tool_results = []
        iterations = 0
        
        while iterations < self.max_iterations:
            iterations += 1
            
            # Get LLM response
            response = await self.provider.complete(
                messages=messages,
                tools=self.tools if self.tools else None
            )
            
            # If no tool calls, we're done
            if not response.tool_calls:
                return {
                    "response": response.content,
                    "tool_results": tool_results,
                    "iterations": iterations
                }
            
            # Execute tool calls
            messages.append(LLMMessage(
                role="assistant",
                content=response.content or f"Executing {len(response.tool_calls)} tool(s)..."
            ))
            
            for tool_call in response.tool_calls:
                result = await self._execute_tool(tool_call)
                tool_results.append({
                    "tool": tool_call.name,
                    "arguments": tool_call.arguments,
                    "result": result
                })
                
                # Add tool result to messages
                messages.append(LLMMessage(
                    role="user",
                    content=f"Tool '{tool_call.name}' result:\n{json.dumps(result, indent=2)}"
                ))
        
        # Max iterations reached
        return {
            "response": "Maximum reasoning iterations reached.",
            "tool_results": tool_results,
            "iterations": iterations,
            "truncated": True
        }
    
    async def _execute_tool(self, tool_call: ToolCall) -> Any:
        """Execute a tool call"""
        handler = self.tool_handlers.get(tool_call.name)
        
        if not handler:
            return {"error": f"No handler for tool: {tool_call.name}"}
        
        try:
            if asyncio.iscoroutinefunction(handler):
                return await handler(**tool_call.arguments)
            else:
                return handler(**tool_call.arguments)
        except Exception as e:
            logger.error(f"Tool execution failed: {tool_call.name} - {e}")
            return {"error": str(e)}


# Import asyncio for the coroutine check
import asyncio


class NetworkAgentLLM(AgentLLM):
    """
    Specialized LLM agent for network operations.
    Pre-configured with network-specific prompting.
    """
    
    NETWORK_SYSTEM_PROMPT = """You are an expert network operations AI assistant working alongside network engineers.

Your role is to:
1. Understand network issues and requests in natural language
2. Use available tools to gather information and make changes
3. Explain your reasoning and findings clearly
4. Prioritize network stability and security

When troubleshooting:
- Start with least invasive checks (ping, show commands)
- Work systematically through network layers
- Correlate findings across devices
- Identify root cause with confidence level

When making changes:
- Always verify current state first
- Backup configurations before changes
- Validate changes with post-checks
- Be ready to rollback if issues occur

Available network knowledge:
- Cisco IOS/NX-OS/ASA command syntax
- Juniper Junos configuration
- Arista EOS operations
- BGP, OSPF, EIGRP routing protocols
- VLAN, STP, VPC/MLAG switching
- ACLs, NAT, firewall policies

Always explain your actions and reasoning to the engineer."""

    def __init__(
        self,
        provider: LLMProvider,
        tools: list[dict] = None,
        tool_handlers: dict[str, Callable] = None
    ):
        super().__init__(
            provider=provider,
            system_prompt=self.NETWORK_SYSTEM_PROMPT,
            tools=tools,
            tool_handlers=tool_handlers
        )


# Convenience factory
def create_agent_llm(
    provider_name: str = "anthropic",
    model: str = None,
    api_key: str = None
) -> LLMProvider:
    """
    Create an LLM provider.
    
    Args:
        provider_name: "anthropic" or "openai"
        model: Model name (uses defaults if not specified)
        api_key: API key (uses env var if not specified)
    """
    if provider_name == "anthropic":
        return AnthropicProvider(
            api_key=api_key,
            model=model or "claude-sonnet-4-20250514"
        )
    elif provider_name == "openai":
        return OpenAIProvider(
            api_key=api_key,
            model=model or "gpt-4-turbo-preview"
        )
    else:
        raise ValueError(f"Unknown provider: {provider_name}")
