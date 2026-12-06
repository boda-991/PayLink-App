from pathlib import Path

root = Path(__file__).parent

for d in ["shared", "core"]:
    (root / d).mkdir(parents=True, exist_ok=True)
    (root / d / "__init__.py").touch()

modules = ["wallet", "ledger", "payments"]
parts = ["model", "schemas", "repository", "service", "router"]

for m in modules:
    mod_dir = root / "modules" / m
    mod_dir.mkdir(parents=True, exist_ok=True)
    (mod_dir / "__init__.py").touch()
    for p in parts:
        (mod_dir / f"{p}.py").touch()

print("structure created")
