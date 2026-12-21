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
                    || !doc.getPicturesTable().getAllPictures().isEmpty()
                    || !doc.getHeaderStoryRange().text().trim().isEmpty()) {
                throw new IOException("Review complex DOC parts");
            }
            XMLStreamWriter out = XMLOutputFactory.newFactory().createXMLStreamWriter(output, "UTF-8");
            out.writeStartElement("document");
            if (doc.getSummaryInformation() != null) {
                attr(out, "title", doc.getSummaryInformation().getTitle());
                attr(out, "author", doc.getSummaryInformation().getAuthor());
            }
            Range body = doc.getRange();
            for (int i=0; i<body.numParagraphs(); i++) {
                Paragraph p = body.getParagraph(i);
                if (p.isInTable() || p.isInList()) throw new IOException("Review DOC tables and lists");
                out.writeStartElement("p");
                attr(out, "style", doc.getStyleSheet().getStyleDescription(p.getStyleIndex()).getName());
                attr(out, "align", p.getJustification());
                attr(out, "indent", p.getFirstLineIndent());
                attr(out, "before", p.getSpacingBefore());
                attr(out, "after", p.getSpacingAfter());
                for (int j=0; j<p.numCharacterRuns(); j++) {
                    CharacterRun r = p.getCharacterRun(j);
                    String s = r.text().replace("\r","").replace('\u000b','\n');
                    if (s.isEmpty()) continue;
                    if (r.isVanished() || r.isSpecialCharacter() || r.isStrikeThrough()
                            || r.isDoubleStrikeThrough() || s.chars().anyMatch(c -> c<32 && c!=9 && c!=10)) {
                        throw new IOException("Review DOC control characters or hidden text");
                    }
                    out.writeStartElement("run");
                    attr(out,"bold",r.isBold());
                    attr(out,"italic",r.isItalic());
                    attr(out,"underline",r.getUnderlineCode()!=0);
                    attr(out,"font",r.getFontName());
                    attr(out,"size",r.getFontSize());
                    out.writeCharacters(s);
                    out.writeEndElement();
                }
                out.writeEndElement();
            }
            out.writeEndElement();
            out.flush();
        }
    }
}
