import java.io.*;
import java.nio.file.*;
import javax.xml.stream.*;
import org.apache.poi.hwpf.HWPFDocument;
import org.apache.poi.hwpf.usermodel.*;

/** Read Word 97-2003 prose records without invoking a desktop application. */
class ReadDoc {
    static void attr(XMLStreamWriter out, String key, Object value) throws XMLStreamException {
        if (value != null) out.writeAttribute(key, value.toString());
    }

    public static void main(String[] args) throws Exception {
        try (InputStream input = Files.newInputStream(Path.of(args[0]));
             HWPFDocument doc = new HWPFDocument(input);
             OutputStream output = Files.newOutputStream(Path.of(args[1]))) {
            if (doc.getFootnotes().getNotesCount() > 0 || doc.getEndnotes().getNotesCount() > 0
                    || !doc.getPicturesTable().getAllPictures().isEmpty()) {
                throw new IOException("Review complex DOC parts");
            }
            XMLStreamWriter out = XMLOutputFactory.newFactory().createXMLStreamWriter(output, "UTF-8");
            out.writeStartElement("document");
            if (doc.getSummaryInformation() != null) {
                attr(out, "title", doc.getSummaryInformation().getTitle());
                attr(out, "author", doc.getSummaryInformation().getAuthor());
            }
            String margins = doc.getHeaderStoryRange().text();
            attr(out, "margins", !margins.trim().isEmpty());
            attr(out, "fields", java.util.regex.Pattern.compile("(?i)\\x13\\s*(PAGE|NUMPAGES|SECTIONPAGES)\\b").matcher(margins).results().count());
            Range body = doc.getRange();
            var sections = doc.getSectionTable().getSections();
            int section = 0;
            for (int i=0; i<body.numParagraphs(); i++) {
                Paragraph p = body.getParagraph(i);
                while (section < sections.size() && sections.get(section).getStart() <= p.getStartOffset()) {
                    var settings = sections.get(section++).getSectionProperties();
                    out.writeEmptyElement("section");
                    attr(out, "start", settings.getBkc());
                    attr(out, "first", settings.getFTitlePage());
                    attr(out, "format", settings.getNfcPgn());
                    attr(out, "vertical", settings.getVjc());
                    if (settings.getFPgnRestart()) attr(out, "restart", settings.getPgnStart());
                }
                if (p.isInTable() || p.isInList()) throw new IOException("Review DOC tables and lists");
                out.writeStartElement("p");
                attr(out, "style", doc.getStyleSheet().getStyleDescription(p.getStyleIndex()).getName());
                attr(out, "pageBefore", p.pageBreakBefore());
                attr(out, "align", p.getJustification());
                attr(out, "indent", p.getFirstLineIndent());
                attr(out, "before", p.getSpacingBefore());
                attr(out, "after", p.getSpacingAfter());
                for (int j=0; j<p.numCharacterRuns(); j++) {
                    CharacterRun r = p.getCharacterRun(j);
                    String s = r.text();
                    if (section < sections.size() && sections.get(section).getStart() == r.getEndOffset()
                            && s.endsWith("\f")) s = s.substring(0, s.length()-1);
                    s = s.replace("\r","").replace('\u000b','\n');
                    if (s.isEmpty()) continue;
                    if (r.isVanished() || r.isSpecialCharacter() || r.isStrikeThrough()
                            || r.isDoubleStrikeThrough() || s.chars().anyMatch(c -> c<32 && c!=9 && c!=10 && c!=12)) {
                        throw new IOException("Review DOC control characters or hidden text");
                    }
                    String[] pieces = s.split("\f", -1);
                    for (int k=0; k<pieces.length; k++) {
                        if (k>0) out.writeEmptyElement("page");
                        if (pieces[k].isEmpty()) continue;
                        out.writeStartElement("run");
                        attr(out,"bold",r.isBold());
                        attr(out,"italic",r.isItalic());
                        attr(out,"underline",r.getUnderlineCode()!=0);
                        attr(out,"font",r.getFontName());
                        attr(out,"size",r.getFontSize());
                        out.writeCharacters(pieces[k]);
                        out.writeEndElement();
                    }
                }
                out.writeEndElement();
            }
            out.writeEndElement();
            out.flush();
        }
    }
}
