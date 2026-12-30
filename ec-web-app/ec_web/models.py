from __future__ import annotations

from datetime import datetime

from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


class User(db.Model):
    __tablename__ = "user"

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    full_name = db.Column(db.String(256), nullable=True, default="")
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(32), nullable=False, default="user")
    approval_status = db.Column(db.String(32), nullable=False, default="pending")
    is_verified = db.Column(db.Boolean, nullable=False, default=False)
    last_login = db.Column(db.DateTime, nullable=True)
    last_use = db.Column(db.DateTime, nullable=True)
    is_banned = db.Column(db.Boolean, nullable=False, default=False)
    session_id = db.Column(db.String(64), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)


class InviteToken(db.Model):
    __tablename__ = "invite_token"

    id = db.Column(db.Integer, primary_key=True)
    token_hash = db.Column(db.String(64), unique=True, nullable=False, index=True)
    role = db.Column(db.String(32), nullable=False, default="user")
    created_by = db.Column(db.String(256), nullable=True, default="admin")
    expires_at = db.Column(db.DateTime, nullable=False)
    used_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)


class ArticleHistory(db.Model):
    __tablename__ = "article_history"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    title = db.Column(db.String(512), nullable=False)
    authors = db.Column(db.String(512), nullable=True, default="")
    analyzed_by = db.Column(db.String(256), nullable=True, default="")
    original_filename = db.Column(db.String(256), nullable=True, default="")
    stored_file_path = db.Column(db.String(512), nullable=True, default="")
    result_json = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)


class ActivityLog(db.Model):
    __tablename__ = "activity_log"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True, index=True)
    action_type = db.Column(db.String(50), nullable=True)
    timestamp = db.Column(db.DateTime, nullable=True, default=datetime.now)


class AnalysisJob(db.Model):
    __tablename__ = "analysis_job"

    id = db.Column(db.String(64), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    filename = db.Column(db.String(256), nullable=False, default="")
    stored_file_path = db.Column(db.String(512), nullable=False, default="")
    status = db.Column(db.String(32), nullable=False, default="queued")
    progress = db.Column(db.Integer, nullable=False, default=0)
    step_status = db.Column(db.String(64), nullable=False, default="queued")
    message = db.Column(db.String(512), nullable=False, default="")
    result_json = db.Column(db.Text, nullable=True)
    error_message = db.Column(db.String(512), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)


class AuditLog(db.Model):
    __tablename__ = "audit_log"

    id = db.Column(db.Integer, primary_key=True)
    actor = db.Column(db.String(256), nullable=False, default="admin")
    action_type = db.Column(db.String(64), nullable=False, index=True)
    target = db.Column(db.String(256), nullable=True, default="")
    details = db.Column(db.Text, nullable=True, default="")
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)


class SystemSettings(db.Model):
    __tablename__ = "system_settings"

    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(128), unique=True, nullable=False, index=True)
    value_json = db.Column(db.Text, nullable=False, default="{}")
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)


class CommissionProfile(db.Model):
    __tablename__ = "commission_profile"

    id = db.Column(db.Integer, primary_key=True)
    institution = db.Column(db.String(256), unique=True, nullable=False, index=True)
    profile_json = db.Column(db.Text, nullable=False, default="{}")
    is_deleted = db.Column(db.Boolean, nullable=False, default=False)
    updated_by = db.Column(db.String(256), nullable=True, default="")
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)


class NormativeSource(db.Model):
    __tablename__ = "normative_source"

    id = db.Column(db.Integer, primary_key=True)
    doc_id = db.Column(db.String(128), unique=True, nullable=False, index=True)
    title = db.Column(db.String(512), nullable=False, default="")
    revision = db.Column(db.String(256), nullable=True, default="")
    local_text = db.Column(db.String(256), nullable=True, default="")
    enabled = db.Column(db.Boolean, nullable=False, default=True)
    searchable = db.Column(db.Boolean, nullable=False, default=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)

