from datetime import date
from pathlib import Path

from app.version import get_version_history, parse_changelog


def test_parse_changelog_builds_release_sections_and_counts():
    list_releases = parse_changelog(
        """# Changelog

## [2.0.0] - 2026-09-01

### Added

- First feature.
- Second feature.

### Fixed

- One fix.

## [1.0.0] - 2026-01-01

### Notes

- Initial release.
"""
    )

    assert [item["version"] for item in list_releases] == ["2.0.0", "1.0.0"]
    assert list_releases[0]["date"] == "2026-09-01"
    assert list_releases[0]["change_count"] == 3
    assert list_releases[0]["sections"][1] == {
        "title": "Fixed",
        "items": ["One fix."],
    }


def test_repository_changelog_contains_current_release():
    dict_history = get_version_history()

    current = dict_history["current"]
    releases = dict_history["releases"]
    version = current["version"]
    assert releases[0]["version"] == version
    assert releases[0]["date"] == date.fromisoformat(current["release_date"]).isoformat()
    assert not releases[0].get("reconstructed")
    assert all(entry["change_count"] > 0 for entry in releases)
    versions = [tuple(map(int, entry["version"].split("."))) for entry in releases]
    assert versions == sorted(set(versions), reverse=True)

    root = Path(__file__).resolve().parents[2]
    assert f"Current version: **{version}**" in (root / "README.md").read_text(encoding="utf-8")
    guide = (root / "docs/VERSIONING.md").read_text(encoding="utf-8")
    current_section = guide.split("## Current Version")[1].split("## Version Policy")[0]
    assert f"\n{version}\n" in current_section
    assert current["release_date"] in current_section


def test_reconstructed_versions_are_distinct_from_recorded_releases():
    releases = get_version_history()["releases"]
    index = {entry["version"]: entry for entry in releases}
    reconstructed = [entry["version"] for entry in releases if entry.get("reconstructed")]
    assert "3.3.2" not in reconstructed and "4.9.1" not in reconstructed
    assert "4.0.0" in reconstructed
    assert index["4.0.0"]["sections"][0]["title"] == "Breaking Changes"
    assert index["4.0.0"]["change_count"] == 3
