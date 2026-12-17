import ast
from pathlib import Path

import pytest

CLI_DIR = Path(__file__).resolve().parents[1] / "app" / "cli"


@pytest.mark.parametrize(
    "path", sorted(p for p in CLI_DIR.glob("*.py") if p.name != "__init__.py"), ids=lambda p: p.name
)
def test_every_cli_ends_with_its_main_guard(path: Path) -> None:
    # Run as a script, Python calls main() when it reaches the guard, so anything defined
    # after it doesn't exist yet. Tests import the module first, which hides that.
    last = ast.parse(path.read_text()).body[-1]
    assert isinstance(last, ast.If)
    assert ast.unparse(last.test) == "__name__ == '__main__'"
