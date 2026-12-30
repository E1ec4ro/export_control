from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any, List, Optional, Type

from flask import Request


def user_activity_status(user: Any, now: datetime) -> str:
    if getattr(user, "is_banned", False):
        return "Забанен"
    last_use = getattr(user, "last_use", None)
    if last_use is None:
        return "Новый"
    diff = now - last_use
    if diff < timedelta(days=1):
        return "Активен (24ч)"
    if diff < timedelta(days=7):
        return "Недавно (7д)"
    return "Уснул"


def build_dashboard_context(
    *,
    users: List[Any],
    activity_log_model: Type[Any],
    now: datetime,
    request: Request,
    hist_range_days: int = 14,
    audit_log_model: Optional[Type[Any]] = None,
    invite_token_model: Optional[Type[Any]] = None,
) -> dict:
    filter_uid = request.args.get("chart_user", type=int)
    selected_user = None
    if filter_uid is not None:
        for u in users:
            if getattr(u, "id", None) == filter_uid:
                selected_user = u
                break
        if selected_user is None:
            filter_uid = None

    if selected_user:
        logs = (
            activity_log_model.query.filter_by(user_id=selected_user.id)
            .order_by(activity_log_model.timestamp)
            .all()
        )
        status_counts: defaultdict = defaultdict(int)
        status_counts[user_activity_status(selected_user, now)] = 1
    else:
        logs = activity_log_model.query.order_by(activity_log_model.timestamp).all()
        status_counts = defaultdict(int)
        for u in users:
            status_counts[user_activity_status(u, now)] += 1

    total_users = len(users)
    active_users = sum(1 for u in users if getattr(u, "last_use", None) is not None)
    banned_users = sum(1 for u in users if getattr(u, "is_banned", False))
    pending_users = sum(
        1 for u in users if getattr(u, "approval_status", "active") == "pending"
    )
    approved_users = sum(
        1 for u in users if getattr(u, "approval_status", "active") == "active"
    )
    rejected_users = sum(
        1 for u in users if getattr(u, "approval_status", "active") == "rejected"
    )
    conversion = (active_users / total_users * 100) if total_users else 0.0

    user_rows = []
    for u in users:
        st = user_activity_status(u, now)
        approval_status = getattr(u, "approval_status", "active") or "active"
        user_rows.append(
            {
                "id": u.id,
                "email": u.email,
                "full_name": getattr(u, "full_name", "") or "",
                "last_login": getattr(u, "last_login", None),
                "last_use": getattr(u, "last_use", None),
                "is_banned": bool(getattr(u, "is_banned", False)),
                "is_verified": bool(getattr(u, "is_verified", True)),
                "approval_status": approval_status,
                "role": getattr(u, "role", "user") or "user",
                "status": st,
            }
        )

    today_d = now.date()
    range_start = today_d - timedelta(days=hist_range_days - 1)
    window_dates = [range_start + timedelta(days=i) for i in range(hist_range_days)]

    daily: defaultdict = defaultdict(lambda: defaultdict(int))
    for log in logs:
        ts = getattr(log, "timestamp", None)
        if ts is None:
            continue
        d = ts.date() if hasattr(ts, "date") else ts
        if isinstance(d, datetime):
            d = d.date()
        if d < range_start or d > today_d:
            continue
        key = log.action_type or ""
        daily[d][key] += 1

    hist_labels = [d.strftime("%d.%m.%Y") for d in window_dates]
    hist_login = [daily[d].get("login", 0) if d in daily else 0 for d in window_dates]
    hist_ai = [daily[d].get("ai_process", 0) if d in daily else 0 for d in window_dates]
    hist_other = [
        (
            sum(v for k, v in daily[d].items() if k not in ("login", "ai_process"))
            if d in daily
            else 0
        )
        for d in window_dates
    ]

    pie_labels = list(status_counts.keys())
    pie_data = [status_counts[k] for k in pie_labels]
    pie_colors = {
        "Активен (24ч)": "#22c55e",
        "Недавно (7д)": "#3b82f6",
        "Новый": "#f59e0b",
        "Уснул": "#94a3b8",
        "Забанен": "#ef4444",
    }
    pie_bg = [pie_colors.get(lbl, "#64748b") for lbl in pie_labels]

    banned_rows = [r for r in user_rows if r["is_banned"]]
    pending_rows = [r for r in user_rows if r["approval_status"] == "pending"]
    rejected_rows = [r for r in user_rows if r["approval_status"] == "rejected"]

    hist_empty_hint = (
        "Пока нет записей в логах для выбранного пользователя."
        if selected_user
        else "Пока нет записей в логах — гистограмма по датам появится после входов и работы с ИИ."
    )

    audit_logs = []
    if audit_log_model is not None:
        raw_audit = (
            audit_log_model.query.order_by(
                audit_log_model.created_at.desc(), audit_log_model.id.desc()
            )
            .limit(100)
            .all()
        )
        for item in raw_audit:
            audit_logs.append(
                {
                    "id": item.id,
                    "actor": item.actor,
                    "action_type": item.action_type,
                    "target": item.target or "",
                    "details": item.details or "",
                    "created_at": item.created_at,
                }
            )

    invites = []
    if invite_token_model is not None:
        raw_invites = (
            invite_token_model.query.order_by(
                invite_token_model.created_at.desc(), invite_token_model.id.desc()
            )
            .limit(50)
            .all()
        )
        for inv in raw_invites:
            if inv.used_at is not None:
                inv_status = "Использован"
            elif inv.expires_at < now:
                inv_status = "Истёк"
            else:
                inv_status = "Активен"
            invites.append(
                {
                    "id": inv.id,
                    "prefix": (inv.token_hash or "")[:12],
                    "role": inv.role,
                    "created_by": inv.created_by or "admin",
                    "created_at": inv.created_at,
                    "expires_at": inv.expires_at,
                    "used_at": inv.used_at,
                    "status": inv_status,
                }
            )

    chart_payload = {
        "histEmptyHint": hist_empty_hint,
        "histLabels": hist_labels,
        "histLogin": hist_login,
        "histAi": hist_ai,
        "histOther": hist_other,
        "pieLabels": pie_labels,
        "pieData": pie_data,
        "pieBg": pie_bg,
    }

    return {
        "total_users": total_users,
        "active_users": active_users,
        "banned_users": banned_users,
        "pending_users": pending_users,
        "approved_users": approved_users,
        "rejected_users": rejected_users,
        "conversion": conversion,
        "user_rows": user_rows,
        "banned_rows": banned_rows,
        "pending_rows": pending_rows,
        "rejected_rows": rejected_rows,
        "audit_logs": audit_logs,
        "action_history": audit_logs,
        "invites": invites,
        "chart_users": users,
        "chart_user_id": selected_user.id if selected_user else None,
        "chart_user_label": selected_user.email if selected_user else None,
        "hist_empty_hint": hist_empty_hint,
        "hist_labels": json.dumps(hist_labels, ensure_ascii=False),
        "hist_login": json.dumps(hist_login),
        "hist_ai": json.dumps(hist_ai),
        "hist_other": json.dumps(hist_other),
        "pie_labels": json.dumps(pie_labels, ensure_ascii=False),
        "pie_data": json.dumps(pie_data),
        "pie_bg": json.dumps(pie_bg),
        "chart_payload_json": json.dumps(chart_payload, ensure_ascii=False),
        "log_services": ["all", "web", "worker", "core", "docs", "nginx", "admin"],
    }


def parse_dashboard_redirect_args(request: Request) -> dict:
    args = {}
    raw = request.form.get("chart_user")
    if raw not in (None, ""):
        try:
            args["chart_user"] = int(raw)
        except (TypeError, ValueError):
            pass
    q = request.form.get("q")
    if q:
        args["q"] = q.strip()
    return args
