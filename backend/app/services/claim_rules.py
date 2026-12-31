"""Word and number rules for one sentence and the one portfolio row it cites.

To an embedding, "Rang 1 von 97" looks like "Rang 9 von 97" and "kennt Python
nicht" like "kennt Python". These rules find what the vectors miss: a figure, a
name, a level or a state that the row contradicts or does not contain. They only
find contradictions. A sentence that passes is not proven to be true.
"""
import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.services.document_service import TITLE_FIELDS, document_fields, entry_state

WORD = re.compile(r"[^\W\d_]+(?:[+#]+)?")
# With its digits: "S3" is not the letter S.
TOKEN = re.compile(r"[^\W_]+(?:[+#]+)?")
# Shared beginning that tolerates German endings: "vereinen" and "vereine" match.
STEM_LENGTH = 6
NEGATION = re.compile(r"\b(?:nicht|nie|niemals|nein|kein\w*|ohne|weder|anstatt|anstelle|verzicht\w*"
                      r"|not|never|no|without|cannot|neither|nor|rather than|instead of)\b|n['’]t\b", re.I)
WITHOUT = re.compile(r"\b(?:ohne|without)\b", re.I)
# "nicht nur Python, sondern auch SQL" denies neither.
NOT_ONLY = re.compile(r"\b(?:nicht (?:nur|bloss)|not (?:only|just))\b", re.I)
OPENING_NO = re.compile(r"^\W*(?:nein|no)\s*[,;:.–-]\s*", re.I)
# What an inflected word adds: "Angulars", "Backends", "Netzen".
ENDINGS = frozenset({"", "s", "es", "n", "en"})

# ---------------------------------------------------------------- word lists
FUNCTION_WORDS = frozenset("""
der die das den dem des ein eine einen einem eines er sie es ihm ihn ihr ihnen sein seine seiner seinem seinen
seines ihre ihrer ihrem ihren dessen deren man sich mich mir uns wir ich du dies diese dieser dieses diesem diesen
als auch bei beim dabei damit dadurch dazu dort für mit nach von vom vor zu zum zur in im an am auf aus über und
oder aber sowie zudem ausserdem heute aktuell derzeit zuvor danach davor später früher seit während laut gemäss
weiterhin ebenso ebenfalls daher deshalb darum somit insgesamt zusätzlich anschliessend schliesslich hier hierbei
hierfür dafür dagegen neben nur noch bereits unter zwischen durch gegen ohne um pro je alle alles allen jede jeder
jedes viele vielen mehrere einige beide beiden wenn wann wie wo was wer warum weil obwohl jedoch dass ob bis ja nein
hat habe haben hatte ist sind war waren wurde wurden wird werden kann können konnte so sehr mehr also etwa rund gemacht
machte gemeinsam zusammen zuletzt zunächst anfangs inzwischen mittlerweile momentan nebenbei parallel sonst
insbesondere dank trotz statt sowohl weder zwar denn nämlich selbst allem darüber hinaus darunter daneben daran darauf
daraus darin davon hierzu allerdings dennoch trotzdem hingegen immerhin besonders ausserhalb innerhalb gegenüber anhand
mithilfe mittels aufgrund wegen vorher nachher nachdem seitdem seither bevor sobald solange sofern falls indem damals
einst zuerst dann jetzt nun bisher bislang meist meistens oft häufig immer stets gern gerne leider konkret genau
the a an of to for with at on and or in his her their he she it they this that these those there its i my we our
you your yes no both each during after before through together while additionally another some other since using
within between about into by from via per as also is was are were has have had can could will would which when
where how why what who such only still even very more most than then so if because although however moreover
furthermore plus among over under up down out off all any every do does did been being not meanwhile afterwards later
earlier today now instead thus hence therefore nevertheless despite throughout outside inside across beyond once several
many few besides overall first finally here total altogether far made s
""".split())
# Ordinary nouns of a CV answer. German capitalises every noun, and a portfolio of
# some 50 rows is not a dictionary: without this list "Jahre" looks like a name.
COMMON_WORDS = frozenset("""
ki ai ml app apps web name namen kompetenz kompetenzen beruf berufe karriere kollege kollegen mitarbeiter gruppe
gruppen stunde stunden minute minuten sekunde sekunden hälfte reihe vielzahl fall fälle formen weise zusammenhang
bezug unterschied unterschiede vorteil vorteile problem probleme stadt land ausland welt internet browser framework
frameworks bibliothek bibliotheken algorithmus algorithmen konzept konzepte struktur strukturen version versionen
status mittel mittelpunkt zentrum alltag hobby hobbys freizeit moment zukunft nachweis nachweise bezeichnung
gesamt best data hause absicht muster variante varianten anteil anteile partie partien chance chancen fassung weg
wege sicht blick überblick folge reihenfolge umfang rest mitte kern merkmal merkmale eigenschaft eigenschaften
element elemente bestandteil bestandteile kategorie kategorien klasse klassen ebene ebenen stück paar mehrheit
minderheit drittel viertel durchschnitt mittelwert höhe tiefe breite länge rate quote wahrscheinlichkeit risiko
ablauf abläufe etappe runde runden versuch versuche durchgang durchgänge ausgang ausgänge verhältnis verfahren regel
regeln faktor faktoren aspekt aspekte zusammenfassung detail details hinweis hinweise quelle quellen herkunft
jahr jahre monat monate woche wochen tag tage zeit zeitraum datum erfahrung erfahrungen kenntnis kenntnisse wissen
fähigkeit fähigkeiten schwerpunkt schwerpunkte fokus ziel ziele zweck aufgabe aufgaben verantwortlichkeit
verantwortung tätigkeit tätigkeiten rolle rollen funktion funktionen einsatz einsätze bereich bereiche abteilung
abteilungen team teams mitglied mitglieder projekt projekte arbeit arbeiten praxis theorie methode methoden technik
techniken ansatz vorgehen umsetzung entwicklung aufbau einführung umstellung migration integration analyse
auswertung ergebnis ergebnisse sprache sprachen technologie technologien werkzeug werkzeuge system systeme
plattform plattformen anwendung anwendungen lösung lösungen modell modelle daten datensatz software hardware
schnittstelle schnittstellen studium studiengang ausbildung lehre praktikum abschluss abschlüsse note noten schule
hochschule universität semester modul module kurs kurse unternehmen firma firmen arbeitgeber kunde kunden branche
level niveau stufe beispiel beispiele thema themen inhalt inhalte grundlage grundlagen basis teil teile anzahl
menge grösse dauer beginn ende start stand fachbereich anstellung handle profil account konto benutzername adresse
standort ort orte titel position positionen stelle stellen link links seite webseite website eintrag einträge
angabe angaben liste styling gestaltung design oberfläche vorhersage vorhersagen prognose nutzer benutzer besucher
person personen leute mensch menschen datenbank datenbanken grafik grafiken diagramm karte karten bild bilder text
texte antwort antworten frage fragen anfrage anfragen suche training test tests qualität genauigkeit fehler
vergleich auswahl planung betrieb interesse interessen stärke stärken hilfe unterstützung zusammenarbeit mitarbeit
verwaltung prozess prozesse programm programme programmierung programmiersprache skript skripte punkt punkte
resultat resultate pensum prozent zahl zahlen wert werte schritt schritte phase phasen gebiet gebiete fach fächer
auszeichnung zertifikat zertifikate zertifizierung prüfung rahmen grund gründe art form nutzung kontakt verfügung
leistung leistungen einblick netz netze netzwerk paper publikation künstliche künstlicher intelligenz maschinelles maschinellem lernen
neuronales neuronale anfänger anfängerin einsteiger fortgeschrittene student studentin beitrag idee aufwand zugriff
umgebung infrastruktur support service dienst dienste wettbewerb veranstaltung platz rang preis zahlung zahlungen
buchung buchungen rechnung rechnungen spende spenden verein vereine unfall unfälle strasse strassen verkehr strom
energie intervall intervalle zeitung deutsch englisch code repository datei dateien
year years month months experience skill skills responsibilities project projects work education degree studies
student development language languages tool tools software engineering role currently previously technically
alongside key main
""".split())
# Words that only connect the owner with a skill or a project. "Luca nutzt Python"
# says nothing beyond the name of that row, "Luca unterrichtet Python" does.
CONNECTING_WORDS = frozenset("""
kennt kennen nutzt nutzte verwendet verwendete setzt setzte eingesetzt arbeiten arbeitet arbeitete gearbeitet beherrscht
umgehen programmieren programmiert programmierte entwickelt entwickelte gebaut baute erstellt erstellte umgesetzt
erhalten erhielt bestanden absolviert absolvierte abgeschlossen ausgezeichnet eingestuft verfügt besitzt bringt kommt
spricht nahm teilgenommen beteiligt tätig zuständig bietet umfasst enthält basiert dient gilt stammt befindet heisst
lautet zählt gehört gehören ermöglicht erreichbar finden begann begonnen startete dauert dauerte läuft erfahrung
erfahrungen kenntnis kenntnisse fähigkeit fähigkeiten projekt projekte projekten einsatz jahr jahre jahren technologie
sprache programmiersprache werkzeug
knows know familiar uses used work works worked working experienced program programming skilled develop developed
built build created obtained received completed passed named holds speaks speak rated listed began started took part joined
participated lasted runs called serves served offers provides based include includes contains covers handles handled
find found reached available belongs experience knowledge skill skills project projects year years technology language
tool
""".split())
# Questions about a number or a list are made of these as well. The vocabulary of
# the rows knows the German words, but hardly any English ones.
ASKING_WORDS = frozenset("""
welche welcher welches welchen welchem schon gib gibt nenn nenne zeig zeige bitte mal einmal
give tell show please done finished ongoing overview alone team teams
""".split())
# Roles are stored in English, German answers translate them.
GERMAN_ROLES = {"developer": "entwickler", "founder": "gründer", "engineer": "ingenieur"}
# Every sentence starts with a capital. A verb or an adverb there names nothing:
# "Begonnen hat Luca …", "Roughly 1,130 …".
OPENING_WORD = re.compile(r"[A-ZÄÖÜ][a-zäöüß]+(?:en|t|lich|weise|ing|ed|ly)")
ABSTRACT_NOUN = re.compile(r"(?:ung|heit|keit|schaft|tion|tät|nis|ismus)(?:e?n|se|s)?$")

# ---------------------------------------------------------------- figures
# "ein" and "one" are missing on purpose, they are articles and pronouns too.
NUMBER_WORDS = {word: value for words in ("zwei drei vier fünf sechs sieben acht neun zehn elf zwölf",
                                          "two three four five six seven eight nine ten eleven twelve")
                for value, word in enumerate(words.split(), 2)}
NUMBER_WORDS |= {"zwanzig": 20, "dreissig": 30, "vierzig": 40, "fünfzig": 50, "hundert": 100, "tausend": 1000,
                 "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "hundred": 100, "thousand": 1000,
                 # "ein Projekt zu dritt"
                 "zweit": 2, "dritt": 3, "viert": 4, "fünft": 5}
# A team of one.
WORKED_ALONE = re.compile(r"\b(?:alleine?|im alleingang|als einzige[rn]?|einzel(?:arbeit|projekt)|alone|solo|sole"
                          r"|(?:one|single)-person|individual project|on (?:his|her) own|by (?:himself|herself))\b", re.I)
TEAM_OF_ONE = re.compile(r"^team_size: 1$", re.M)
MONTHS = {name: number for number, names in enumerate((
    ("januar", "january"), ("februar", "february"), ("märz", "march"), ("april",), ("mai", "may"), ("juni", "june"),
    ("juli", "july"), ("august",), ("september",), ("oktober", "october"), ("november",), ("dezember", "december"),
), 1) for name in names}
_MONTH = "|".join(MONTHS)
DATES = (
    re.compile(r"\b(?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2})\b"),
    re.compile(r"\b(?P<day>\d{1,2})\.\s?(?P<month>\d{1,2})\.\s?(?P<year>\d{4})\b"),
    re.compile(rf"\b(?P<day>\d{{1,2}})(?:\.|st|nd|rd|th)?\s+(?:of\s+)?(?P<month>{_MONTH})\b", re.I),
    re.compile(rf"\b(?P<month>{_MONTH})\s+(?P<day>\d{{1,2}})(?:st|nd|rd|th)?\b", re.I),
    re.compile(r"(?<![\d./])(?P<month>0?[1-9]|1[0-2])[./](?P<year>(?:19|20)\d\d)\b"),
)
RANK = re.compile(r"\b(?:(erste|first)|(zweite|second)|(dritte|third))[nrs]?\s+"
                  r"(?=(?:platz|rang|preis|place|prize)\b)", re.I)
NUMBER_IN_COMPOUND = re.compile(
    r"\b(\d+|zwei|drei|vier|fünf|sechs|sieben|acht|neun|zehn|elf|zwölf"
    r"|two|three|four|five|six|seven|eight|nine|ten)-?"
    r"(?=er-?(?:team|gruppe)|köpfig|jähr|tägig|monat|wöch|stünd|person|member|year|day|month|week)", re.I)
MILLIONS = re.compile(rf"\b([1-9]\d{{0,2}}(?:[.,'’]\d{{3}})+|\d+(?:[.,]\d+)?|einer?(?: halben?)?|(?:half )?a|one"
                      rf"|{'|'.join(NUMBER_WORDS)})\s?(?:Mio\b\.?|Million(?:en|s)?\b)", re.I)
FIGURE_OR_WORD = re.compile(r"\d+(?:[.,'’]\d+)*(?=(?:st|nd|rd|th)?(?!\w))|\w+")
# What stands before its figure: "Note 5.5", "Rang 9", "9th out of 97".
# The overall grade is the field of that name, "Gesamtnote 6.0" may not take that of one subject.
OVERALL_GRADE = re.compile(r"(?:^grade:|\bgesamt(?:note|schnitt)\b|\boverall\b[^.\n]*\bgrade\b)[^\d\n]{0,20}(\d(?:[.,]\d+)?)",
                           re.I | re.M)
YEARS_FIELD = re.compile(r"^years_of_experience: (\S+)", re.M)
GRADE = re.compile(r"\b(?:\w*note|grade|mark)\W+(?:(?!\d)\w+\W+){0,3}?(\d(?:[.,]\d+)?)(?![\d.,]*\d)", re.I)
RANKED = re.compile(r"\b(?:rang|platz|rank(?:ed|s)?|place)\W+(\d+)|\b(\d+)(?:\.|st|nd|rd|th)\s+(?:out\s+)?(?:of|von)\s+\d",
                    re.I)


def _values(token: str) -> frozenset:
    """All values a figure can mean: "11,150" is eleven thousand or a decimal."""
    values = set()
    if re.fullmatch(r"[1-9]\d{0,2}(?:[.,'’]\d{3})+", token):
        values.add(float(re.sub(r"\D", "", token)))
    if re.fullmatch(r"\d+(?:[.,]\d+)?", token):
        values.add(float(token.replace(",", ".")))
    return frozenset(values or {token})


def _millions(match: re.Match) -> str:
    amount = match[1].casefold()
    if amount[0].isdigit():
        value = max(_values(amount))      # "1.000 Mio." are a thousand of them
    else:
        value = 0.5 if "hal" in amount else NUMBER_WORDS.get(amount, 1)
    return f"{round(value * 1_000_000)}"


def _with_digits(text: str) -> str:
    """"zweiter Platz", "5erteam", "allein" and "50 Mio." as "2 Platz", "5 erteam", "1" and "50000000"."""
    text = MILLIONS.sub(_millions, text)
    text = RANK.sub(lambda match: f"{match.lastindex} ", WORKED_ALONE.sub(" 1 ", text))
    return NUMBER_IN_COMPOUND.sub(lambda match: f"{NUMBER_WORDS.get(match[1].casefold(), match[1])} ", text)


def figures(text: str) -> list[frozenset]:
    """Every figure of a text, each as the set of values it can mean.

    A date counts as each of the year, the month and the day it gives. A name with
    a digit such as "IPv4" or "B2" counts as that name.
    """
    found = []

    def take_date(match):
        month = match["month"]
        month = int(month) if month.isdigit() else MONTHS[month.casefold()]
        found.append({f"month {month}"})
        if "day" in match.re.groupindex:
            found.append({f"day {int(match['day'])}.{month}."})
        if "year" in match.re.groupindex:
            found.append({float(match["year"])})
        return " "

    for pattern in DATES:
        text = pattern.sub(take_date, text)
    for token in FIGURE_OR_WORD.findall(_with_digits(text)):
        word = token.casefold()
        if word in MONTHS and token[0].isupper():
            found.append({f"month {MONTHS[word]}"})
        elif word in NUMBER_WORDS:
            found.append({float(NUMBER_WORDS[word])})
        elif WORD.search(token):
            if any(character.isdigit() for character in token):
                found.append({word})
        elif token[0].isdigit():
            found.append(_values(token))
    return [frozenset(values) for values in found]


def shares_a_figure(claim: str, passage: str) -> bool:
    known = frozenset().union(*figures(passage))
    return any(figure & known for figure in figures(claim))


def _counted(text: str, language: str) -> dict[str, set]:
    """What the figures of a text count: "vier Datenquellen" is {"datenq": {4}}."""
    for pattern in DATES:
        text = pattern.sub(" ; ", text)
    text = _with_digits(text)
    counted: dict[str, set] = {}
    for noun, pattern in (("overall grade", OVERALL_GRADE), ("grade", GRADE), ("rank", RANKED)):
        for match in pattern.finditer(text):
            counted.setdefault(noun, set()).update(_values(match[match.lastindex]))
    for years in YEARS_FIELD.findall(text):
        for noun in ("jahr", "jahre", "jahren", "year", "years"):
            counted.setdefault(noun, set()).update(_values(years))
    text = re.sub(r"(\d)\.(?=\s)", r"\1", text)                              # "2. Platz"
    for part in re.split(r"[;!?\n]|[.,:](?=\s+[^\W\d_])", text):
        pieces = re.findall(r"\d+(?:[.,'’]\d+)*|[^\W\d_]+", part)
        for position, piece in enumerate(pieces):
            if piece.casefold() in NUMBER_WORDS:
                values = frozenset({float(NUMBER_WORDS[piece.casefold()])})
            elif piece[0].isdigit() and not re.fullmatch(r"(?:19|20)\d\d", piece):
                values = _values(piece)
            else:
                continue
            for noun in _next_nouns(pieces[position + 1:], language):
                counted.setdefault(noun[:STEM_LENGTH], set()).update(values)
    return counted


def _next_nouns(words: list[str], language: str) -> list[str]:
    """The noun a figure belongs to, at most two words away.

    German nouns are capitalised. In English either of the two words can be it.
    """
    nouns = []
    for word in [word for word in words if word.casefold() not in ("prozent", "percent", "st", "nd", "rd", "th")][:2]:
        lowered = word.casefold()
        if word[0].isdigit() or lowered in NUMBER_WORDS or lowered in FUNCTION_WORDS:
            break
        if len(word) >= 4 and (language == "en" or word[0].isupper()):
            nouns.append(lowered)
        if language == "de" and word[0].isupper():
            break
    return nouns


def _wrong_figure(claim: str, document: str, language: str) -> bool:
    known = frozenset().union(*figures(document))
    if any(not figure & known for figure in figures(claim)):
        return True
    # Any other 1 of the row, "Platz 1 von 5", says nothing about the team.
    if WORKED_ALONE.search(claim) and not (WORKED_ALONE.search(document) or TEAM_OF_ONE.search(document)):
        return True
    # The figure is in the row, but it counts something else there.
    in_row = _counted(document, language)
    return any(noun in in_row and not values & in_row[noun] for noun, values in _counted(claim, language).items())


# ---------------------------------------------------------------- claims about the other rows
# What the portfolio has one row for each of. A "Teamprojekt" is a project as well.
ENTRY = re.compile(r"\w*(?:projekt(?:e[ns]?|s)?|hackathons?|skills?|werkzeuge?[ns]?|zertifikat(?:e[ns]?|s)?|jobs?"
                   r"|firm(?:a|en)|unternehmens?|ausbildung(?:en)?)|(?:programmier|fremd)?sprachen?|tools?"
                   r"|auszeichnung(?:en)?|arbeitgebern?s?|(?:an|arbeits)?stell(?:en?|ung(?:en)?)|abschl[uü]ss(?:e[ns]?)?"
                   r"|projects?|languages?|certificat(?:es?|ions?)|awards?|compan(?:y|ies)|employers?|positions?"
                   r"|degrees?", re.I)
# Without re.I: "Cambridge English: First" is a name.
IN_ORDER = re.compile(r"(?:aller)?(?:erst|letzt|vorletzt|neuest|neust|jüngst|grösst|best)e[mnrs]?"
                      r"|first|last|latest|newest|recent|biggest|largest|best")
ONLY = re.compile(r"nur|lediglich|bloss|ausschliesslich|einzige?[mnrs]?|only|solely|exclusively", re.I)
# But not "personal", "weekly" or "jährlich".
UNIT = re.compile(r"(?:j[aä]hr|monat|w[oö]ch|t[aä]g|st[uü]nd|person|köpfig|year|month|week|day|hour|people)"
                  r"(?!al|ly|(?:ent)?lich)", re.I)
THIS_ONE = frozenset("der die das dem den des dieses diesem diesen am im vom zum zur beim the this that".split())


def _about_all_rows(text: str, language: str, title: str = "") -> set[tuple[str, str]]:
    """What a text says about every row of a kind, or about the others beside the one with this title.

    "an fünf Hackathons" is {("5", "hackat")}, "sein erstes Projekt" {("erst", "projek")}
    and "nur in Python" {("only", "python")}. "in drei Tagen am Projekt" counts days.
    """
    words = re.findall(r"\n|\d+|[^\W\d_]+(?:-[^\W\d_]+)*", _with_digits(NOT_ONLY.sub(" ", text)))
    names = {word.casefold() for word in WORD.findall(title)}
    if words and words[0].casefold() not in names:
        words[0] = words[0].lower()     # "Erstes Projekt …" is no name either
    found = set()
    for position, word in enumerate(words):
        value = _count_or_order(word)
        for noun in words[position + 1:position + (6 if value == "only" else 4)] if value else ():
            if noun == "\n" or UNIT.match(noun):
                break
            lowered = noun.rpartition("-")[2].casefold()
            # "5 project members" are not five projects.
            several = language == "de" or not value.isdigit() or lowered.endswith("s")
            if ENTRY.fullmatch(lowered) and several or value == "only" and lowered in names:
                found.add((value, lowered[:STEM_LENGTH]))
            if lowered in (THIS_ONE if value == "only" else FUNCTION_WORDS) or language == "de" and noun[0].isupper():
                break
    return found


def _count_or_order(word: str) -> str:
    """"5" for "fünf", "erst" for "ersten", "only" for "ausschliesslich", "" for any other word."""
    if ONLY.fullmatch(word):
        return "only"
    if IN_ORDER.fullmatch(word):
        return re.sub(r"e[mnrs]?$", "", word)
    count = str(NUMBER_WORDS.get(word.casefold(), word))
    return count if count.isdigit() and 1 < int(count) <= 100 else ""


# ---------------------------------------------------------------- names
@dataclass(frozen=True)
class Corpus:
    """What all rows together contain, to tell a name from an ordinary word."""
    names: frozenset[str] = frozenset()         # the owner's own name
    entities: frozenset[str] = frozenset()      # employers, technologies, places, products
    vocabulary: frozenset[str] = frozenset()    # every word


ADDRESS = re.compile(r"\S+@\S+|(?:https?://|www\.)\S+|\b(?:[\w-]+\.)+(?:com|ch|org|net|io|dev|app|ai)\b(?:/\S*)?", re.I)
HANDLE = re.compile(r"[\w-]+")


def _addresses(text: str) -> set[str]:
    return {re.sub(r"^(?:https?://)?(?:www\.)?", "", address.casefold().strip("/.,;:()<>[]\"'„“”«»"))
            for address in ADDRESS.findall(text)}


def _wrong_address(claim: str, document: str, names: frozenset[str]) -> bool:
    known = _addresses(document)
    if any(not any(other == address or other.startswith(address + "/") for other in known)
           for address in _addresses(claim)):
        return True
    # A user name is made of the owner's name, but it is not the name. "Muster-Portfolio" is no user name.
    in_row = set(HANDLE.findall(document.casefold()))
    return any(word.islower() and word not in names and word not in in_row and any(name in word for name in names)
               for word in HANDLE.findall(ADDRESS.sub(" ", claim)))


def _plain(text: str) -> str:
    """Without spellings that would fall apart into single letters: E-Mail, B.Sc., CNNs.

    "Schweizer Strassen" are streets in "Schweiz", but "ist Schweizer" is a nationality.
    """
    text = re.sub(r"\bE-Mail", "Email", ADDRESS.sub(" ", text))
    text = re.sub(r"\bSchweizer(?= [A-ZÄÖÜ])", "Schweiz", text)
    text = re.sub(r"\b([BM])\.\s?Sc\b\.?", r"\1Sc", text)
    return re.sub(r"\b([A-ZÄÖÜ]{2,})s\b", r"\1", text)


def _inflected(one: str, other: str) -> bool:
    """One is the other with an ending: Angular and Angulars, but not Swiss and Swisscom."""
    short, long = sorted((one, other), key=len)
    return long.startswith(short) and long[len(short):] in ENDINGS


def _same_word(one: str, other: str) -> bool:
    """The same word apart from its ending: Projekt and Projekten, Netz and Netze."""
    short, long = sorted((one, other), key=len)
    shared = max(4, len(short) - 1)
    return len(short) >= 4 and len(long) - len(short) <= 3 and long[:shared] == short[:shared]


def _is_compound(word: str, known: frozenset[str]) -> bool:
    """Built from two known words: Vorsorge|berater, Austausch|jahr, Ziel|kunden."""
    endings = {other + ending for other in known if len(other) >= 4 for ending in ("", "s", "n", "en", "e", "in")}
    linked = {other + link for other in known if len(other) >= 4 for link in ("s", "n", "es", "en")}
    return any(any(other.startswith(word[:cut]) for other in known | linked)
               and any(other.endswith(word[cut:]) for other in endings)
               for cut in range(3, len(word) - 3))


def _is_foreign(word: str, known: frozenset[str], corpus: Corpus) -> bool:
    lowered = word.casefold()
    if (not word[0].isupper() or lowered in known or lowered in FUNCTION_WORDS or lowered in COMMON_WORDS
            or lowered in MONTHS or lowered in NUMBER_WORDS or lowered in corpus.names):
        return False
    if len(lowered) >= 4 and any(len(other) >= 4 and _inflected(lowered, other) for other in known):
        return False
    # PyTorch and ETH are names in any language, an entity names something in another row.
    if word[1:] != word[1:].lower() or lowered in corpus.entities:
        return True
    if lowered in corpus.vocabulary or ABSTRACT_NOUN.search(lowered):
        return False
    if (any(_same_word(lowered, other) for other in known | COMMON_WORDS)
            or len(lowered) >= 4 and any(other.startswith(lowered) for other in known)
            or len(lowered) >= 5 and any(other.endswith(lowered) for other in known)):
        return False
    return len(lowered) < 7 or not _is_compound(lowered, known | COMMON_WORDS)


# ---------------------------------------------------------------- statements about a level or a state
def _words(pattern: str) -> re.Pattern:
    return re.compile(rf"\b(?:{pattern})\b", re.I)


# A claim with the first pattern needs a row with the second.
NEEDED_WORDS = [(_words(claim), _words(row or claim)) for claim, row in (
    (r"expert\w*", None),
    (r"intermediate|fortgeschritten\w*|mittlere\w? (?:niveau|stufe)", r"intermediate|fortgeschritten\w*"),
    # "Fortgeschritten" translates Intermediate, "advanced" says more. "Advanced methods" are no level.
    (r"advanced (?:\w+ ){0,2}(?:skills?|knowledge|level|experience|user)|(?:is|are) advanced", r"advanced|expert\w*"),
    (r"beginner\w*|anfänger\w*|einsteiger\w*|grundkenntnisse\w*|basic (?:knowledge|skills|level)",
     r"beginner\w*|anfänger\w*"),
    (r"junior|senior", None),
    (r"vollzeit\w*|full[- ]?time", None),
    (r"teilzeit\w*|part[- ]?time", None),
    # Somebody sold it. "Welche Produkte verkauft werden" is no sale.
    (r"(?:hat|hatte|wurde|ist|war)\b[^,]*\bverkauft|verkaufte|(?:has|had|was|been)\b[^,]*\bsold"
     r"|(?<=^)\w+(?: \w+)? sold",
     r"\w*verk[aä]uf\w*|sold|sells?|selling|sales?"),
    (r"native|muttersprach\w*|mother tongue", None),
    # Without a noun behind it, see _plain.
    (r"schweizer(?:in)?|is swiss(?! \w)", None),
    (r"staatsangehörig\w*|staatsbürger\w*|nationalität|(?:niederlassungs|aufenthalts|arbeits)bewilligung"
     r"|citizen\w*|nationality|(?:residence|work) permit", None),
    (r"abgelaufen|verfallen|expired|lapsed", r"abgelaufen|expired"),
    (r"bachelor\w*|bsc", None),
    (r"master|master['’]s|master(?:abschluss|studium|arbeit)|msc", None),
    (r"doktor\w*|doctor\w*|phd|promovier\w*", None),
    (r"front-?end\w*", None),
    (r"back-?end\w*", None),
    (r"haupt(?!sächlich)\w*|wichtigste[rs]?|primär\w*|primary|main|most important",
     r"haupt\w*|wichtigste\w*|primär\w*|primary|main|most important|co-?founder|kern"),
    # Compared with everything else he has done.
    (r"am (?:besten|längsten|meisten|wenigsten)|jemals|(?:er|sie) je|allererste\w*"
     r"|ever|any other|(?:among|of) all (?:of )?(?:his|her)|the (?:least|longest)", None),
    # "führte" is missing on purpose: "führte die Migration durch" is no leadership.
    (r"leite(?:t|te|ten)|geleitet|leitung|(?:team)?leiter(?:in)?|führung|geschäftsführer\w*|ceo|led|leads|headed"
     r"|leader|manager|director",
     r"\w*leite\w*|\w*leitung|geleitet|führung|\w*führer\w*|ceo|led|lead\w*|head|manager\w*|director"),
)]
LEVEL = _words(r"expert\w*|advanced|intermediate|fortgeschritten\w*|beginner\w*|anfänger\w*|\w*niveau|\w*stufe|level")
_WHEN = (rf"(?:(?:19|20)\d\d|(?:\d{{1,2}}(?:\.|st|nd|rd|th)?\s?(?:of )?)?(?:{_MONTH})"
         r"|(?:letzt|vorig|vergangen)e\w?|vor kurzem|last|recently)\b")
_ENDED_EARLY = (r"abgebrochen|brach\b.*\bab|drop(?:s|ped)? out", r"entlassen|gefeuert|fired|dismissed|laid off|let go",
                r"gekündigt|kündigte|quit|resigned")
_DONE = (rf"{'|'.join(_ENDED_EARLY)}|absolvierte|beendete|endeten?|abgeschlossen\w*|abgelaufen|verfallen|verlassen"
         r"|verliess|ausgeschieden|aufgehört|fertig|done with|completed|finished|graduated|expired|lapsed|ended"
         r"|(?<!the )left")
SAYS_OVER = re.compile(
    rf"\b(?:{_DONE}|schloss|nicht mehr|no longer)\b"
    r"|\b(?:hat|habe|hatte|ist|sind|war|wurde)\b.*\b(?:absolviert|beendet)\b"
    rf"|\b(?:war|hat|arbeitete|besuchte|dauerte)\b.*(?<!noch )\bbis (?:(?:zum|im|ende|anfang|mitte) )*{_WHEN}"
    rf"|\b(?:was|worked|studied|attended|lasted)\b.*\b(?:until|to) (?:the end of )?{_WHEN}"
    r"|\b(?:hat|besitzt|has|holds|earned|obtained|received)\s+(?:(?:einen|ein|a|an|his|the|den|seinen)\s+)?"
    r"(?:bachelor|bsc|abschluss|degree)", re.I)
SAYS_NOT_OVER = re.compile(
    rf"(?:\b(?:nicht|nie|not|never)|n['’]t)\W+(?:\w+\W+){{0,2}}?(?:{_DONE}|absolviert|beendet)\b"
    rf"|\bschliesst\b(?:(?!{NEGATION.pattern}).)*\bab\b"
    r"|\b(?:will|expects? to|expected to) (?:graduate|finish|complete)\b", re.I)
# What "beendet" in a row does not tell: how it ended, or that somebody wanted it to end.
WAYS_IT_ENDED = [_words(way) for way in (
    *_ENDED_EARLY, r"(?:will|möchte|wollte) nicht (?:mehr|länger)|no longer want(?:s|ed)?")]
SAYS_CURRENT = re.compile(
    r"\b(?:derzeit|aktuell\w*|momentan\w*|zurzeit|gegenwärtig\w*|weiterhin|nach wie vor|immer noch|noch immer"
    r"|(?:ist|läuft|dauert|studiert|arbeitet|besucht|gilt)\b.{0,40}\bnoch|currently|at the moment|still|ongoing|in progress)\b",
    re.I)
VALID = _words(r"gültig(?:e[mnrs]?)?|valid")


def _present(words: str, *past: str) -> re.Pattern:
    """Plain present tense, but not "ist … gewesen" or "ist bis März 2026 gültig"."""
    words_of_the_past = "|".join(("gewesen", "worden", "war", "wurde", "hatte", "bis", "was", "had", "until", *past))
    return re.compile(rf"^(?!.*\b(?:{words_of_the_past})\b).*\b(?:{words})\b", re.I)


PRESENT = {
    "work_experiences": _present(r"arbeitet|works|been working|(?:ist|is)\b[^,]*\b(?:bei|at)(?! which)"),
    # "hat … besucht" is the past as well, and "his studies" is no verb.
    "education": _present(r"studiert|besucht|absolviert|attends|is (?:studying|attending)"
                          r"|(?<!s )(?<!her )(?<!the )studies|(?:ist|is)\b[^,]*\bstudent(?:in)?", "hat", "has"),
    "certificates": _present(VALID.pattern),
}
# Their rows have no dates, and nothing in them ends.
TIMELESS_TABLES = frozenset({"contact_info", "languages", "skills"})
SPOKEN = {"german": "deutsch", "english": "englisch", "french": "französisch", "italian": "italienisch",
          "spanish": "spanisch"}
SPOKEN_NAME = re.compile(rf"\b({'|'.join((*SPOKEN, *SPOKEN.values()))})", re.I)
SPOKEN_LEVEL = _words(rf"{LEVEL.pattern}|[abc][12]|muttersprach\w*|native|mother tongue")
EMPLOYED = _words(r"arbeite\w*|gearbeitet|angestellt|beschäftigt|employed|work(?:ed|s|ing)(?! (?:on|with)\b)")
HIRED = _words(r"angestellt\w*|hired|employee|employed by")
WITHOUT_EMPLOYER = frozenset({"projects", "skills", "education", "contact_info"})
AT_COMPANY = re.compile(r"\b(?:bei|at)\s+(?:der\s+|dem\s+|the\s+)?[A-ZÄÖÜ]")
YEARS_AT_THE_END = re.compile(r"\s+(?:19|20)\d\d(?:\s?[–-]\s?(?:19|20)\d\d)?$")
# "Ist die Plattform schon online?" asks for a state, "Hat sie schon mit Docker gearbeitet?" for an experience.
ASKS_IF_DONE = re.compile(r"^\W*(?:(?:ist|sind|is|are)\b.*\b(?:schon|bereits|already|yet)"
                          r"|(?:hat|has|does)\b.*\b(?:bachelor|bsc|\w*abschluss|degree))\b", re.I)
# "Arbeitet Ada bei Novartis?" asks for today, "Ist Ada bei Novartis gewesen?" does not.
ASKS_FOR_TODAY = re.compile(r"^(?!.*\b(?:gewesen|worden)\b)\W*(?:arbeitet|studiert|ist|is|does\b.*\b(?:work|study))\b"
                            r".*\b(?:bei|an|von|für|at|of|for)\b", re.I)
CLAUSE_END = re.compile(r"[,;:.!?]\s+|\s+[–—-]\s+|\n")


def talks_about_state(claim: str) -> bool:
    return any(pattern.search(claim) for pattern in (SAYS_OVER, SAYS_NOT_OVER, SAYS_CURRENT, VALID))


def without_no(claim: str, question: str) -> str:
    """The claim without a "Nein" that says the same as the rest of it.

    "Nein, die Lehre endete 2024" answers "Arbeitet Ada noch dort?", and the rest is
    compared with the row. After any other question "Nein" needs evidence of its own.
    """
    rest = OPENING_NO.sub("", claim)
    if SAYS_CURRENT.search(rest) or SAYS_NOT_OVER.search(rest):
        same = SAYS_OVER.search(question) or ASKS_IF_DONE.search(question)
    else:
        same = SAYS_OVER.search(rest) and any(
            asks.search(question) for asks in (SAYS_CURRENT, VALID, ASKS_FOR_TODAY))
    return rest if same else claim


def asks_about(question: str, text: str, corpus: Corpus = Corpus()) -> bool:
    """Whether the text contains anything that the question names.

    A true sentence about a finished job is no "Nein" to "Studiert Ada noch?". Words that
    fit every row, such as "arbeitet" or "abgeschlossen", do not count. If the question
    has a name in it, only the name does: not every "Zertifikat" is the one from Cambridge.
    """
    said = own_words(text, corpus)
    named = [word for word in own_words(question, corpus)
             if word not in CONNECTING_WORDS and not talks_about_state(word)]
    names = [word for word in named
             if word in corpus.entities and word not in COMMON_WORDS and not ENTRY.fullmatch(word)]
    # "Studium" and "studiert" are about the same, "Masterabschluss" and "Abschluss" as well.
    return any(_inflected(word, other) or _stem(word)[:5] == _stem(other)[:5] or len(other) > 5 and word.endswith(other)
               for word in names or named for other in said)


def _wrong_state(claim: str, table: str, fields: dict[str, str], corpus: Corpus) -> bool:
    """A finished entry described as current, or an ongoing one as finished."""
    not_over = bool(SAYS_NOT_OVER.search(claim))
    over = bool(SAYS_OVER.search(claim)) and not not_over
    state = entry_state(fields)
    if not (state == "ongoing" and not_over) and any(
            way.search(claim) and not any(map(way.search, fields.values())) for way in WAYS_IT_ENDED):
        return True
    if state == "over":
        present = table in PRESENT and PRESENT[table].search(claim) and not _negates(claim)
        return not over and bool(not_over or SAYS_CURRENT.search(claim) or present)
    if table in TIMELESS_TABLES:
        # "Studentin" is close to "hat das Studium abgeschlossen".
        return over and not any(SAYS_OVER.search(value) for value in fields.values())
    return state == "ongoing" and over and not _task_is_over(claim, fields, corpus)


def _task_is_over(claim: str, fields: dict[str, str], corpus: Corpus) -> bool:
    """The job goes on, but its row says "Migration der Datenbank abgeschlossen" as well."""
    place = f"{fields.get('company', '')} {fields.get('institution', '')}"
    return any(SAYS_OVER.search(clause) and _says_all(own_words(claim, corpus), own_words(f"{clause} {place}"))
               for value in fields.values() for clause in CLAUSE_END.split(value))


def _spoken(text: str) -> set[str]:
    return {SPOKEN.get(name.casefold(), name.casefold()) for name in SPOKEN_NAME.findall(text)}


def _wrong_language(claim: str, document: str) -> bool:
    """A level belongs to the language of its row. "Deutsch und Englisch" gives none."""
    claimed, in_row = _spoken(claim), _spoken(document)
    return bool(claimed - in_row) and (not claimed & in_row or bool(SPOKEN_LEVEL.search(claim)))


def _negates(text: str) -> bool:
    return bool(NEGATION.search(NOT_ONLY.sub(" ", text)))


def agrees(claim: str, passage: str) -> bool:
    """Both say that something is so, or both that it is not.

    "mit NumPy, ohne Frameworks" also supports a positive sentence. One that says
    the opposite, "mit Frameworks", is found by _denied.
    """
    if _negates(SAYS_NOT_OVER.sub(" ", claim)):
        return _negates(passage)
    return not _negates(WITHOUT.sub(" ", passage))


def own_words(text: str, corpus: Corpus = Corpus()) -> list[str]:
    """The words that carry the statement, lowercased."""
    return [word for word in map(str.casefold, WORD.findall(text))
            if len(word) > 2 and word not in FUNCTION_WORDS and word not in corpus.names
            and not NEGATION.fullmatch(word)]


def _stem(word: str) -> str:
    """"rechnet", "rechnen" and "berechnet" are the same."""
    return re.sub(r"^(?:be|ver|er|ent|zer)(?=\w{5})", "", word)[:STEM_LENGTH]


def _says_all(words: list[str], said: list[str]) -> bool:
    """Every one of the words is among those said, in some form."""
    return all(any(_stem(word) == _stem(other) or _inflected(word, other) for other in said) for word in words)


def _denied(claim: str, document: str, corpus: Corpus) -> bool:
    """The row says "das Sprachmodell rechnet nie", the claim says that it does.

    The row may say more than the claim: "auf 200 Testfällen war es nicht genauer"
    denies "es war genauer". But then the claim has to name what is denied, "genauer".
    """
    said = own_words(claim, corpus)
    return any((words := own_words(clause, corpus)) and said
               and (_says_all(words, said) or _says_all(said, words) and _says_all(_denied_word(clause), said))
               for clause in CLAUSE_END.split(document) if _negates(clause))


def _denied_word(clause: str) -> list[str]:
    """What the negation stands next to: "nicht genauer" denies "genauer", "rechnet nie" denies "rechnet"."""
    before, _, after = NEGATION.sub("\n", NOT_ONLY.sub(" ", clause), count=1).partition("\n")
    return own_words(after)[:1] or own_words(before)[-1:]


def contradiction(claim: str, table: str, document: str, corpus: Corpus = Corpus(), language: str = "de") -> str:
    """Why this row cannot support the claim, or "" if no rule objects."""
    fields = document_fields(document)
    title = fields.get(TITLE_FIELDS.get(table, "name"), "")
    plain, evidence = _with_digits(_plain(claim)), _plain(document)
    if _wrong_address(claim, document, corpus.names):
        return "address"
    if _wrong_figure(claim, document, language):
        return "figure"
    if _about_all_rows(claim, language, title) - _about_all_rows(document, language, title):
        return "all rows"
    if any(said.search(plain) and not needed.search(evidence) for said, needed in NEEDED_WORDS):
        return "level"
    if _wrong_state(claim, table, fields, corpus):
        return "state"
    if not _negates(claim):
        # A hackathon for PostFinance is no job at PostFinance, and a student of the FHNW does not work there.
        if table in WITHOUT_EMPLOYER and fields.get("degree_type") != "Ausbildung" and (
                EMPLOYED.search(claim) and AT_COMPANY.search(claim.replace(title, " ") if title else claim)
                or HIRED.search(claim) and not HIRED.search(document)):
            return "employment"
        if _denied(claim, document, corpus):
            return "opposite"
    if table == "languages" and _wrong_language(claim, document):
        return "name"
    known = frozenset(word.casefold() for word in WORD.findall(evidence))
    known |= {german for english, german in GERMAN_ROLES.items() if english in known}
    known |= {english for english, german in SPOKEN.items() if german in known}
    words = WORD.findall(plain)
    if words and OPENING_WORD.fullmatch(words[0]) and words[0].casefold() not in corpus.entities:
        words = words[1:]
    return "name" if any(_is_foreign(word, known, corpus) for word in words) else ""


# ---------------------------------------------------------------- overviews
@dataclass(frozen=True)
class Listing:
    """A sentence about all rows, computed from them: how many there are, and which.

    A statement that cites it is never shown in its own words. Whatever it says,
    the visitor reads what the database says, so there is nothing to verify.
    """
    lead: str
    items: tuple[str, ...]
    language: str = "de"

    @property
    def text(self) -> str:
        return f"{self.lead}: {self._joined(self.items)}."

    def about(self, claim: str) -> str:
        """The sentence with the names that the claim mentions, or with none if it only counts."""
        named = tuple(name for name in self.items if _mentions(claim, name))
        if named and len(named) < len(self.items):
            return f"{self.lead}, {'including' if self.language == 'en' else 'darunter'} {self._joined(named)}."
        return f"{self.lead}." if not named and shares_a_figure(claim, self.lead) else self.text

    def _joined(self, names: tuple[str, ...]) -> str:
        return (" and " if self.language == "en" else " und ").join(filter(None, (", ".join(names[:-1]), names[-1])))


def in_words_of(lists: Sequence[Listing], claim: str, corpus: Corpus = Corpus(), question: str = "") -> str:
    """What the lists say, as short as the claim and the question allow.

    A claim that says anything beyond the lists gets all names, and so does a question
    for a name that is on none of them. After "Kennt Luca Kubernetes?" the count alone,
    "Luca hat 18 Skills", would sound like a yes.
    """
    everything = " ".join(listing.text for listing in lists)
    said = [word for word in TOKEN.findall(claim.casefold())
            if not (word.isdigit() or word in FUNCTION_WORDS or word in NUMBER_WORDS or word in corpus.names)]
    asked = [word for word in TOKEN.findall(question.casefold()) if not _is_ordinary(word, corpus)]
    if not _says_all([*said, *asked], TOKEN.findall(everything.casefold())):
        return everything
    return " ".join(listing.about(claim) for listing in lists)


def _is_ordinary(word: str, corpus: Corpus) -> bool:
    """A lowercase word of a question that is no name, as far as the word lists and the rows tell."""
    return (word.isdigit() or word in corpus.names or word in NUMBER_WORDS
            or any(word in words for words in (FUNCTION_WORDS, COMMON_WORDS, CONNECTING_WORDS, ASKING_WORDS))
            or word in corpus.vocabulary and word not in corpus.entities)


def names_of(title: str) -> set[str]:
    """"Paxi (Pax Digital Advisor)" is also called "Paxi", "MySQL / MariaDB" "MySQL"
    and "Graphanalyse: 20 Minuten 2020–2024" "20 Minuten"."""
    parts = [part for part in re.split(r"\s+[–/-]\s+|:\s+|\s*[()]\s*", title) if re.search(r"[^\W\d]", part)]
    return {title, *parts, *(YEARS_AT_THE_END.sub("", part) for part in parts)}


def names_used(claim: str, title: str) -> set[str]:
    """The names of a row, but not a part that the claim means as a figure.

    "bei 20 Minuten" names the newspaper, "dauerte 20 Minuten" and "innerhalb von 20 Minuten" do not.
    """
    return {name for name in names_of(title) if name == title or not name[0].isdigit()
            or re.search(rf"(?<!innerhalb )(?<!dauer )(?<!zeit )\b(?:bei|von|für|\w*zeitung|redaktion|at|of|for|by|from"
                         rf"|the|newspaper|newsroom)\W+{re.escape(name)}", claim, re.I)}


def _mentions(claim: str, name: str) -> bool:
    return any(re.search(rf"(?<!\w){re.escape(part)}(?:s(?!\w)|(?!\w))", claim, re.I) for part in names_of(name))
