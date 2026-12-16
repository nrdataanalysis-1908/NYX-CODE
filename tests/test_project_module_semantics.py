import pytest

from nyx import run
from nyx.errors import RuntimeNyxError, SemanticError


def test_project_module_unknown_member_is_rejected_before_execution(tmp_path):
    (tmp_path / "geometry.nyx").write_text(
        "fn area(side) { return side * side }\n", encoding="utf-8"
    )
    with pytest.raises(SemanticError, match="has no public member 'missing'"):
        run(
            "import geometry\nprint(geometry.missing)",
            output=lambda value: None,
            source_path=tmp_path / "main.nyx",
        )


def test_project_module_function_arity_is_checked_before_execution(tmp_path):
    (tmp_path / "geometry.nyx").write_text(
        "fn area(width, height) { return width * height }\n", encoding="utf-8"
    )
    with pytest.raises(SemanticError, match="expects 2 argument"):
        run(
            "import geometry\nprint(geometry.area(4))",
            output=lambda value: None,
            source_path=tmp_path / "main.nyx",
        )


def test_project_module_literal_return_type_flows_to_call_site(tmp_path):
    (tmp_path / "constants.nyx").write_text(
        "fn answer() { return 42 }\n", encoding="utf-8"
    )
    with pytest.raises(SemanticError, match="numeric operands"):
        run(
            'import constants\nprint(constants.answer() + "invalid")',
            output=lambda value: None,
            source_path=tmp_path / "main.nyx",
        )


def test_project_module_top_level_value_type_flows_to_member_access(tmp_path):
    (tmp_path / "constants.nyx").write_text(
        'let label = "NYX"\n', encoding="utf-8"
    )
    with pytest.raises(SemanticError, match="numeric operands"):
        run(
            "import constants\nprint(constants.label + 1)",
            output=lambda value: None,
            source_path=tmp_path / "main.nyx",
        )


def test_project_module_known_function_signature_remains_executable(tmp_path):
    (tmp_path / "geometry.nyx").write_text(
        "fn area(width, height) { return width * height }\n",
        encoding="utf-8",
    )
    output = []
    run(
        "import geometry\nprint(geometry.area(6, 7))",
        output=output.append,
        source_path=tmp_path / "main.nyx",
    )
    assert output == [42]


def test_project_module_semantic_resolution_supports_sibling_imports(tmp_path):
    (tmp_path / "constants.nyx").write_text(
        "let factor = 3\n", encoding="utf-8"
    )
    (tmp_path / "geometry.nyx").write_text(
        "import constants\n"
        "fn scaled_area(side) { return side * side * constants.factor }\n",
        encoding="utf-8",
    )
    output = []
    run(
        "import geometry\nprint(geometry.scaled_area(4))",
        output=output.append,
        source_path=tmp_path / "main.nyx",
    )
    assert output == [48]


def test_project_module_static_resolution_does_not_escape_source_directory(tmp_path):
    outside = tmp_path.parent / "outside_module.nyx"
    outside.write_text("let secret = 1\n", encoding="utf-8")
    project = tmp_path / "project"
    project.mkdir()
    with pytest.raises(SemanticError, match="Project module 'outside_module' was not found"):
        run(
            "import outside_module",
            output=lambda value: None,
            source_path=project / "main.nyx",
        )



def test_conditional_project_function_return_stays_unknown_until_runtime(tmp_path):
    (tmp_path / "logic.nyx").write_text(
        "fn maybe(flag) { if (flag) { return 1 } }\n", encoding="utf-8"
    )
    with pytest.raises(RuntimeNyxError, match="numeric operands"):
        run(
            'import logic\nprint(logic.maybe(true) + "invalid")',
            output=lambda value: None,
            source_path=tmp_path / "main.nyx",
        )
