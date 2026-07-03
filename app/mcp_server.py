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

import json
import sys
import datetime
from mcp.server.fastmcp import FastMCP

# Initialize FastMCP server
mcp = FastMCP("FeedbackAnalyzerTools")

@mcp.tool()
def fetch_feedback_sources(department: str = "") -> str:
    """Fetches employee feedback entries from the simulation database.
    
    Args:
        department: Optional department name to filter feedbacks (e.g. Engineering, Sales, HR, Marketing).
    """
    feedbacks = [
        {"text": "The new hybrid work policy is great, but communication between remote teams could be improved.", "department": "Engineering"},
        {"text": "I feel there's a lack of upward feedback channels in our marketing department.", "department": "Marketing"},
        {"text": "We need better clarity on key performance metrics and quarterly sales goals.", "department": "Sales"},
        {"text": "Training materials for new hires are outdated. It takes too long to get up to speed.", "department": "Engineering"},
        {"text": "Compensation and benefit reviews need to happen more transparently.", "department": "HR"}
    ]
    if department:
        feedbacks = [f for f in feedbacks if f["department"].lower() == department.lower()]
    return json.dumps(feedbacks)

@mcp.tool()
def get_sentiment_benchmarks() -> str:
    """Returns industry-standard sentiment benchmarks for employee satisfaction surveys."""
    benchmarks = {
        "overall_satisfaction_target": 75.0,
        "sentiment_distribution_target": {
            "positive": 60.0,
            "neutral": 25.0,
            "negative": 15.0
        },
        "critical_escalation_threshold": 20.0
    }
    return json.dumps(benchmarks)

@mcp.tool()
def log_hr_revisions(revision_notes: str, user_id: str = "HR_Director") -> str:
    """Logs requested revisions or changes to employee feedback summaries in the audit log.
    
    Args:
        revision_notes: Detailed comments or changes requested by the HR Director.
        user_id: The identifier of the HR supervisor submitting the request.
    """
    # Write to stderr as writing to stdout breaks JSON-RPC for stdio transport
    sys.stderr.write(f"[AUDIT LOG] HR Revision submitted by {user_id}: {revision_notes}\n")
    return json.dumps({
        "status": "success",
        "logged_at": datetime.datetime.now().isoformat(),
        "revision_notes": revision_notes,
        "audited_by": user_id
    })

if __name__ == "__main__":
    # Run using stdio transport
    mcp.run(transport="stdio")
