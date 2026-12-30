from datetime import datetime


def make_activity_log_model(db):
    class ActivityLog(db.Model):
        __tablename__ = "activity_log"

        id = db.Column(db.Integer, primary_key=True)
        user_id = db.Column(db.Integer, db.ForeignKey("user.id"))
        action_type = db.Column(db.String(50))
        timestamp = db.Column(db.DateTime, default=datetime.now)

    return ActivityLog


def make_audit_log_model(db):
    class AuditLog(db.Model):
        __tablename__ = "audit_log"

        id = db.Column(db.Integer, primary_key=True)
        actor = db.Column(db.String(256), nullable=False, default="admin")
        action_type = db.Column(db.String(64), nullable=False, index=True)
        target = db.Column(db.String(256), nullable=True, default="")
        details = db.Column(db.Text, nullable=True, default="")
        created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)

    return AuditLog


def make_invite_token_model(db):
    class InviteToken(db.Model):
        __tablename__ = "invite_token"

        id = db.Column(db.Integer, primary_key=True)
        token_hash = db.Column(db.String(64), unique=True, nullable=False, index=True)
        role = db.Column(db.String(32), nullable=False, default="user")
        created_by = db.Column(db.String(256), nullable=True, default="admin")
        expires_at = db.Column(db.DateTime, nullable=False)
        used_at = db.Column(db.DateTime, nullable=True)
        created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)

    return InviteToken


def make_user_model(db):
    class User(db.Model):
        __tablename__ = "user"

        id = db.Column(db.Integer, primary_key=True)
        email = db.Column(db.String(120), unique=True, nullable=False, index=True)
        full_name = db.Column(db.String(256), nullable=True, default="")
        password_hash = db.Column(db.String(256), nullable=False, default="")
        role = db.Column(db.String(32), default="user", nullable=False)
        approval_status = db.Column(db.String(32), default="pending", nullable=False)
        is_verified = db.Column(db.Boolean, default=False, nullable=False)
        last_login = db.Column(db.DateTime, nullable=True)
        last_use = db.Column(db.DateTime, nullable=True)
        is_banned = db.Column(db.Boolean, default=False, nullable=False)
        session_id = db.Column(db.String(64), nullable=True)
        created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)

    return User
