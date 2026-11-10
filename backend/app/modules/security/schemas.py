from pydantic import BaseModel


class SecuritySummaryResponse(BaseModel):
    total_tool_calls: int
    denied_calls: int
    security_events_count: int
    pending_approvals: int
    tainted_sessions_count: int
    active_sessions_count: int
