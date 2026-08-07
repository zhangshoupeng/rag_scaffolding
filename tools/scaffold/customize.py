from __future__ import annotations

import argparse
import json
import re
import shutil
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

BASE_PROJECT_SLUG = "rag-scaffolding"
BASE_PYTHON_PACKAGE = "rag_scaffolding"
BASE_API_PACKAGE = "rag-scaffolding-api"
BASE_WEB_PACKAGE = "rag-scaffolding-web"
BASE_IMAGE_REGISTRY = "ghcr.io/zhangshoupeng"


@dataclass(frozen=True)
class Answers:
    project_name: str
    project_slug: str
    python_package: str
    api_package_name: str
    web_package_name: str
    env_prefix: str
    image_registry: str
    api_port: int
    web_port: int
    include_web: bool
    include_clamav: bool
    include_helm: bool
    include_observability_stack: bool
    license_name: str
    copyright_holder: str


def _bool(value: str) -> bool:
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise argparse.ArgumentTypeError(f"invalid boolean: {value}")


def _remove_compose_service(content: str, service: str) -> str:
    pattern = re.compile(
        rf"(?ms)^  {re.escape(service)}:\n.*?(?=^  [a-zA-Z0-9][a-zA-Z0-9_-]*:\n|^volumes:\n|\Z)"
    )
    return pattern.sub("", content)


def _remove_yaml_job(content: str, job: str) -> str:
    pattern = re.compile(rf"(?ms)^  {re.escape(job)}:\n.*?(?=^  [a-zA-Z0-9_-]+:\n|\Z)")
    return pattern.sub("", content)


def _remove_make_target(content: str, target: str) -> str:
    pattern = re.compile(rf"(?ms)^{re.escape(target)}:\n(?:\t.*\n|\n)*")
    return pattern.sub("", content)


def _remove_helm_document(path: Path, marker: str) -> None:
    if not path.exists():
        return
    documents = path.read_text(encoding="utf-8").split("\n---\n")
    kept = [document for document in documents if marker not in document]
    path.write_text("\n---\n".join(kept).rstrip() + "\n", encoding="utf-8")


def _render_markdown_features(root: Path, answers: Answers) -> None:
    features = {
        "web": answers.include_web,
        "clamav": answers.include_clamav,
        "helm": answers.include_helm,
        "observability": answers.include_observability_stack,
    }
    for path in root.rglob("*.md"):
        content = path.read_text(encoding="utf-8")
        for feature, enabled in features.items():
            pattern = re.compile(
                rf"(?ms)<!-- scaffold:{feature}:start -->\n?(.*?)"
                rf"<!-- scaffold:{feature}:end -->\n?"
            )
            content = pattern.sub(
                lambda match, keep=enabled: match.group(1) if keep else "", content
            )
        path.write_text(content, encoding="utf-8")


def _render_generated_readme(root: Path, answers: Answers) -> None:
    path = root / "README.md"
    content = path.read_text(encoding="utf-8")
    replacement = (
        "## Template Updates\n\n"
        "该项目由 Copier 模板生成，答案保存在 `.copier-answers.yml`。在干净的 Git 工作区中运行 "
        "`copier update --trust` 同步模板修复；不要手工修改答案文件。\n\n"
    )
    content = re.sub(
        r"(?ms)<!-- scaffold:template-source:start -->\n.*?"
        r"<!-- scaffold:template-source:end -->\n?",
        replacement,
        content,
    )
    profile = ["API", "Worker", "transactional outbox"]
    if answers.include_web:
        profile.append("Web")
    if answers.include_clamav:
        profile.append("ClamAV")
    if answers.include_helm:
        profile.append("Helm")
    if answers.include_observability_stack:
        profile.append("local observability stack")
    content = content.replace(
        "<!-- scaffold:generated-profile -->",
        f"> Generated profile: {', '.join(profile)}.\n",
    )
    path.write_text(content, encoding="utf-8")


def _prune_features(root: Path, answers: Answers) -> None:
    _render_markdown_features(root, answers)
    _render_generated_readme(root, answers)
    compose_path = root / "docker-compose.yml"
    compose = compose_path.read_text(encoding="utf-8")

    if not answers.include_web:
        shutil.rmtree(root / "apps/web", ignore_errors=True)
        compose = _remove_compose_service(compose, "web")

        makefile = root / "Makefile"
        make = makefile.read_text(encoding="utf-8")
        make = _remove_make_target(make, "web")
        make = _remove_make_target(make, "open-web")
        make = (
            "\n".join(line for line in make.splitlines() if "apps/web" not in line)
            + "\n"
        )
        make = make.replace(" web ", " ").replace(" open-web", "")
        makefile.write_text(make, encoding="utf-8")

        workflow = root / ".github/workflows/ci.yml"
        ci = _remove_yaml_job(workflow.read_text(encoding="utf-8"), "frontend")
        ci = ci.replace("frontend, ", "").replace(", frontend", "")
        ci = "\n".join(
            line for line in ci.splitlines() if "apps/web/Dockerfile" not in line
        )
        workflow.write_text(ci.rstrip() + "\n", encoding="utf-8")

        release_workflow = root / ".github/workflows/release.yml"
        if release_workflow.exists():
            release = release_workflow.read_text(encoding="utf-8")
            release = re.sub(
                r"(?m)^          - component: web\n"
                r"            dockerfile: apps/web/Dockerfile\n"
                r'            target: ""\n',
                "",
                release,
            )
            release_workflow.write_text(release, encoding="utf-8")

        _remove_helm_document(
            root / "deploy/helm/rag-scaffolding/templates/deployments.yaml", "-web"
        )
        _remove_helm_document(
            root / "deploy/helm/rag-scaffolding/templates/service.yaml", "-web"
        )
        _remove_helm_document(
            root / "deploy/helm/rag-scaffolding/templates/ingress.yaml", "service: web"
        )

    if not answers.include_clamav:
        compose = _remove_compose_service(compose, "clamav")
        compose = re.sub(
            r"(?m)^      clamav: \{ condition: service_healthy \}\n", "", compose
        )
        compose = re.sub(
            r"(?m)^  RAG_CLAMAV_HOST: clamav$", '  RAG_CLAMAV_HOST: ""', compose
        )

    if not answers.include_observability_stack:
        for service in ("otel-collector", "prometheus", "tempo", "grafana"):
            compose = _remove_compose_service(compose, service)
        shutil.rmtree(root / "observability", ignore_errors=True)

    compose_path.write_text(compose.rstrip() + "\n", encoding="utf-8")

    if not answers.include_helm:
        shutil.rmtree(root / "deploy/helm", ignore_errors=True)


def _rename_package(root: Path, package_name: str) -> None:
    source = root / "apps/api/src" / BASE_PYTHON_PACKAGE
    target = root / "apps/api/src" / package_name
    if source == target or not source.exists():
        return
    if target.exists():
        for item in source.rglob("*"):
            if item.is_file():
                destination = target / item.relative_to(source)
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, destination)
        shutil.rmtree(source)
    else:
        source.rename(target)


def _rename_helm_chart(root: Path, project_slug: str) -> None:
    source = root / "deploy/helm" / BASE_PROJECT_SLUG
    target = root / "deploy/helm" / project_slug
    if source == target or not source.exists():
        return
    if target.exists():
        shutil.rmtree(target)
    source.rename(target)


def _replace_project_identifiers(root: Path, answers: Answers) -> None:
    replacements = (
        ("RAG Scaffolding", answers.project_name),
        (BASE_API_PACKAGE, answers.api_package_name),
        (BASE_WEB_PACKAGE, answers.web_package_name),
        (BASE_PROJECT_SLUG, answers.project_slug),
        (BASE_PYTHON_PACKAGE, answers.python_package),
        (BASE_IMAGE_REGISTRY, answers.image_registry.rstrip("/")),
        ("RAG_", f"{answers.env_prefix}_"),
    )
    ignored = {
        root / ".copier-answers.yml",
        root / "tools/scaffold/customize.py",
        root / ".scaffold.json",
    }
    for path in root.rglob("*"):
        if not path.is_file() or path in ignored:
            continue
        try:
            content = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        updated = content
        for old, new in replacements:
            updated = updated.replace(old, new)
        if updated != content:
            path.write_text(updated, encoding="utf-8")


def _configure_ports(root: Path, answers: Answers) -> None:
    compose_path = root / "docker-compose.yml"
    compose = compose_path.read_text(encoding="utf-8")
    compose = compose.replace(
        'ports: ["8000:8000"]', f'ports: ["{answers.api_port}:8000"]'
    )
    compose = compose.replace(
        'ports: ["3000:3000"]', f'ports: ["{answers.web_port}:3000"]'
    )
    compose = compose.replace(
        "http://localhost:3000", f"http://localhost:{answers.web_port}"
    ).replace("http://127.0.0.1:3000", f"http://127.0.0.1:{answers.web_port}")
    compose_path.write_text(compose, encoding="utf-8")

    makefile = root / "Makefile"
    make = makefile.read_text(encoding="utf-8")
    make = make.replace("--port 8000", f"--port {answers.api_port}")
    make = make.replace("localhost:3000", f"localhost:{answers.web_port}")
    make = make.replace(":8000/api/v1/docs", f":{answers.api_port}/api/v1/docs")
    makefile.write_text(make, encoding="utf-8")

    web_package = root / "apps/web/package.json"
    if web_package.exists() and answers.web_port != 3000:
        content = web_package.read_text(encoding="utf-8")
        content = content.replace(
            '"dev": "next dev --hostname 0.0.0.0"',
            f'"dev": "next dev --hostname 0.0.0.0 --port {answers.web_port}"',
        )
        web_package.write_text(content, encoding="utf-8")


def _configure_release_registry(root: Path, answers: Answers) -> None:
    path = root / ".github/workflows/release.yml"
    if not path.exists() or answers.image_registry.startswith("ghcr.io/"):
        return
    content = path.read_text(encoding="utf-8")
    registry_host = answers.image_registry.split("/", 1)[0]
    content = content.replace("registry: ghcr.io", f"registry: {registry_host}")
    content = content.replace(
        "username: ${{ github.actor }}", "username: ${{ vars.REGISTRY_USERNAME }}"
    )
    content = content.replace(
        "password: ${{ secrets.GITHUB_TOKEN }}",
        "password: ${{ secrets.REGISTRY_TOKEN }}",
    )
    path.write_text(content, encoding="utf-8")


def _write_license(root: Path, answers: Answers) -> None:
    path = root / "LICENSE"
    if answers.license_name == "Apache-2.0":
        if path.exists():
            content = path.read_text(encoding="utf-8")
            content = re.sub(
                r"Copyright \d{4} .*",
                f"Copyright {datetime.now(UTC).year} {answers.copyright_holder}",
                content,
                count=1,
            )
            path.write_text(content, encoding="utf-8")
        return
    if answers.license_name == "MIT":
        path.write_text(
            "MIT License\n\n"
            f"Copyright (c) {datetime.now(UTC).year} {answers.copyright_holder}\n\n"
            "Permission is hereby granted, free of charge, to any person obtaining a copy "
            'of this software and associated documentation files (the "Software"), to deal '
            "in the Software without restriction, including without limitation the rights "
            "to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies "
            "of the Software, and to permit persons to whom the Software is furnished to do "
            "so, subject to the following conditions:\n\n"
            "The above copyright notice and this permission notice shall be included in all "
            "copies or substantial portions of the Software.\n\n"
            'THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR '
            "IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS "
            "FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR "
            "COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER "
            "IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION "
            "WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.\n",
            encoding="utf-8",
        )
        return
    path.unlink(missing_ok=True)


def customize(root: Path, answers: Answers) -> None:
    _prune_features(root, answers)
    _rename_package(root, answers.python_package)
    _rename_helm_chart(root, answers.project_slug)
    _replace_project_identifiers(root, answers)
    _configure_ports(root, answers)
    _configure_release_registry(root, answers)
    _write_license(root, answers)
    metadata = {**asdict(answers), "schema_version": 1}
    (root / ".scaffold.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def parse_args() -> Answers:
    parser = argparse.ArgumentParser(
        description="Apply Copier answers to the generated project"
    )
    parser.add_argument("--project-name", required=True)
    parser.add_argument("--project-slug", required=True)
    parser.add_argument("--python-package", required=True)
    parser.add_argument("--api-package-name", required=True)
    parser.add_argument("--web-package-name", required=True)
    parser.add_argument("--env-prefix", required=True)
    parser.add_argument("--image-registry", required=True)
    parser.add_argument("--api-port", type=int, required=True)
    parser.add_argument("--web-port", type=int, default=3000)
    parser.add_argument("--include-web", type=_bool, required=True)
    parser.add_argument("--include-clamav", type=_bool, required=True)
    parser.add_argument("--include-helm", type=_bool, required=True)
    parser.add_argument("--include-observability-stack", type=_bool, required=True)
    parser.add_argument("--license-name", required=True)
    parser.add_argument("--copyright-holder", required=True)
    namespace = parser.parse_args()
    return Answers(**vars(namespace))


if __name__ == "__main__":
    customize(Path.cwd(), parse_args())
