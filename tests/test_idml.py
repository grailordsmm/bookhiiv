import sys
from zipfile import ZipFile

import pytest
from lxml import etree as ET

from backend.__main__ import main
from backend.epub import build, compare
from backend.idml import extract_idml
from backend.model import Book
from examples.idml_sample import sample, write


def read(tmp_path, parts):
    src = tmp_path / "book.idml"
    write(src, parts)
    return extract_idml(src, language="en", title="Coast", author="Lee")


def test_inventory(tmp_path):
    parts = sample()
    book, stats = read(tmp_path, parts)
    assert stats["readingOrder"] == ["head", "art", "last"]
    assert [f["frame"] for f in stats["threads"]["a"]] == ["head", "tail"]
    assert stats["threads"]["a"][1] == {
        "frame": "tail",
        "page": 1,
        "xPt": 210,
        "yPt": 30,
        "widthPt": 160,
        "heightPt": 200,
    }
    assert [p.number for p in book.source.pages] == [1, 2]
    assert [b.sourceRef for b in book.blocks()] == [
        "a/p1",
        "a/p2",
        "art",
        "b/p1",
        "b/p2",
    ]
    assert book.sections[0].blocks[2].bounds.yPt == 280
    assert [w.code for w in book.warnings] == ["font-unverified"]
    assert [n.label for n in book.toc] == ["The Tide", "The Crossing"]
    restored = Book.restore(book.model_dump_json(), book._files)
    for mode in ("preserve", "classic"):
        dest = tmp_path / (mode + ".epub")
        build(restored, mode, dest)
        compare(restored, dest, mode)
        with ZipFile(dest) as z:
            bodies = [
                ET.fromstring(z.read(f"EPUB/sec{i}.xhtml")).find("{*}body")
                for i in (1, 2)
            ]
            assert ["".join(b.itertext()) for b in bodies] == [
                "The TideMara & José walked home.",
                "The CrossingAt dusk, we sailed home.",
            ]
            assert [b.findtext(".//{*}em") for b in bodies] == ["home.", "home."]
            (img,) = bodies[0].findall(".//{*}img")
            assert img.get("alt") == "Sun above two waves"
            assert z.read("EPUB/" + img.get("src")) == parts["Links/coast.png"]
            if mode == "preserve":
                assert b"text-align:center" in z.read("EPUB/book.css")


S = "Spreads/Spread_a.xml"


@pytest.mark.parametrize(
    "file,old,new,reason",
    [
        (S, 'NextTextFrame="tail"', 'NextTextFrame="unknown"', "Broken"),
        (S, 'PreviousTextFrame="head"', 'PreviousTextFrame="last"', "Inconsistent"),
        (S, 'PreviousTextFrame="n"', 'PreviousTextFrame="tail"', "Cycle"),
        (S, 'ParentStory="a"', 'ParentStory="b"', "ownership"),
        (S, "210 30", "40 30", "overlapping"),
        (S, "210 30", "410 30", "off-page"),
        (S, "1 0 0 1", "0 1 -1 0", "transformed"),
        (S, "Links/coast.png", "file:///C:/private.png", "external"),
        (S, "Links/coast.png", "https://example.org/img.png", "external"),
        (
            "Stories/Story_a.xml",
            "<Content>home.",
            "<Footnote/><Content>home.",
            "complex",
        ),
        (
            "Stories/Story_a.xml",
            "CharacterStyle/Emphasis",
            "CharacterStyle/Unknown",
            "Missing",
        ),
        ("designmap.xml", "<Document", "<!DOCTYPE Document><Document", "doctype"),
    ],
)
def test_review(tmp_path, file, old, new, reason):
    parts = sample()
    parts[file] = parts[file].replace(old, new)
    with pytest.raises(ValueError, match=reason):
        read(tmp_path, parts)


@pytest.mark.parametrize(
    "name", ["../evil.xml", "/evil.xml", "Links/COAST.png", "evil.jsx"]
)
def test_unsafe(tmp_path, name):
    with pytest.raises(ValueError, match="Unsafe|Unsupported"):
        read(tmp_path, {**sample(), name: "<root/>"})


@pytest.mark.parametrize(
    "suffix,flags,message",
    [
        ("indd", [], "Export IDML or EPUB"),
        ("idml", ["--layout", "fixed"], "reflow only"),
        (
            "idml",
            [
                "--language",
                "en",
                "--title",
                "Test",
                "--author",
                "Lee",
                "--design",
                "modern",
            ],
            "Missing or external",
        ),
    ],
)
def test_no_output(tmp_path, monkeypatch, capsys, suffix, flags, message):
    source = tmp_path / ("input." + suffix)
    dest = tmp_path / "test.epub"
    parts = sample()
    del parts["Links/coast.png"]
    write(source, parts)
    original = source.read_bytes()
    monkeypatch.setattr(sys, "argv", ["backend", str(source), str(dest), *flags])
    with pytest.raises(SystemExit):
        main()
    assert message in capsys.readouterr().err
    assert not dest.exists() and source.read_bytes() == original


def test_missing_font_and_inherited_emphasis(tmp_path):
    parts = sample()
    parts["designmap.xml"] = parts["designmap.xml"].replace(
        "</Document>", '<idPkg:Fonts src="Resources/Fonts.xml"/></Document>'
    )
    parts["Resources/Fonts.xml"] = (
        '<idPkg:Fonts xmlns:idPkg="http://ns.adobe.com/AdobeInDesign/idml/1.0/packaging"><FontFamily><Font FontFamily="Harbour Serif" Status="NotAvailable"/></FontFamily></idPkg:Fonts>'
    )
    parts["Resources/Styles.xml"] = parts["Resources/Styles.xml"].replace(
        'FontStyle="Italic"',
        'BasedOn="CharacterStyle/Base"/><CharacterStyle Self="CharacterStyle/Base" FontStyle="Bold Italic"',
    )
    book, _ = read(tmp_path, parts)
    assert book.warnings[0].code == "font-missing"
    assert book.sections[0].blocks[1].runs[1].marks == ["bold", "italic"]


def test_thread_beats_geometry(tmp_path):
    parts = sample()
    parts[S] = parts[S].replace("210 30", "210 10")
    _, stats = read(tmp_path, parts)
    assert [f["frame"] for f in stats["threads"]["a"]] == ["head", "tail"]
