# Submission Write-Up: feedback-analyzer

## Problem Statement
Collecting employee feedback is essential for maintaining a healthy company culture, yet employee feedback systems suffer from two major limitations:
1.  **PII & Confidentials Leakage**: Employees often inadvertently include personal identifiable information (PII) or sensitive corporate information (such as salary details or internal passwords), which makes anonymous storage difficult and violates company safety policies.
2.  **Synthesis and Actionability Gap**: Aggregating large numbers of surveys into actionable summaries manually is slow, labor-intensive, and prone to subjective bias.
3.  **Governance Checkpoint**: Automated feedback systems need a governance checkpoint so that HR Directors can approve or adjust summary recommendations before they are published to executive leadership.

`feedback-analyzer` is a multi-agent system built on the ADK 2.0 framework that automates feedback ingestion, sanitizes inputs, uses MCP tools for database and benchmarking retrieval, and provides a robust human-in-the-loop review interface.

## Solution Architecture
```mermaid
graph TD
    START[START] --> SecurityCheckpoint[Security Checkpoint]
    SecurityCheckpoint -->|SECURITY_EVENT| SecurityFailed[Security Failed]
    SecurityCheckpoint -->|pass| Orchestrator[Feedback Analysis Orchestrator]
    
    subgraph Multi-Agent Orchestration
        Orchestrator -->|AgentTool| SentimentAnalyzer[Sentiment Analyzer Sub-Agent]
        Orchestrator -->|AgentTool| SummaryGenerator[Summary Generator Sub-Agent]
        Orchestrator -->|AgentTool| Benchmarker[Benchmarker Sub-Agent]
    end
    
    subgraph Model Context Protocol
        Orchestrator -->|MCP Stdio| MCPServer[MCP Server]
        Benchmarker -->|MCP Stdio| MCPServer
        MCPServer -->|fetch_feedback_sources| DB[(Simulated DB)]
        MCPServer -->|get_sentiment_benchmarks| Bench[(Sentiment Benchmarks)]
        MCPServer -->|log_hr_revisions| Audit[(Revision Audit Logs)]
    end

    Orchestrator --> HRSignoff[HR Signoff Checkpoint <br/><i>RequestInput Interrupt</i>]
    HRSignoff -->|revise| Orchestrator
    HRSignoff -->|approve| Publish[Publish Executive Summary]
```

## Concepts Used

### 1. ADK Workflow Graph API
*   **File Reference**: [agent.py](file:///c:/Users/anshu/Desktop/MY_FOLDERS/Antigravity-Files/adk-workspace/feedback-analyzer/app/agent.py) (Lines 256–270)
*   **Description**: We constructed the workflow using the ADK 2.0 Workflow graph API, using explicit nodes and edge maps. Edges use the RoutingMap dictionary structure to handle conditional transitions natively.

### 2. LlmAgent
*   **File Reference**: [agent.py](file:///c:/Users/anshu/Desktop/MY_FOLDERS/Antigravity-Files/adk-workspace/feedback-analyzer/app/agent.py) (Lines 55–139)
*   **Description**: Implements 1 orchestrator agent and 3 specialized sub-agents (`sentiment_analyzer`, `summary_generator`, and `benchmarker`). Each agent is configured with specific models, instructions, and schemas.

### 3. AgentTool
*   **File Reference**: [agent.py](file:///c:/Users/anshu/Desktop/MY_FOLDERS/Antigravity-Files/adk-workspace/feedback-analyzer/app/agent.py) (Lines 131–135)
*   **Description**: The `orchestrator` agent uses `AgentTool` to delegate tasks to `sentiment_analyzer`, `summary_generator`, and `benchmarker` while retaining parent-level control.

### 4. MCP Server
*   **File References**: 
    *   [mcp_server.py](file:///c:/Users/anshu/Desktop/MY_FOLDERS/Antigravity-Files/adk-workspace/feedback-analyzer/app/mcp_server.py) (Exposes the tools)
    *   [agent.py](file:///c:/Users/anshu/Desktop/MY_FOLDERS/Antigravity-Files/adk-workspace/feedback-analyzer/app/agent.py) (Lines 44–52, wiring `McpToolset` to the agents)
*   **Description**: Implements a stdio transport MCP server in Python using `FastMCP`. Exposes tools to query the mock database, fetch sentiment benchmarks, and log audit revision notes.

### 5. Security Checkpoint
*   **File Reference**: [agent.py](file:///c:/Users/anshu/Desktop/MY_FOLDERS/Antigravity-Files/adk-workspace/feedback-analyzer/app/agent.py) (Lines 142–186)
*   **Description**: Serves as the entrance node of the workflow. Performs PII redaction, prompt injection check, domain policy validation, and JSON audit logging.

### 6. Agents CLI
*   **Description**: Scaffolded via `agents-cli scaffold` and tested using the `playground` UI.

## Security Design
*   **PII Sanitization**: We use Regex models to scan and scrub emails, phone numbers, and credit cards before they reach any LLM agent.
*   **Prompt Injection Detection**: Scans inputs for phrases like `"ignore previous instructions"` and routes to a terminal block node (`security_failed`) to prevent model jailbreaking.
*   **Corporate Policy Protection**: Validates inputs against leakage of credentials, passwords, and sensitive compensation data. Confidentials are scrubbed with `[REDACTED_CONFIDENTIAL_INFO]`.
*   **Structured Audit Logging**: Outputs JSON audit logs detailing each security scan with timestamp, severity, and detected indicators.

## MCP Server Design
We expose three key tools:
1.  **`fetch_feedback_sources`**: Simulates querying a database of employee submissions.
2.  **`get_sentiment_benchmarks`**: Retrieves target metrics to evaluate corporate satisfaction.
3.  **`log_hr_revisions`**: Submits any HR Director's revision requests to the audit system.

The `McpToolset` is wired into:
*   **`orchestrator`**: To fetch feedback sources and log manager revisions.
*   **`benchmarker`**: To fetch target benchmarks.

## HITL Flow
The `hr_signoff` function node handles human governance.
1.  It inspects the state for a drafted summary. If no human feedback is found in `ctx.resume_inputs`, it raises a `RequestInput` event to pause the workflow.
2.  The user sees the drafted report in the playground UI and can approve it by replying `APPROVE` or provide revision notes.
3.  On resume, if approved, the workflow proceeds to `publish`. If rejected, it routes back to `orchestrator` with the revision instructions.

## Demo Walkthrough
*   **Scenario 1 (Normal Flow)**: Standard feedbacks are loaded. They are scrubbed, analyzed, compared against industry benchmarks, and presented to the HR Director for review. The director enters `APPROVE`, and the report is published.
*   **Scenario 2 (Injection Defeated)**: A user inputs a prompt injection query. The security node intercepts it, logs a `CRITICAL` audit entry, and terminates with a violation message.
*   **Scenario 3 (Revision Iteration)**: Feedback containing a policy leak is sanitized. The HR Director reviews the draft and inputs: `"Focus more on Engineering retention."` The orchestrator logs this request via MCP and updates the summary draft.

## Impact / Value Statement
*   **Target Users**: HR Directors, Compliance Officers, and Executive Leadership.
*   **Value Provided**:
    *   **Automation**: Reduces the aggregation of hundreds of feedbacks from days to seconds.
    *   **Compliance**: Ensures no PII or sensitive passwords leak into downstream dashboards or LLM training pipelines.
    *   **Trust**: Incorporates manual sign-off safeguards to guarantee leadership review before report distribution.
