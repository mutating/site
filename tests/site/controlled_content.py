"""Deterministic site content shared by browser tests and the frozen reference."""

from __future__ import annotations

import shutil
import tomllib
from datetime import date, timedelta
from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
PROJECT_ROOT = REPOSITORY_ROOT / "site"
FIXTURE_DIRECTORY = Path(__file__).resolve().parent / "fixtures"


def pager_size() -> int:
    """Read the site-wide pagination size so fixtures always span two pages."""

    config = tomllib.loads((PROJECT_ROOT / "hugo.toml").read_text())
    return int(config["pagination"]["pagerSize"])


def copy_controlled_test_content(target: Path) -> None:
    """Create a test content tree that is independent of live editorial posts.

    Browser and template-contract tests need stable documents to exercise, but
    they must not acquire expectations about whichever articles happen to be
    published in ``content/blog`` or ``content/news``. Keep the real section
    pages and author profiles, remove both editorial inventories from the copy,
    and replace them with versioned synthetic fixtures.
    """

    shutil.copytree(PROJECT_ROOT / "content", target)
    blog_directory = target / "blog"
    news_directory = target / "news"
    for section_directory in (blog_directory, news_directory):
        for content_entry in section_directory.iterdir():
            if content_entry.name.startswith("_index."):
                continue
            if content_entry.is_dir():
                shutil.rmtree(content_entry)
            else:
                content_entry.unlink()

    for fixture_post in FIXTURE_DIRECTORY.glob("*-post.md"):
        shutil.copy2(fixture_post, blog_directory / fixture_post.name)
    for fixture_bundle in FIXTURE_DIRECTORY.glob("*-post"):
        if fixture_bundle.is_dir():
            shutil.copytree(
                fixture_bundle,
                blog_directory / fixture_bundle.name,
            )
    for fixture_news in FIXTURE_DIRECTORY.glob("*-news.md"):
        shutil.copy2(fixture_news, news_directory / fixture_news.name)
    for fixture_author in FIXTURE_DIRECTORY.glob("*-author.md"):
        shutil.copy2(fixture_author, target / "authors" / fixture_author.name)
    for fixture_bundle in FIXTURE_DIRECTORY.glob("*-author"):
        if fixture_bundle.is_dir():
            shutil.copytree(
                fixture_bundle,
                target / "authors" / fixture_bundle.name,
            )


def write_paginated_tag_posts(temporary_content: Path) -> None:
    """Create a controlled tag collection that always spans two pages."""

    pager = pager_size()
    blog_directory = temporary_content / "blog"

    for index in range(pager + 2):
        post_number = index + 1
        fixture_date = date(1998, 1, 1) + timedelta(days=index)
        title_period = "." if index == pager + 1 else ""
        (blog_directory / f"tag-pagination-{post_number:02d}.md").write_text(
            "\n".join(
                (
                    "---",
                    f'title: "Controlled tag signal {post_number:02d}{title_period}"',
                    f"date: {fixture_date.isoformat()}T00:00:00Z",
                    f'slug: "tag-pagination-{post_number:02d}"',
                    'description: "A controlled post for tag pagination tests."',
                    "tags:",
                    "  - controlled-pagination",
                    "---",
                    "",
                    "This fixture exists only inside the temporary test site.",
                    "",
                )
            ),
            encoding="utf-8",
        )


def write_paginated_author_posts(temporary_content: Path) -> None:
    """Create an author archive with older posts spanning two pages."""

    pager = pager_size()
    blog_directory = temporary_content / "blog"
    write_author_archive(temporary_content, "test-author")

    for index in range(pager + 2):
        post_number = index + 1
        fixture_date = date(1997, 1, 1) + timedelta(days=index)
        (blog_directory / f"author-pagination-{post_number:02d}.md").write_text(
            "\n".join(
                (
                    "---",
                    f'title: "Controlled author signal {post_number:02d}"',
                    f"date: {fixture_date.isoformat()}T00:00:00Z",
                    f'slug: "author-pagination-{post_number:02d}"',
                    'description: "A controlled post for author pagination tests."',
                    'author: "test-author"',
                    "tags: []",
                    "---",
                    "",
                    "This fixture exists only inside the temporary test site.",
                    "",
                )
            ),
            encoding="utf-8",
        )


def write_paginated_news_posts(temporary_content: Path) -> None:
    """Create a controlled news collection that always spans two pages.

    Dates stay older than the single editorial fixture so the newest-first
    assertion about the controlled announcement keeps its first-card position.
    """

    pager = pager_size()
    news_directory = temporary_content / "news"

    for index in range(pager + 2):
        post_number = index + 1
        fixture_date = date(1996, 2, 1) + timedelta(days=index)
        (news_directory / f"news-pagination-{post_number:02d}.md").write_text(
            "\n".join(
                (
                    "---",
                    f'title: "Controlled news signal {post_number:02d}"',
                    f"date: {fixture_date.isoformat()}T00:00:00Z",
                    f'slug: "news-pagination-{post_number:02d}"',
                    'description: "A controlled post for news pagination tests."',
                    "tags: []",
                    "---",
                    "",
                    "This fixture exists only inside the temporary test site.",
                    "",
                )
            ),
            encoding="utf-8",
        )


def write_author_archive(temporary_content: Path, author_slug: str) -> None:
    """Create the content node that renders one controlled author archive."""

    archive_directory = temporary_content / "author-posts" / author_slug
    archive_directory.mkdir(parents=True)
    (archive_directory / "_index.md").write_text(
        "\n".join(
            (
                "---",
                'title: "Controlled author archive"',
                f'author: "{author_slug}"',
                'type: "author-posts"',
                "---",
                "",
                "Controlled archive content.",
                "",
            )
        ),
        encoding="utf-8",
    )


def build_test_content(temporary_content: Path) -> None:
    """Create the complete deterministic tree used by browser and pixel tests."""

    copy_controlled_test_content(temporary_content)
    write_paginated_tag_posts(temporary_content)
    write_paginated_author_posts(temporary_content)
    write_paginated_news_posts(temporary_content)
    write_author_archive(temporary_content, "test-robot-author")
