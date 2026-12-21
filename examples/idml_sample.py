"""Synthetic IDML inventory with deliberately scrambled XML and frame ordering."""

from io import BytesIO
from zipfile import ZipFile

from PIL import Image, ImageDraw

NS = "http://ns.adobe.com/AdobeInDesign/idml/1.0/packaging"


def sample():
    def wrap(tag, body):
        return f'<idPkg:{tag} xmlns:idPkg="{NS}" DOMVersion="18.0">{body}</idPkg:{tag}>'

    def frame(name, x, y, w, h, story=None, previous="n", following="n"):
        points = "".join(
            f'<PathPointType Anchor="{a} {b}" LeftDirection="{a} {b}" RightDirection="{a} {b}"/>'
            for a, b in ((0, 0), (w, 0), (w, h), (0, h))
        )
        geom = f'<Properties><PathGeometry><GeometryPathType PathOpen="false"><PathPointArray>{points}</PathPointArray></GeometryPathType></PathGeometry></Properties>'
        base = f'Self="{name}" ItemTransform="1 0 0 1 {x} {y}"'
        if story:
            return f'<TextFrame {base} ParentStory="{story}" PreviousTextFrame="{previous}" NextTextFrame="{following}">{geom}</TextFrame>'
        return f'<Rectangle {base}>{geom}<Image Self="photo"><Link Self="link" LinkResourceURI="Links/coast.png"/></Image><ObjectExportOption><Properties><CustomAltText type="string">Sun above two waves</CustomAltText></Properties></ObjectExportOption></Rectangle>'

    def spread(n, items):
        return wrap(
            "Spread",
            f'<Spread Self="spread{n}"><Page Self="page{n}" GeometricBounds="0 0 600 400"/>{items}</Spread>',
        )

    def story(key, heading, text):
        return wrap(
            "Story",
            f'''<Story Self="{key}">
        <ParagraphStyleRange AppliedParagraphStyle="ParagraphStyle/Heading 1"><CharacterStyleRange><Content>{heading}</Content><Br/></CharacterStyleRange></ParagraphStyleRange>
        <ParagraphStyleRange AppliedParagraphStyle="ParagraphStyle/Body"><CharacterStyleRange><Content>{text} </Content></CharacterStyleRange><CharacterStyleRange AppliedCharacterStyle="CharacterStyle/Emphasis"><Content>home.</Content></CharacterStyleRange></ParagraphStyleRange></Story>''',
        )

    data = BytesIO()
    img = Image.new("RGB", (600, 240), "#edf5f5")
    draw = ImageDraw.Draw(img)
    draw.ellipse((258, 36, 342, 120), fill="#ed9949")
    for y in (150, 190):
        for x in range(0, 600, 120):
            draw.arc((x, y - 20, x + 120, y + 20), 0, 180, fill="#25567a", width=5)
    img.save(data, "PNG")
    return {
        "mimetype": "application/vnd.adobe.indesign-idml-package",
        "META-INF/container.xml": '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0"><rootfiles><rootfile full-path="designmap.xml" media-type="text/xml"/></rootfiles></container>',
        "designmap.xml": f'''<Document xmlns:idPkg="{NS}" DOMVersion="18.0">
        <idPkg:Styles src="Resources/Styles.xml"/>
        <idPkg:Spread src="Spreads/Spread_a.xml"/><idPkg:Spread src="Spreads/Spread_b.xml"/>
        <idPkg:Story src="Stories/Story_b.xml"/><idPkg:Story src="Stories/Story_a.xml"/></Document>''',
        "Resources/Styles.xml": wrap(
            "Styles",
            """<RootParagraphStyleGroup><ParagraphStyle Self="ParagraphStyle/Heading 1" Name="Heading 1" PointSize="20" Justification="CenterAlign"/>
        <ParagraphStyle Self="ParagraphStyle/Body" Name="Body" PointSize="12"><Properties><AppliedFont type="string">Harbour Serif</AppliedFont></Properties></ParagraphStyle></RootParagraphStyleGroup>
        <RootCharacterStyleGroup><CharacterStyle Self="CharacterStyle/Emphasis" Name="Emphasis" FontStyle="Italic"/></RootCharacterStyleGroup>""",
        ),
        "Spreads/Spread_a.xml": spread(
            1,
            frame("tail", 210, 30, 160, 200, "a", "head")
            + frame("head", 30, 30, 160, 200, "a", "n", "tail")
            + frame("art", 50, 280, 300, 120),
        ),
        "Spreads/Spread_b.xml": spread(2, frame("last", 30, 30, 340, 400, "b")),
        "Stories/Story_b.xml": story("b", "The Crossing", "At dusk, we sailed"),
        "Stories/Story_a.xml": story("a", "The Tide", "Mara &amp; José walked"),
        "Links/coast.png": data.getvalue(),
    }


def write(path, parts):
    with ZipFile(path, "w") as archive:
        for name, data in parts.items():
            archive.writestr(name, data)
