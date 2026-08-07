from __future__ import annotations

import argparse
import asyncio
import getpass
import json
import os
import shutil
import socket
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import NoReturn

from sqlalchemy import func, select

DEFAULT_TEMPLATE = "https://github.com/zhangshoupeng/rag_scaffolding.git"


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    detail: str
    required: bool = True


def _project_root(start: Path | None = None) -> Path:
    current = (start or Path.cwd()).resolve()
    for candidate in (current, *current.parents):
        if (candidate / "docker-compose.yml").exists() and (candidate / "apps/api").exists():
            return candidate
    raise SystemExit("未找到项目根目录（需要 docker-compose.yml 和 apps/api）")


def _metadata(root: Path) -> dict[str, object]:
    path = root / ".scaffold.json"
    if not path.exists():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def _run(command: list[str], *, cwd: Path, env: dict[str, str] | None = None) -> int:
    return subprocess.run(command, cwd=cwd, env=env, check=False).returncode


def _command_version(command: str, args: list[str]) -> Check:
    executable = shutil.which(command)
    if not executable:
        return Check(command, False, "未安装")
    result = subprocess.run(
        [executable, *args], capture_output=True, text=True, check=False, timeout=15
    )
    output = (result.stdout or result.stderr).strip().splitlines()
    detail = output[0] if output else executable
    return Check(command, result.returncode == 0, detail)


def _port_available(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def _env_values(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def _metadata_int(metadata: dict[str, object], key: str, default: int) -> int:
    value = metadata.get(key, default)
    return value if isinstance(value, int) and not isinstance(value, bool) else default


def doctor(_: argparse.Namespace) -> int:
    root = _project_root()
    metadata = _metadata(root)
    include_web = bool(metadata.get("include_web", (root / "apps/web").exists()))
    prefix = str(metadata.get("env_prefix", "RAG"))
    api_port = _metadata_int(metadata, "api_port", 8000)
    web_port = _metadata_int(metadata, "web_port", 3000)

    checks = [
        Check("Python", sys.version_info >= (3, 12), sys.version.split()[0]),
        _command_version("uv", ["--version"]),
        _command_version("docker", ["--version"]),
    ]
    compose = (
        subprocess.run(
            ["docker", "compose", "version"], capture_output=True, text=True, check=False
        )
        if shutil.which("docker")
        else None
    )
    checks.append(
        Check(
            "Docker Compose",
            bool(compose and compose.returncode == 0),
            (compose.stdout or compose.stderr).strip() if compose else "Docker 不可用",
        )
    )
    if include_web:
        checks.extend(
            [_command_version("node", ["--version"]), _command_version("npm", ["--version"])]
        )

    env_path = root / ".env"
    values = _env_values(env_path)
    checks.append(Check(".env", env_path.exists(), str(env_path), required=False))
    secret = values.get(f"{prefix}_SECRET_KEY", "")
    checks.append(
        Check(
            f"{prefix}_SECRET_KEY",
            bool(secret and "development-only" not in secret and len(secret) >= 32),
            "已设置" if secret else "未设置；开发环境可启动，生产环境会拒绝运行",
            required=False,
        )
    )
    api_port_available = _port_available(api_port)
    checks.append(
        Check(
            f"API port {api_port}",
            api_port_available,
            "可用" if api_port_available else "已被占用（若服务已启动可忽略）",
            required=False,
        )
    )
    if include_web:
        web_port_available = _port_available(web_port)
        checks.append(
            Check(
                f"Web port {web_port}",
                web_port_available,
                "可用" if web_port_available else "已被占用（若服务已启动可忽略）",
                required=False,
            )
        )
    if shutil.which("docker"):
        result = subprocess.run(["docker", "compose", "config", "--quiet"], cwd=root, check=False)
        checks.append(Check("Compose config", result.returncode == 0, "有效"))

    for check in checks:
        marker = "OK" if check.ok else ("WARN" if not check.required else "FAIL")
        print(f"[{marker:4}] {check.name}: {check.detail}")
    return 1 if any(not check.ok and check.required for check in checks) else 0


def init_project(args: argparse.Namespace) -> int:
    copier = shutil.which("copier")
    if copier:
        command = [copier, "copy"]
    elif shutil.which("uvx"):
        command = ["uvx", "--from", "copier", "copier", "copy"]
    else:
        print("需要 Copier，或安装 uv 以便通过 uvx 临时运行 Copier", file=sys.stderr)
        return 2
    command.extend(["--trust"])
    if args.defaults:
        command.append("--defaults")
    for item in args.data:
        command.extend(["--data", item])
    command.extend([args.source, str(Path(args.destination).expanduser())])
    return _run(command, cwd=Path.cwd())


def dev(_: argparse.Namespace) -> int:
    root = _project_root()
    return _run(["docker", "compose", "up", "--build", "-d"], cwd=root)


def migrate(args: argparse.Namespace) -> int:
    root = _project_root()
    if args.local:
        return _run(["uv", "run", "alembic", "upgrade", "head"], cwd=root / "apps/api")
    return _run(["docker", "compose", "run", "--rm", "migrate"], cwd=root)


def test_project(_: argparse.Namespace) -> int:
    return _run(["make", "test"], cwd=_project_root())


async def _seed(args: argparse.Namespace) -> int:
    from rag_scaffolding.core.security import hash_password
    from rag_scaffolding.db.session import SessionLocal, set_tenant_context
    from rag_scaffolding.models.entities import Membership, Tenant, TenantRole, User
    from rag_scaffolding.services.audit import record_audit

    password = args.password or os.environ.get("RAG_SEED_PASSWORD")
    if not password:
        password = getpass.getpass("Owner password: ")
    if len(password) < 12:
        print("密码至少需要 12 个字符", file=sys.stderr)
        return 2
    async with SessionLocal() as session:
        if await session.scalar(select(func.count()).select_from(User)):
            print("平台已经初始化；seed 不会覆盖现有账号", file=sys.stderr)
            return 1
        tenant = Tenant(name=args.tenant_name, slug=args.tenant_slug)
        user = User(
            email=args.email.lower(),
            display_name=args.display_name,
            password_hash=hash_password(password),
        )
        session.add_all([tenant, user])
        await session.flush()
        membership = Membership(tenant_id=tenant.id, user_id=user.id, role=TenantRole.owner)
        session.add(membership)
        await set_tenant_context(session, tenant.id)
        record_audit(
            session,
            tenant_id=tenant.id,
            actor_user_id=user.id,
            action="platform.seed",
            resource_type="tenant",
            resource_id=tenant.id,
        )
        await session.commit()
    print(f"已创建租户 {args.tenant_slug} 和 Owner {args.email.lower()}")
    return 0


def seed(args: argparse.Namespace) -> int:
    return asyncio.run(_seed(args))


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="rag-scaffold", description="RAG 脚手架开发命令")
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init", help="从 Copier 模板生成新项目")
    init_parser.add_argument("destination")
    init_parser.add_argument("--source", default=DEFAULT_TEMPLATE)
    init_parser.add_argument("--defaults", action="store_true")
    init_parser.add_argument(
        "--data", action="append", default=[], metavar="KEY=VALUE", help="覆盖模板答案"
    )
    init_parser.set_defaults(handler=init_project)

    subparsers.add_parser("doctor", help="检查本机依赖、配置和端口").set_defaults(handler=doctor)
    subparsers.add_parser("dev", help="构建并启动开发栈").set_defaults(handler=dev)

    migrate_parser = subparsers.add_parser("migrate", help="执行数据库迁移")
    migrate_parser.add_argument("--local", action="store_true", help="使用本机 uv 环境")
    migrate_parser.set_defaults(handler=migrate)

    seed_parser = subparsers.add_parser("seed", help="创建首个租户和 Owner")
    seed_parser.add_argument("--email", required=True)
    seed_parser.add_argument("--display-name", default="Platform Owner")
    seed_parser.add_argument("--tenant-name", default="Default Tenant")
    seed_parser.add_argument("--tenant-slug", default="default")
    seed_parser.add_argument("--password", help="也可使用 RAG_SEED_PASSWORD，省略时安全提示输入")
    seed_parser.set_defaults(handler=seed)

    subparsers.add_parser("test", help="运行后端和前端测试").set_defaults(handler=test_project)
    return parser


def main() -> NoReturn:
    args = _parser().parse_args()
    raise SystemExit(args.handler(args))
