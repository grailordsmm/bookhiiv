"""Spelled-out chapter numbers from 1 to 199 in English, and common ones elsewhere."""

UNITS = "one|two|three|four|five|six|seven|eight|nine"
TEENS = (
    "ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen"
)
TENS = "twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety"
SMALL = rf"(?:(?:{TENS})(?:[\s‑-]+(?:{UNITS}))?|{TEENS}|{UNITS})"
ENGLISH = rf"(?:one[\s‑-]+hundred(?:(?:\s+and)?\s+{SMALL})?|{SMALL})"

# Chapter words outside English. A number or spelled ordinal must follow.
SPANISH = r"(?:uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce|trece|catorce|quince|dieci(?:séis|seis|siete|ocho|nueve)|veinte|veinti\w{3,7}|(?:treinta|cuarenta|cincuenta|sesenta|setenta|ochenta|noventa)(?:\s+y\s+\w{3,6})?|primero|segundo|tercero|cuarto|quinto|sexto|séptimo|octavo|noveno|décimo)"
PORTUGUESE = r"(?:um|dois|três|quatro|cinco|seis|sete|oito|nove|dez|onze|doze|treze|catorze|quatorze|quinze|dezesseis|dezasseis|dezessete|dezassete|dezoito|dezenove|dezanove|(?:vinte|trinta|quarenta|cinquenta)(?:\s+e\s+\w{2,6})?|primeiro|segundo|terceiro|quarto|quinto|sexto|sétimo|oitavo|nono|décimo)"
FRENCH = r"(?:un|deux|trois|quatre|cinq|six|sept|huit|neuf|dix(?:-(?:sept|huit|neuf))?|onze|douze|treize|quatorze|quinze|seize|(?:vingt|trente|quarante|cinquante|soixante)(?:(?:[\s-]et[\s-]|-)\w{2,8})?|premier|première|second|deuxième|troisième|quatrième|cinquième)"
ITALIAN = r"(?:uno|due|tre|quattro|cinque|sei|sette|otto|nove|dieci|undici|dodici|tredici|quattordici|quindici|sedici|diciassette|diciotto|diciannove|(?:vent|trent|quarant|cinquant)\w{1,8}|primo|secondo|terzo|quarto|quinto|sesto|settimo|ottavo|nono|decimo)"
GERMAN = r"(?:eins|zwei|drei|vier|fünf|sechs|sieben|acht|neun|zehn|elf|zwölf|(?:drei|vier|fünf|sech|sieb|acht|neun)zehn|(?:\w{3,6}und)?(?:zwanzig|dreißig|vierzig|fünfzig))"
FIGURE = r"(?:\d{1,3}|(?=[ivxlc])(?:c?(?:xc|xl|l?x{0,3})(?:ix|iv|v?i{0,3})))(?![\w])"

FOREIGN = (
    rf"(?:cap[ií]tulo\s+(?:{FIGURE}|{SPANISH}|{PORTUGUESE})"
    rf"|chapitre\s+(?:{FIGURE}|{FRENCH})"
    rf"|capitolo\s+(?:{FIGURE}|{ITALIAN})"
    rf"|kapitel\s+(?:{FIGURE}|{GERMAN})"
    rf"|hoofdstuk\s+(?:{FIGURE}|\w{{3,15}}))"
)
