import pytest

from nyx import run
from nyx.errors import SemanticError


def test_project_module_can_be_imported_with_alias(tmp_path):
    (tmp_path / "geometry.nyx").write_text(
        "fn area(side) { return side * side }\n", encoding="utf-8"
    )
    output = []
    run(
        "import geometry as geo\nprint(geo.area(5))",
        output=output.append,
        source_path=tmp_path / "main.nyx",
    )
    assert output == [25]


def test_alias_is_the_name_declared_in_the_importing_scope(tmp_path):
    (tmp_path / "constants.nyx").write_text("let answer = 42\n", encoding="utf-8")
    output = []
    run(
        "import constants as values\nprint(values.answer)",
        output=output.append,
        source_path=tmp_path / "main.nyx",
    )
    assert output == [42]


def test_private_project_module_function_is_not_public(tmp_path):
    (tmp_path / "internal.nyx").write_text(
        "fn _secret() { return 7 }\nfn public() { return 9 }\n",
        encoding="utf-8",
    )
    with pytest.raises(SemanticError, match="no public member '_secret'"):
        run(
            "import internal as api\nprint(api._secret())",
            output=lambda value: None,
            source_path=tmp_path / "main.nyx",
        )


def test_private_project_module_value_is_not_public(tmp_path):
    (tmp_path / "settings.nyx").write_text(
        "let _token = 123\nlet visible = 1\n", encoding="utf-8"
    )
    with pytest.raises(SemanticError, match="no public member '_token'"):
        run(
            "import settings\nprint(settings._token)",
            output=lambda value: None,
            source_path=tmp_path / "main.nyx",
        )


def test_alias_does_not_leave_original_module_name_bound(tmp_path):
    (tmp_path / "constants.nyx").write_text("let answer = 42\n", encoding="utf-8")
    with pytest.raises(SemanticError, match="Undefined variable 'constants'"):
        run(
            "import constants as values\nprint(constants.answer)",
            output=lambda value: None,
            source_path=tmp_path / "main.nyx",
        )
