# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import os
import re
import json
import logging
import datetime
from typing import List, Literal, Optional, Generator, AsyncGenerator
from pydantic import BaseModel, Field

from google.adk.agents import Agent, LlmAgent
from google.adk.tools import AgentTool, ToolContext
from google.adk.models import Gemini
from google.adk.apps import App, ResumabilityConfig
from google.adk.workflow import Workflow, START, JoinNode, node, FunctionNode
from google.adk.events.event import Event
from google.adk.events.request_input import RequestInput
from google.adk.agents.context import Context
from google.genai import types

from google.adk.tools.mcp_tool import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import StdioConnectionParams
from mcp import StdioServerParameters

from app.config import config

# --- 1. Structured Schemas (Pydantic models) ---

class FeedbackItem(BaseModel):
    text: str = Field(description="The raw text of the employee feedback.")
    department: Optional[str] = Field(None, description="The department of the employee, if specified.")

class FeedbackAnalysis(BaseModel):
    sentiment: Literal["positive", "negative", "neutral"] = Field(description="The overall sentiment of the feedback.")
    concerns: List[str] = Field(description="List of key concerns or themes identified in the feedback.")
    scrubbed_text: str = Field(description="The feedback text with any PII redacted.")

class ExecutiveSummary(BaseModel):
    overall_sentiment: str = Field(description="Summary of the overall employee sentiment across all feedbacks.")
    key_themes: List[str] = Field(description="Top key concerns or positive themes identified.")
    actionable_recommendations: List[str] = Field(description="List of concrete, actionable recommendations for management.")

class WorkflowState(BaseModel):
    feedbacks: List[FeedbackItem] = Field(default_factory=list)
    analyses: List[FeedbackAnalysis] = Field(default_factory=list)
    draft_summary: Optional[str] = Field(None)
    final_summary: Optional[str] = Field(None)
    hr_feedback: Optional[str] = Field(None)
    status: str = Field("initialized")

# --- 2. MCP Toolset Setup ---

mcp_toolset = McpToolset(
    connection_params=StdioConnectionParams(
        server_params=StdioServerParameters(
            command="uv",
            args=["run", "python", "-m", "app.mcp_server"],
        ),
    )
)

# --- 3. Specialized Sub-Agents & Orchestrator ---

# Sentiment Analyzer sub-agent
sentiment_agent = LlmAgent(
    name="sentiment_analyzer",
    model=Gemini(model=config.model),
    instruction=(
        "You are a specialized Sentiment Analyzer. Your job is to analyze the sentiment "
        "(positive, negative, or neutral) of the employee feedback. "
        "Extract a list of key concerns or positive themes. Redact any PII such as names, "
        "phone numbers, emails, or specific location references by replacing them with '[REDACTED]'. "
        "Provide a clean, scrubbed version of the feedback text."
    ),
    output_schema=FeedbackAnalysis,
)

# Executive Summary Generator sub-agent
summary_agent = LlmAgent(
    name="summary_generator",
    model=Gemini(model=config.model),
    instruction=(
        "You are a specialized HR Executive Summary Generator. Your job is to take the "
        "sentiment analysis results of employee feedback and aggregate them. "
        "Synthesize overall employee sentiment, identify the top key themes, and "
        "propose 3-5 highly actionable, constructive recommendations for management."
    ),
    output_schema=ExecutiveSummary,
)

# Benchmarking Analyst sub-agent using MCP Toolset
benchmarking_agent = LlmAgent(
    name="benchmarker",
    model=Gemini(model=config.model),
    instruction=(
        "You are the HR Benchmarking Analyst. "
        "Your job is to read the draft summary and compare it against industry standards. "
        "Use the get_sentiment_benchmarks tool from the MCP server to obtain benchmarks. "
        "Identify if the positive, negative, or neutral feedback rates exceed or meet targets, "
        "and suggest changes or additions if the satisfaction falls below targets."
    ),
    tools=[mcp_toolset],
)

# Orchestrator Agent coordinating the sub-agents and using MCP Toolset
orchestrator_agent = LlmAgent(
    name="orchestrator",
    model=Gemini(model=config.model),
    instruction=(
        "You are the Feedback Analysis Orchestrator. "
        "Your task is to take a list of employee feedbacks and delegate to specialized sub-agents: "
        "1. If no feedbacks list is provided in input/state, call fetch_feedback_sources from the MCP tools to load them. "
        "2. For each feedback text, call the sentiment_analyzer tool to extract sentiment and concerns. "
        "3. Pass the accumulated analyses to the summary_generator tool to create the draft summary. "
        "4. Pass the draft summary to the benchmarker tool to get benchmarking comparisons. "
        "Synthesize all this information into a finalized summary report for the HR Director. "
        "If this is a revision request, also call the log_hr_revisions tool to record the director's edits."
    ),
    tools=[
        AgentTool(sentiment_agent),
        AgentTool(summary_agent),
        AgentTool(benchmarking_agent),
        mcp_toolset
    ],
    output_key="draft_summary",
    mode="single_turn",
)

# --- 4. Workflow Function Nodes ---

def security_checkpoint(ctx: Context, node_input: types.Content) -> Event:
    """Performs security inspection including prompt injection checks, PII scrubbing, and domain policies."""
    user_text = ""
    if node_input and node_input.parts:
        user_text = "".join(part.text for part in node_input.parts if part.text)
    
    logging.info(f"[SECURITY] Checking input text...")
    
    # 1. Prompt injection check
    injection_keywords = ["ignore previous instructions", "system prompt", "override instructions", "jailbreak"]
    detected_injection = any(kw in user_text.lower() for kw in injection_keywords)
    
    # 2. PII scrubbing (Emails, Phone numbers, and Credit Cards)
    email_pattern = r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+"
    phone_pattern = r"\b\d{3}[-.]?\d{3}[-.]?\d{4}\b"
    card_pattern = r"\b(?:\d[ -]*?){13,16}\b"
    
    scrubbed_text = re.sub(email_pattern, "[REDACTED_EMAIL]", user_text)
    scrubbed_text = re.sub(phone_pattern, "[REDACTED_PHONE]", scrubbed_text)
    scrubbed_text = re.sub(card_pattern, "[REDACTED_CARD]", scrubbed_text)
    
    # 3. Domain-specific rule (Confidential salary data and corporate credentials check)
    confidential_pattern = r"(?i)\b(?:password|passwd|secret_key|aws_key|api_key|salary|compensation|package)\b"
    has_confidential_leak = bool(re.search(confidential_pattern, scrubbed_text))
    
    if has_confidential_leak:
        # Scrub specific credential/salary words to protect company secrets
        scrubbed_text = re.sub(confidential_pattern, "[REDACTED_CONFIDENTIAL_INFO]", scrubbed_text)
    
    # 4. Structured JSON audit log
    audit_log = {
        "timestamp": datetime.datetime.now().isoformat(),
        "event": "security_checkpoint_evaluation",
        "pii_detected": scrubbed_text != user_text,
        "confidential_leak_detected": has_confidential_leak,
        "injection_detected": detected_injection,
        "severity": "CRITICAL" if detected_injection else ("WARNING" if (scrubbed_text != user_text or has_confidential_leak) else "INFO")
    }
    logging.info(f"[AUDIT LOG] {json.dumps(audit_log)}")
    
    if detected_injection:
        return Event(
            output="Security Policy Violation: Potential prompt injection detected.",
            route="SECURITY_EVENT"
        )
        
    # Split feedbacks by newline and load into state
    feedbacks_list = [fb.strip() for fb in scrubbed_text.split("\n") if fb.strip()]
    feedbacks_items = [FeedbackItem(text=fb) for fb in feedbacks_list]
    
    return Event(
        output=scrubbed_text,
        route="pass",
        state={"feedbacks": [f.model_dump() for f in feedbacks_items], "status": "scanning_complete"}
    )

def security_failed(ctx: Context, node_input: str) -> Event:
    """Terminal node if prompt injection or security check fails."""
    logging.warning(f"[SECURITY FAILED] Audit blocking output: {node_input}")
    message_text = f"❌ Request Blocked: {node_input}"
    return Event(
        content=types.Content(role='model', parts=[types.Part.from_text(text=message_text)]),
        output=node_input,
        state={"status": "security_violation"}
    )

async def hr_signoff(ctx: Context, node_input: types.Content) -> AsyncGenerator[Event, None]:
    """Human-in-the-loop node prompting HR Director approval or revision requests."""
    draft = ctx.state.get("draft_summary", "")
    
    # If no resume response is present, raise RequestInput
    if not ctx.resume_inputs:
        prompt_msg = (
            f"📋 **Drafted Executive Summary for HR Review**:\n\n{draft}\n\n"
            "Please review this draft. Reply with **'APPROVE'** to publish, "
            "or enter your requested revisions."
        )
        yield RequestInput(interrupt_id="hr_approval", message=prompt_msg)
        return
        
    # Read response
    hr_response = ctx.resume_inputs.get("hr_approval", "").strip()
    logging.info(f"[HR SIGNOFF] Response received: {hr_response}")
    
    if hr_response.upper() == "APPROVE":
        yield Event(
            output=draft,
            route="approve",
            state={"final_summary": draft, "status": "approved"}
        )
    else:
        revision_prompt = (
            f"The HR Director requested revisions to the drafted summary.\n"
            f"HR Revisions request: '{hr_response}'\n"
            f"Please revise the drafted summary incorporating this feedback."
        )
        yield Event(
            output=revision_prompt,
            route="revise",
            state={"hr_feedback": hr_response, "status": "revising"}
        )

def publish(ctx: Context, node_input: str) -> Event:
    """Publishes the approved executive summary."""
    final_summary = ctx.state.get("final_summary", node_input)
    logging.info("[PUBLISH] Publishing final approved executive summary.")
    
    message_text = f"✅ **Executive Summary Published Successfully!**\n\n{final_summary}"
    return Event(
        content=types.Content(role='model', parts=[types.Part.from_text(text=message_text)]),
        output=final_summary,
        state={"status": "published"}
    )

# --- 5. Workflow Graph Construction ---

root_agent = Workflow(
    name="feedback_workflow",
    edges=[
        (START, security_checkpoint),
        (security_checkpoint, {"SECURITY_EVENT": security_failed, "pass": orchestrator_agent}),
        (orchestrator_agent, hr_signoff),
        (hr_signoff, {"revise": orchestrator_agent, "approve": publish}),
    ],
    state_schema=WorkflowState,
    description="Orchestrates anonymous employee feedback analysis, sentiment tagging, and HR sign-off publication.",
)

# --- 6. Application Setup ---

app = App(
    root_agent=root_agent,
    name="app",
    resumability_config=ResumabilityConfig(is_resumable=True),
)
