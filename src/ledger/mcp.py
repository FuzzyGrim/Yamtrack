"""A minimal MCP server (JSON-RPC over stdio) for one local user.

Reads are free. Writes go through plans: plan_create previews and stores,
plan_apply and plan_undo refuse unless the call carries approve=true.
"""

from catalog.models import Work
from ledger import plans
from ledger.models import Plan

PROTOCOL = "2024-11-05"
SELECT = {"type": "string", "description": "e.g. kind=game status=Planning"}
TOOLS = {
    "library_search": {
        "description": "List library rows matching a selector (read only).",
        "inputSchema": {
            "type": "object",
            "properties": {"selector": SELECT},
            "required": ["selector"],
        },
    },
    "work_get": {
        "description": "Show one work: title, kind, ids (read only).",
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "integer"}},
            "required": ["id"],
        },
    },
    "plan_create": {
        "description": "Preview a bulk change. Stores a plan, changes nothing yet.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "selector": SELECT,
                "set": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["selector", "set"],
        },
    },
    "plan_apply": {
        "description": "Apply a stored plan. Needs approve=true from the human.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "plan_id": {"type": "integer"},
                "approve": {"type": "boolean"},
            },
            "required": ["plan_id", "approve"],
        },
    },
    "plan_undo": {
        "description": "Undo an applied plan. Needs approve=true from the human.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "plan_id": {"type": "integer"},
                "approve": {"type": "boolean"},
            },
            "required": ["plan_id", "approve"],
        },
    },
}


def _plan(user, args):
    plan = Plan.objects.filter(user=user, pk=args.get("plan_id") or 0).first()
    if plan is None:
        msg = "Plan not found"
        raise plans.PlanError(msg, 3)
    if args.get("approve") is not True:
        msg = "Approval required: ask the user, then call again with approve=true"
        raise plans.PlanError(msg, 8)
    return plan


def call_tool(user, name, args):
    """Run one tool and return plain data. Raises PlanError on refusal."""
    if name == "library_search":
        rows = plans.select(user, args.get("selector", ""))
        return [
            {
                "id": r.work_id,
                "title": r.work.title,
                "kind": r.work.kind,
                "status": r.status,
            }
            for r in rows[:200]
        ]
    if name == "work_get":
        work = Work.objects.filter(pk=args.get("id") or 0).first()
        if work is None:
            msg = "Work not found"
            raise plans.PlanError(msg, 3)
        ids = [str(i) for i in work.external_ids.all()]
        return {"id": work.id, "title": work.title, "kind": work.kind, "ids": ids}
    if name == "plan_create":
        plan = plans.make_plan(
            user, args.get("selector", ""), plans.parse_assignments(args.get("set", []))
        )
        return {"plan_id": plan.id, "changes": plan.changes}
    if name == "plan_apply":
        plan = plans.apply_plan(_plan(user, args), confirmed=True)
        return {"plan_id": plan.id, "applied": len(plan.changes)}
    if name == "plan_undo":
        plan = plans.undo_plan(_plan(user, args))
        return {"plan_id": plan.id, "restored": len(plan.changes)}
    msg = f"Unknown tool: {name}"
    raise plans.PlanError(msg, 10)
