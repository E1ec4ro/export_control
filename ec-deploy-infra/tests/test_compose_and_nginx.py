import pathlib
import re
import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _load_yaml(rel_path: str) -> dict:
    path = ROOT / rel_path
    assert path.is_file(), f"Missing file: {rel_path}"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict), f"Expected YAML dict in {rel_path}"
    return data


def _svc_networks(svc: dict) -> set[str]:
    nets = svc.get("networks")
    if isinstance(nets, list):
        return set(nets)
    if isinstance(nets, dict):
        return set(nets.keys())
    return set()


def test_compose_services_and_networks():
    compose = _load_yaml("docker-compose.yml")
    services = compose.get("services", {})
    networks = compose.get("networks", {})
    volumes = compose.get("volumes", {})

    expected_services = {
        "ec-postgres",
        "ec-redis",
        "ec-log-init",
        "ec-migrate",
        "ec-core",
        "ec-docs",
        "ec-web",
        "ec-worker",
        "ec-admin",
        "ec-nginx",
    }
    assert expected_services.issubset(services.keys())

    for name in expected_services:
        assert services[name].get("container_name") == name

    assert services["ec-log-init"].get("restart") == "no"
    assert services["ec-migrate"].get("restart") == "no"
    assert services["ec-migrate"].get("command") == ["python", "-m", "alembic", "upgrade", "head"]

    assert networks["sandbox-net"].get("internal") is True
    assert "edge-net" in networks
    assert "app-net" in networks

    for vol in ("ec_pgdata", "ec_redisdata", "ec_uploads", "ec_shared_data", "ec_logs"):
        assert vol in volumes

    assert services["ec-postgres"]["image"] == "postgres:16-alpine"
    assert services["ec-redis"]["image"] == "redis:7-alpine"
    assert services["ec-nginx"]["image"] == "nginx:1.27-alpine"

    assert services["ec-core"]["build"]["context"] == "../ec-core-engine"
    assert services["ec-docs"]["build"]["context"] == "../ec-doc-processor"
    assert services["ec-web"]["build"]["context"] == "../ec-web-app"
    assert services["ec-worker"]["build"]["context"] == "../ec-web-app"
    assert services["ec-worker"]["command"] == ["python", "-m", "ec_web.worker"]
    assert services["ec-admin"]["build"]["context"] == "../service-admin"

    assert _svc_networks(services["ec-docs"]) == {"sandbox-net"}
    assert _svc_networks(services["ec-web"]) == {"edge-net", "app-net", "sandbox-net"}
    assert _svc_networks(services["ec-worker"]) == {"app-net", "sandbox-net"}
    assert _svc_networks(services["ec-admin"]) == {"edge-net", "app-net"}
    assert _svc_networks(services["ec-core"]) == {"app-net"}
    assert _svc_networks(services["ec-postgres"]) == {"app-net"}
    assert _svc_networks(services["ec-redis"]) == {"app-net"}
    assert _svc_networks(services["ec-nginx"]) == {"edge-net"}


def test_compose_security_and_mounts():
    compose = _load_yaml("docker-compose.yml")
    services = compose["services"]

    python_services = ("ec-core", "ec-docs", "ec-web", "ec-worker", "ec-admin", "ec-migrate")
    for name in python_services:
        svc = services[name]
        assert svc.get("user") == "1000:1000", f"{name} must run as 1000:1000"
        assert "ALL" in (svc.get("cap_drop") or []), f"{name} must drop ALL caps"
        assert "no-new-privileges:true" in (svc.get("security_opt") or [])

    for name, svc in services.items():
        assert "ALL" in (svc.get("cap_drop") or []), f"{name} must drop ALL caps"
        assert "no-new-privileges:true" in (svc.get("security_opt") or [])
        log_cfg = svc.get("logging", {})
        assert log_cfg.get("driver") == "json-file"
        assert log_cfg.get("options", {}).get("max-size") == "20m"
        assert str(log_cfg.get("options", {}).get("max-file")) == "5"

    assert "ec_logs:/var/log/ec:ro" in services["ec-admin"].get("volumes", [])
    assert "../ec-policy-data/data:/app/data:ro" in services["ec-core"].get("volumes", [])
    assert "../ec-policy-data/data:/app/data:ro" in services["ec-docs"].get("volumes", [])

    log_init_vols = services["ec-log-init"].get("volumes", [])
    assert "ec_logs:/var/log/ec" in log_init_vols
    assert "ec_uploads:/var/lib/ec/uploads" in log_init_vols
    assert "ec_shared_data:/var/lib/ec/shared" in log_init_vols

    for svc_name in ("ec-web", "ec-worker"):
        vols = services[svc_name].get("volumes", [])
        assert "../ec-policy-data/data:/app/data:ro" in vols
        assert "ec_uploads:/var/lib/ec/uploads" in vols
        assert "ec_shared_data:/var/lib/ec/shared" in vols
        assert "ec_logs:/var/log/ec" in vols

        env = services[svc_name].get("environment", {})
        assert env.get("EC_POLICY_DATA_DIR") == "/app/data"
        assert env.get("STORAGE_DIR") == "/var/lib/ec/uploads"
        assert env.get("SHARED_DATA_DIR") == "/var/lib/ec/shared"
        assert env.get("COMMISSION_PROFILES_PATH") == "/var/lib/ec/shared/commission_profiles.json"
        assert env.get("SETTINGS_PATH") == "/var/lib/ec/shared/settings.json"
        assert env.get("PROMPTS_PATH") == "/var/lib/ec/shared/prompts.json"
        assert "DEFAULT_MODEL" in env
        assert "UPLOAD_DIR" not in env

    for svc_name in ("ec-postgres", "ec-redis", "ec-core", "ec-docs", "ec-web", "ec-admin", "ec-nginx"):
        assert "healthcheck" in services[svc_name], f"{svc_name} missing healthcheck"

    core_hc = " ".join(services["ec-core"]["healthcheck"]["test"])
    docs_hc = " ".join(services["ec-docs"]["healthcheck"]["test"])
    assert "/v1/health" in core_hc
    assert "/v1/health" in docs_hc

    assert services["ec-migrate"]["depends_on"]["ec-postgres"]["condition"] == "service_healthy"

    for svc_name in ("ec-core", "ec-docs", "ec-web", "ec-worker", "ec-admin", "ec-nginx"):
        assert services[svc_name]["depends_on"]["ec-log-init"]["condition"] == "service_completed_successfully"

    for svc_name in ("ec-web", "ec-worker", "ec-admin"):
        assert services[svc_name]["depends_on"]["ec-migrate"]["condition"] == "service_completed_successfully"

    web_deps = services["ec-web"].get("depends_on", {})
    for dep in ("ec-postgres", "ec-redis", "ec-core", "ec-docs"):
        assert web_deps[dep]["condition"] == "service_healthy"

    nginx_deps = services["ec-nginx"].get("depends_on", {})
    assert nginx_deps["ec-web"]["condition"] == "service_healthy"
    assert nginx_deps["ec-admin"]["condition"] == "service_healthy"


def test_compose_platform_overrides():
    win = _load_yaml("docker-compose.windows.yml")
    win_core = win["services"]["ec-core"]
    assert "host.docker.internal:host-gateway" in win_core.get("extra_hosts", [])
    win_env = win_core.get("environment", {})
    if isinstance(win_env, list):
        assert any(item.startswith("OLLAMA_HOST=") for item in win_env)
    else:
        assert "OLLAMA_HOST" in win_env

    ubu = _load_yaml("docker-compose.ubuntu.yml")
    ubu_core = ubu["services"]["ec-core"]
    assert "host.docker.internal:host-gateway" in ubu_core.get("extra_hosts", [])
    ollama = ubu["services"]["ollama"]
    assert "ollama-gpu" in ollama.get("profiles", [])


def test_nginx_config():
    conf_path = ROOT / "nginx" / "nginx.conf"
    assert conf_path.is_file()
    txt = conf_path.read_text(encoding="utf-8")

    assert "ssl_protocols TLSv1.2 TLSv1.3;" in txt
    assert "Strict-Transport-Security" in txt
    assert "client_max_body_size 50m;" in txt
    assert "limit_req_zone" in txt
    assert "limit_req zone=" in txt
    assert "/login" in txt
    assert "/admin/login" in txt
    assert "proxy_buffering off;" in txt
    assert "proxy_read_timeout 900s;" in txt
    assert "/api/jobs" in txt
    assert "/admin/logs/" in txt
    assert "/analyze" in txt
    assert "http://ec-admin:5001" in txt
    assert "http://ec-web:5000" in txt
    assert "/var/log/ec/nginx/" in txt
    assert "/dev/stdout" in txt
    assert re.search(r"return\s+301\s+https://", txt) is not None


def test_cross_platform_scripts_and_env_template():
    required_files = (
        ".env.example",
        ".gitattributes",
        ".gitignore",
        ".gitlab-ci.yml",
        "scripts/init_tls.ps1",
        "scripts/init_tls.sh",
        "scripts/build_signed_pack.ps1",
        "scripts/build_signed_pack.sh",
        "windows/start.ps1",
        "windows/stop.ps1",
        "windows/migrate_db.ps1",
        "windows/backup_db.ps1",
        "linux/start.sh",
        "linux/stop.sh",
        "linux/migrate_db.sh",
        "linux/backup_db.sh",
        "linux/systemd/ec-platform.service",
    )
    for rel in required_files:
        assert (ROOT / rel).is_file(), f"Missing file: {rel}"

    gitattr = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert "* text=auto eol=lf" in gitattr

    for sh_rel in (
        "scripts/init_tls.sh",
        "scripts/build_signed_pack.sh",
        "linux/start.sh",
        "linux/stop.sh",
        "linux/migrate_db.sh",
        "linux/backup_db.sh",
    ):
        raw = (ROOT / sh_rel).read_bytes()
        assert b"\r\n" not in raw, f"CRLF found in {sh_rel}"
        first_line = raw.decode("utf-8").splitlines()[0]
        assert first_line == "#!/usr/bin/env bash"

    env_text = (ROOT / ".env.example").read_text(encoding="utf-8")
    for var in (
        "POSTGRES_DB",
        "POSTGRES_USER",
        "POSTGRES_PASSWORD",
        "DATABASE_URL",
        "SECRET_KEY",
        "ADMIN_PASSWORD",
        "EC_CORE_API_TOKEN",
        "EC_DOCS_API_TOKEN",
        "OLLAMA_MODEL",
        "OLLAMA_HOST",
        "OLLAMA_NUM_PARALLEL",
        "EC_WORKER_CONCURRENCY",
        "EC_POLICY_PACK_PATH",
        "EC_POLICY_PUBLIC_KEY",
        "SESSION_COOKIE_SECURE",
        "EC_HTTP_PORT",
        "EC_HTTPS_PORT",
    ):
        assert f"{var}=" in env_text, f"Missing {var} in .env.example"

    for mig_rel in ("windows/migrate_db.ps1", "linux/migrate_db.sh"):
        mig_txt = (ROOT / mig_rel).read_text(encoding="utf-8")
        assert "ec_web.migrate_sqlite" not in mig_txt
        assert "scripts.migrate_sqlite_to_postgres" in mig_txt
        assert "--sqlite" in mig_txt
        assert "--pg-url" in mig_txt
        assert "--storage-dir" in mig_txt
