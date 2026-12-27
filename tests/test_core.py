import pytest

from scrapper import core
from scrapper.scrape import clean


def urls(**source):
    return [j["url"] for j in core.make_jobs(source)[0]]


def test_range_with_placeholder():
    assert urls(url="https://example.com/list?page={n}&sort=new", start=1, end=2) == [
        "https://example.com/list?page=1&sort=new", "https://example.com/list?page=2&sort=new"]


def test_range_from_a_numbered_link():
    assert urls(url="https://example.com/12/book/chapter-12/", start=3, end=4) == [
        "https://example.com/12/book/chapter-3/", "https://example.com/12/book/chapter-4/"]


@pytest.mark.parametrize("source", [
    {"url": "https://example.com/about", "start": 1, "end": 2},
    {"url": "file:///C:/secret{n}", "start": 1, "end": 2},
    {"url": "https://example.com/{n}", "start": 5, "end": 2},
    {"url": "https://example.com/{n}", "start": 1, "end": 90000},
    {"links": "file:///C:/secret.txt"},
])
def test_bad_sources(source):
    with pytest.raises(ValueError):
        core.make_jobs(source)


def test_links_without_unique_numbers_are_counted():
    jobs, _ = core.make_jobs({"links": "https://a.example/x-1\nnot a link\nhttps://b.example/y-1"})
    assert [j["n"] for j in jobs] == ["1", "2"]


def test_names():
    assert core.safe_name('..\\..\\evil:"name"') == "evil name"
    assert core.safe_name("CON") == "_CON"
    assert core.guess_title("https://example.com/en/book/9/some-title/chapter-{n}") == "Some title"


def test_clean():
    assert clean("Chapter 3: Rain\n\nText.\nAds here\nmore", False, "Ads here") == "Text."
    assert clean("Chapter 3: Rain\n\nText.", True, "") == "Chapter 3: Rain\nText."
