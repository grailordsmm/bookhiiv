import java.io.*;
import java.nio.file.*;
import java.util.*;
import javax.xml.stream.*;
import org.apache.poi.hwpf.HWPFDocument;
import org.apache.poi.hwpf.usermodel.*;

/**
 * Read Word 97-2003 records without invoking a desktop application.
 * Fields, revisions and pictures pass through as records. Python applies the DOCX rules to them.
 */
class ReadDoc {
    static final int NOTES = 3;
    static HWPFDocument doc;
    static XMLStreamWriter out;
    static Path folder;
    static int pictures = 0;
    static int section = 0;
    /** True while the open field is still in its instruction. */
    static final Deque<Boolean> fields = new ArrayDeque<>();
    static final Map<Integer, List<String>> bookmarks = new TreeMap<>();

    static void attr(String key, Object value) throws XMLStreamException {
        if (value != null) out.writeAttribute(key, clean(value.toString()));
    }

    /** Drop characters that XML cannot hold. */
    static String clean(String value) {
        StringBuilder kept = new StringBuilder();
        value.codePoints().filter(c -> c == 9 || c == 10 || c >= 32 && c < 0xD800 || c >= 0xE000 && c < 0xFFFE || c > 0xFFFF)
                .forEach(kept::appendCodePoint);
        return kept.toString();
    }

    static void flag(String key, boolean value) throws XMLStreamException {
        if (value) out.writeAttribute(key, "true");
    }

    static void notice(String code) throws XMLStreamException {
        out.writeEmptyElement("notice");
        attr("code", code);
    }

    static void field(String kind) throws XMLStreamException {
        out.writeEmptyElement("field");
        attr("type", kind);
    }

    static void picture(byte[] content, String alt) throws Exception {
        String name = "picture" + ++pictures;
        Files.write(folder.resolve(name), content);
        out.writeEmptyElement("picture");
        attr("file", name);
        if (alt != null && !alt.isBlank()) attr("alt", alt);
    }

    static void text(CharacterRun r, StringBuilder text) throws XMLStreamException {
        if (text.isEmpty()) return;
        boolean instruction = !fields.isEmpty() && fields.peek();
        out.writeStartElement(instruction ? "instruction" : "run");
        if (!instruction) {
            flag("bold", r.isBold());
            flag("italic", r.isItalic());
            flag("underline", r.getUnderlineCode() != 0);
            flag("strike", r.isStrikeThrough() || r.isDoubleStrikeThrough());
            flag("small_caps", r.isSmallCaps());
            flag("all_caps", r.isCapitalized());
            flag("hidden", r.isVanished());
            flag("superscript", r.getSubSuperScriptIndex() == 1);
            flag("subscript", r.getSubSuperScriptIndex() == 2);
            flag("deleted", r.isMarkedDeleted());
            flag("inserted", r.isMarkedInserted());
            attr("font", r.getFontName());
            attr("size", r.getFontSize());
            if (r.getIco24() > 0) attr("color", r.getIco24());
        }
        out.writeCharacters(clean(text.toString()));
        out.writeEndElement();
        text.setLength(0);
    }

    static void object(CharacterRun r, int offset, char c) throws Exception {
        if (r.isMarkedDeleted() || !fields.isEmpty() && fields.peek()) return;
        if (c == 8) {
            OfficeDrawing drawing = doc.getOfficeDrawingsMain().getOfficeDrawingAt(offset);
            byte[] data = drawing == null ? null : drawing.getPictureData();
            if (data == null) notice("changed_shape");
            else picture(data, null);
        } else if (doc.getPicturesTable().hasPicture(r)) {
            Picture found = doc.getPicturesTable().extractPicture(r, true);
            picture(found.getContent(), found.getDescription());
        } else if (doc.getPicturesTable().hasHorizontalLine(r)) {
            notice("changed_shape");
        } else {
            notice("changed_object");
        }
    }

    static void run(CharacterRun r) throws Exception {
        if (r.isSymbol()) {
            out.writeEmptyElement("symbol");
            attr("char", Integer.toHexString(r.getSymbolCharacter()));
            attr("font", r.getSymbolFont() == null ? "" : r.getSymbolFont().getMainFontName());
            return;
        }
        String raw = r.text();
        StringBuilder text = new StringBuilder();
        for (int i = 0; i < raw.length(); i++) {
            char c = raw.charAt(i);
            int offset = r.getStartOffset() + i;
            if (c == 0x13 || c == 0x14 || c == 0x15) {
                text(r, text);
                if (c == 0x13) {
                    field("begin");
                    fields.push(true);
                } else if (!fields.isEmpty()) {
                    field(c == 0x14 ? "separate" : "end");
                    fields.pop();
                    if (c == 0x14) fields.push(false);
                }
            } else if (c == 1 || c == 8) {
                text(r, text);
                object(r, offset, c);
            } else if (c == 5) {
                text(r, text);
                notice("changed_comments");
            } else if (c == 0x0c) {
                text(r, text);
                var sections = doc.getSectionTable().getSections();
                boolean closes = section < sections.size() && sections.get(section).getStart() == offset + 1;
                if (!closes) out.writeEmptyElement("page");
            } else if (c == 0x0e) {
                text(r, text);
                notice("changed_break");
            } else if (c == 0x0b) {
                text.append('\n');
            } else if (c == 0x1e) {
                text.append('\u2011');
            } else if (c == 0x1f) {
                text.append('\u00ad');
            } else if (c >= 32 || c == 9) {
                text.append(c);
            }
        }
        text(r, text);
    }

    static void paragraph(Paragraph p) throws Exception {
        out.writeStartElement("p");
        var style = doc.getStyleSheet().getStyleDescription(p.getStyleIndex());
        attr("style", style == null ? "" : style.getName());
        attr("pageBefore", p.pageBreakBefore());
        attr("align", p.getJustification());
        attr("indent", p.getFirstLineIndent());
        attr("left", p.getIndentFromLeft());
        attr("right", p.getIndentFromRight());
        attr("before", p.getSpacingBefore());
        attr("after", p.getSpacingAfter());
        if (p.isInList()) {
            try {
                attr("list", p.getIlfo());
                attr("level", p.getIlvl());
                attr("marker", p.getList().getNumberFormat((char) p.getIlvl()));
            } catch (RuntimeException e) {
                attr("marker", -1);
            }
        }
        for (var entry : bookmarks.entrySet()) {
            if (entry.getKey() < p.getStartOffset() || entry.getKey() >= p.getEndOffset()) continue;
            for (String name : entry.getValue()) {
                out.writeEmptyElement("bookmark");
                attr("name", name);
            }
        }
        for (int j = 0; j < p.numCharacterRuns(); j++) run(p.getCharacterRun(j));
        out.writeEndElement();
    }

    static void table(Table t) throws Exception {
        out.writeStartElement("table");
        for (int i = 0; i < t.numRows(); i++) {
            TableRow row = t.getRow(i);
            out.writeStartElement("row");
            flag("header", row.isTableHeader());
            for (int j = 0; j < row.numCells(); j++) {
                TableCell cell = row.getCell(j);
                out.writeStartElement("cell");
                attr("left", cell.getLeftEdge());
                attr("width", cell.getWidth());
                flag("covered", cell.isMerged() && !cell.isFirstMerged());
                flag("below", cell.isVerticallyMerged() && !cell.isFirstVerticallyMerged());
                flag("tall", cell.isFirstVerticallyMerged());
                for (int k = 0; k < cell.numParagraphs(); k++) {
                    Paragraph p = cell.getParagraph(k);
                    if (p.getTableLevel() > 1) {
                        notice("changed_table");
                        if (p.isTableRowEnd()) continue;
                    }
                    paragraph(p);
                }
                out.writeEndElement();
            }
            out.writeEndElement();
        }
        out.writeEndElement();
    }

    public static void main(String[] args) throws Exception {
        Path target = Path.of(args[1]);
        folder = target.toAbsolutePath().getParent();
        try (InputStream input = Files.newInputStream(Path.of(args[0]));
             HWPFDocument opened = new HWPFDocument(input);
             OutputStream output = Files.newOutputStream(target)) {
            doc = opened;
            if (doc.getFootnotes().getNotesCount() > 0 || doc.getEndnotes().getNotesCount() > 0) {
                System.exit(NOTES);
            }
            for (int i = 0; i < doc.getBookmarks().getBookmarksCount(); i++) {
                Bookmark mark = doc.getBookmarks().getBookmark(i);
                bookmarks.computeIfAbsent(mark.getStart(), k -> new ArrayList<>()).add(mark.getName());
            }
            out = XMLOutputFactory.newFactory().createXMLStreamWriter(output, "UTF-8");
            out.writeStartElement("document");
            if (doc.getSummaryInformation() != null) {
                attr("title", doc.getSummaryInformation().getTitle());
                attr("author", doc.getSummaryInformation().getAuthor());
            }
            String margins = doc.getHeaderStoryRange().text();
            attr("margins", !margins.trim().isEmpty());
            attr("fields", java.util.regex.Pattern.compile("(?i)\\x13\\s*(PAGE|NUMPAGES|SECTIONPAGES)\\b").matcher(margins).results().count());
            Range body = doc.getRange();
            var sections = doc.getSectionTable().getSections();
            for (int i = 0; i < body.numParagraphs(); i++) {
                Paragraph p = body.getParagraph(i);
                while (section < sections.size() && sections.get(section).getStart() <= p.getStartOffset()) {
                    var settings = sections.get(section++).getSectionProperties();
                    out.writeEmptyElement("section");
                    attr("start", settings.getBkc());
                    attr("first", settings.getFTitlePage());
                    attr("format", settings.getNfcPgn());
                    attr("vertical", settings.getVjc());
                    if (settings.getFPgnRestart()) attr("restart", settings.getPgnStart());
                }
                if (p.isInTable()) {
                    Table t = body.getTable(p);
                    table(t);
                    i += Math.max(1, t.numParagraphs()) - 1;
                } else {
                    paragraph(p);
                }
            }
            Range boxes = doc.getMainTextboxRange();
            if (!boxes.text().isBlank()) {
                notice("changed_doc_text_box");
                fields.clear();
                section = sections.size();
                bookmarks.clear();
                for (int i = 0; i < boxes.numParagraphs(); i++) {
                    if (!boxes.getParagraph(i).text().isBlank()) paragraph(boxes.getParagraph(i));
                }
            }
            out.writeEndElement();
            out.flush();
        }
    }
}
