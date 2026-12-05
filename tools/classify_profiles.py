#!/usr/bin/env python3
"""
classify_profiles.py — reparte las skills de ECC entre tres perfiles.

El coste de contexto de MCode no depende del cuerpo de la skill (esa solo se
carga al activarla), sino del bloque <available_skills> que inyecta el nombre y
la descripcion de TODAS las skills visibles en cada turno.

Las skills de la raiz de usuario (~/.minimax/skills/) se listan en todas las
sesiones. Las de proyecto (<repo>/.minimax/skills/) solo en las de ese
proyecto. Por eso el corte se hace por ambito y no por acortar descripciones:
asi no se degrada la senal de activacion de las skills que mas se usan.

  core    -> raiz de usuario. Se ven siempre: contenido, investigacion,
             documentacion, planificacion, agentes, memoria, workflow, git,
             seguridad basica, negocio. El nucleo de ECC mas lo transversal.
  dev     -> ambito de proyecto. Ingenieria general y stacks: se activan en
             los repos donde se programa (tools/activate_stack.sh).
  library -> ambito de proyecto. Verticales poco frecuentes y stacks
             especificos: se activan bajo demanda.

Los perfiles se materializan como YAML explicito, no como una heuristica
opaca: el usuario puede editar la lista a mano.

Uso:
  python3 tools/classify_profiles.py --skills <raiz> --out profiles
"""

from __future__ import annotations

import argparse
from pathlib import Path

# Familias de lenguaje y framework. Se ancla a token completo: "go-" dentro de
# "django-" no cuenta, y "r-" no captura "error-handling".
LANGUAGE_FAMILIES = {
    "android", "angular", "csharp", "compose", "cpp", "dart", "django", "dotnet",
    "elixir", "express", "fastapi", "fsharp", "flutter", "gdscript", "godot",
    "go", "golang", "gradle", "java", "jpa", "kotlin", "laravel", "mybatis",
    "nestjs", "nextjs", "nuxt", "nuxt4", "perl", "php", "python", "pytorch",
    "quarkus", "rails", "react", "ruby", "rust", "scala", "spring", "springboot",
    "swift", "swiftui", "typescript", "vue", "vite",
}

# Verticales de dominio poco frecuente: lista exacta, sin heuristica.
LIBRARY_EXACT = {
    # Salud
    "healthcare-cdss-patterns", "healthcare-emr-patterns", "healthcare-eval-harness",
    "healthcare-phi-compliance", "hipaa-compliance",
    # Red e infraestructura domestica
    "cisco-ios-patterns", "netmiko-ssh-automation", "network-bgp-diagnostics",
    "network-config-validation", "network-interface-health",
    "homelab-network-readiness", "homelab-network-setup", "homelab-pihole-dns",
    "homelab-vlan-segments", "homelab-vlan-segmentation", "homelab-wireguard-vpn",
    # Negocio y operaciones poco frecuentes
    "carrier-relationship-management", "counterparty-channel-discipline",
    "customs-trade-compliance", "customer-billing-ops", "energy-procurement",
    "esign-field-placement", "finance-billing-ops", "inventory-demand-planning",
    "lead-intelligence", "logistics-exception-management", "master-agreement-generator",
    "production-scheduling", "returns-reverse-logistics",
    "investor-materials", "investor-outreach",
    # Cripto y trading
    "agent-payment-x402", "defi-amm-security", "evm-token-decimals",
    "llm-trading-agent-security", "prediction-market-oracle-research",
    "prediction-market-risk-review", "roundhouse-x402",
    # Verticales varios
    "bengali-nlp", "yoruba-localization-testing", "osint-investigation",
    "blender-motion-state-inspection", "manim-video", "remotion-video-creation",
    "videodb", "ios-icon-gen", "fal-ai-media", "tasteforge-video",
    "motion-advanced", "motion-foundations", "motion-patterns",
    "i18n-sync", "windows-desktop-e2e", "web-perimeter-owasp-2025-audit",
    # Proveedores y experimental
    "ito-baskets", "ito-compute", "ito-inference", "ito-training",
    "nasiko-control-plane", "flox-environments", "leanrea",
    "santa-loop", "santa-method", "nanoclaw-repl", "openclaw-persona-forge",
    "hermes-imports", "generating-python-installer",
    # FAN (harness experimental)
    "gan-build", "gan-design", "gan-style-harness",
    # Publicaciones cientificas
    "scientific-db-openalex-database", "scientific-db-pubmed-database",
    "scientific-db-uspto-database", "scientific-pkg-gget",
    "scientific-thinking-literature-review", "scientific-thinking-scholar-evaluation",
}

# Ingenieria general: transversales al desarrollo pero no al trabajo editorial.
# Van al ambito de proyecto.
DEV_EXACT = {
    "api-connector-builder", "api-design", "backend-patterns", "browser-qa",
    "build-fix", "bun-runtime", "click-path-audit", "clickhouse-io",
    "codehealth-mcp", "coding-standards", "content-hash-cache-patterns",
    "contract-first", "data-scraper-agent", "data-throughput-accelerator",
    "database-migrations", "deployment-patterns", "docker-patterns",
    "e2e-testing", "error-handling", "feature-dev", "foundation-models-on-device",
    "frontend-patterns", "hexagonal-architecture", "kubernetes-patterns",
    "latency-critical-systems", "mcp-dependency-review", "mcp-server-patterns",
    "module-governance", "module-regression", "multi-backend", "multi-frontend",
    "mysql-patterns", "nodejs-keccak256", "plankton-code-quality", "pm2",
    "postgres-patterns", "prisma-patterns", "production-audit",
    "recsys-pipeline-architect", "redis-patterns", "refactor-clean", "repo-scan",
    "terraform-patterns", "test-coverage", "tinystruct-patterns",
    "workspace-surface-audit", "ml-adoption-playbook", "mle-workflow",
    "security-bounty-hunter", "security-review", "security-scan",
    "test-collaboration", "setup-pm", "conventional-commit-review",
    "issue-review", "review-pr", "pr",
}


def _tokens(name: str) -> list[str]:
    return [t for t in name.split("-") if t]


def classify(name: str) -> str:
    if name in LIBRARY_EXACT:
        return "library"
    toks = set(_tokens(name))
    if toks & LANGUAGE_FAMILIES:
        return "library"
    if name in DEV_EXACT:
        return "dev"
    return "core"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skills", required=True, help="Raiz de skills instaladas")
    ap.add_argument("--out", required=True, help="Directorio de salida de perfiles")
    args = ap.parse_args()

    root = Path(args.skills)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    buckets = {"core": [], "dev": [], "library": []}
    for d in sorted(p for p in root.iterdir() if p.is_dir()):
        if not (d / "SKILL.md").is_file():
            continue
        buckets[classify(d.name)].append(d.name)

    for tier, names in buckets.items():
        lines = [
            f"# Perfil {tier.upper()} — generado por tools/classify_profiles.py.",
            "# Editalo a mano si quieres reequilibrar el reparto.",
            "skills:",
        ]
        lines += [f"  - {n}" for n in names]
        (out / f"{tier}.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")

    def desc_chars(names):
        total = 0
        for n in names:
            text = (root / n / "SKILL.md").read_text(encoding="utf-8", errors="replace")
            for line in text.split("\n"):
                if line.startswith("description:"):
                    total += len(line.strip()) - len("description:")
                    total += len(" - ") + len(n) + len(": ")
                    break
        return total

    c, d, l = (desc_chars(buckets[t]) for t in ("core", "dev", "library"))
    total = c + d + l
    print(f"core    : {len(buckets['core']):4} skills  ->  ~{c:6} chars (~{int(c/3.7):5} tokens) EN CADA TURNO")
    print(f"dev     : {len(buckets['dev']):4} skills  ->  ~{d:6} chars (~{int(d/3.7):5} tokens) solo en repos de codigo")
    print(f"library : {len(buckets['library']):4} skills  ->  ~{l:6} chars (~{int(l/3.7):5} tokens) bajo demanda")
    print()
    print(f"Ahora   : ~{int(total/3.7)} tokens de catalogo ECC por turno")
    print(f"Con core: ~{int(c/3.7)} tokens por turno  ->  ahorro de ~{int((total-c)/3.7)} tokens "
          f"({int(100*(total-c)/total)}%)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
