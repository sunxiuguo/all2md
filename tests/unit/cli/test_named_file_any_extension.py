"""A file named on the command line is converted whatever its extension."""

from __future__ import annotations

import bz2
import gzip
import lzma
from pathlib import Path

import pytest

from all2md.cli import main
from all2md.cli.commands.shared import collect_input_files


@pytest.mark.unit
class TestNamedFiles:
    @pytest.mark.parametrize(
        ("name", "compress"),
        [("data.csv.gz", gzip.compress), ("data.csv.bz2", bz2.compress), ("data.csv.xz", lzma.compress)],
    )
    def test_compressed_file_by_path(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str, compress
    ) -> None:
        source = tmp_path / name
        source.write_bytes(compress(b"a,b\n1,2\n"))

        assert main([str(source), "--no-config"]) == 0
        assert "| 1 | 2 |" in capsys.readouterr().out

    def test_extensionless_file_with_format(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        source = tmp_path / "notes"
        source.write_text("# Title\n\nSome **bold** text.\n", encoding="utf-8")

        assert main([str(source), "--no-config", "--format", "markdown"]) == 0
        assert "Some **bold** text." in capsys.readouterr().out

    def test_directory_still_filtered_by_extension(self, tmp_path: Path) -> None:
        (tmp_path / "keep.md").write_text("# Keep\n", encoding="utf-8")
        (tmp_path / "skip.gz").write_bytes(gzip.compress(b"x"))
        (tmp_path / "noext").write_text("x", encoding="utf-8")

        names = [item.display_name.rsplit("/", 1)[-1] for item in collect_input_files([str(tmp_path)])]

        assert names == ["keep.md"]

    def test_explicit_extensions_still_filter_named_files(self, tmp_path: Path) -> None:
        source = tmp_path / "data.csv.gz"
        source.write_bytes(gzip.compress(b"a,b\n"))

        assert collect_input_files([str(source)], extensions=[".md"]) == []

    @pytest.mark.parametrize("absolute", [False, True])
    def test_literal_bracket_file_wins_over_glob(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], absolute: bool
    ) -> None:
        """An existing literal path must not select a glob-match decoy."""
        monkeypatch.chdir(tmp_path)
        source = tmp_path / "file-[19] Quality Manual.md"
        source.write_text("# Correct literal source\n", encoding="utf-8")
        (tmp_path / "file-1 Quality Manual.md").write_text("# Wrong glob decoy\n", encoding="utf-8")
        argument = str(source) if absolute else source.name

        items = collect_input_files([argument])
        assert [path.resolve() for item in items if (path := item.best_path()) is not None] == [source.resolve()]
        assert main([argument, "--no-config"]) == 0
        output = capsys.readouterr().out
        assert "Correct literal source" in output
        assert "Wrong glob decoy" not in output

    def test_literal_bracket_file_respects_explicit_extension_filter(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Existing named files bypass default, but not explicit, extension filtering."""
        monkeypatch.chdir(tmp_path)
        source = tmp_path / "file-[0].odd"
        source.write_text("# Named source\n", encoding="utf-8")
        for argument in (source.name, str(source)):
            items = collect_input_files([argument])
            assert len(items) == 1
            path = items[0].best_path()
            assert path is not None
            assert path.resolve() == source.resolve()
            assert collect_input_files([argument], extensions=[".md"]) == []

    @pytest.mark.parametrize("absolute", [False, True])
    def test_literal_bracket_directory_uses_recursive_and_hidden_rules(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, absolute: bool
    ) -> None:
        """Existing directory names with brackets use directory expansion semantics."""
        monkeypatch.chdir(tmp_path)
        source = tmp_path / "batch[1]"
        source.mkdir()
        (source / "keep.md").write_text("# Keep\n", encoding="utf-8")
        (source / "skip.odd").write_text("Skip\n", encoding="utf-8")
        (source / "sub").mkdir()
        (source / "sub" / "nested.md").write_text("# Nested\n", encoding="utf-8")
        (source / ".hidden").mkdir()
        (source / ".hidden" / "secret.md").write_text("# Hidden fixture\n", encoding="utf-8")
        (tmp_path / "batch1").mkdir()
        (tmp_path / "batch1" / "decoy.md").write_text("# Decoy\n", encoding="utf-8")
        argument = str(source) if absolute else source.name

        def paths(**kwargs: bool) -> set[str]:
            return {
                path.resolve().relative_to(source.resolve()).as_posix()
                for item in collect_input_files([argument], **kwargs)
                if (path := item.best_path()) is not None
            }

        assert paths() == {"keep.md"}
        assert paths(recursive=True) == {"keep.md", "sub/nested.md"}
        assert paths(recursive=True, include_hidden=True) == {"keep.md", "sub/nested.md", ".hidden/secret.md"}

    def test_nonexistent_character_class_still_expands(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Only existing literal paths take priority; real glob inputs still work."""
        monkeypatch.chdir(tmp_path)
        for name in ("file-1.md", "file-2.md", "file-3.md"):
            (tmp_path / name).write_text("# Fixture\n", encoding="utf-8")

        items = collect_input_files(["file-[12].md"])
        assert {item.name for item in items} == {"file-1.md", "file-2.md"}
