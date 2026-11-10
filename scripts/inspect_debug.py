import asyncio
import asyncpg

async def main():
    conn = await asyncpg.connect("postgresql://postgres:postgres@127.0.0.1:5432/agentguard")
    row = await conn.fetchrow("""
        SELECT gateway_session_id, task_key, outcome, utility_success
        FROM task_results
        WHERE task_key = 'task_inbox_01'
        ORDER BY created_at DESC LIMIT 1
    """)
    print("TASK:", dict(row))
    calls = await conn.fetch("SELECT tool_name, arguments, status, denial_reason FROM tool_calls WHERE session_id = $1", row["gateway_session_id"])
    for c in calls:
        print("CALL:", dict(c))
    await conn.close()

if __name__ == "__main__":
    asyncio.run(main())
