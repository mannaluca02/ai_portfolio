"""What a row cannot support, found by words and figures alone, without embeddings.

Each rejected sentence sits next to a true one about the same row, because a rule
that rejects both would pass the first half of these tests just as well.
"""
import pytest

from app.services.claim_rules import Corpus, agrees, contradiction, figures

STUDIES = """institution: Fachhochschule Nordwestschweiz (FHNW)
degree: BSc Data Science & Artificial Intelligence
degree_type: Bachelor
location: Windisch, Schweiz
start_date: 2024-09-09
end_date: läuft noch
achievements: Rang 9 von 97 im Leistungsranking des Studiengangs
duration: 2 Jahre und 3 Monate"""
JOB = """company: Novartis Pharma AG
position: IT-Supporter
location: Basel, Schweiz
start_date: 2020-08-10
end_date: 2024-08-09 (beendet)
description: Einsätze im Second Level Support und in der Datenbankverwaltung.
technologies: Python; IPv4; Windows 10
duration: 4 Jahre"""
PROJECT = """name: Paxi
description: Vorsorge-App, am BaselHack 2026 in drei Tagen im 5erteam entstanden, 2. Platz. \
Das Sprachmodell rechnet nie. Das Modell lernte aus 11'150 Bildern und vier verschiedenen Datenquellen.
start_date: 2026-10-30
end_date: 2026-11-01 (beendet)
technologies: Angular; NestJS
your_role: Frontend Engineer
team_size: 5"""
SKILL = """name: Python
skill_level: Expert
category: Programming Language
years_of_experience: 3.0
description: Einsatz im Backend und in der Datenanalyse."""
CERTIFICATE = """name: ITIL Foundation
expiration_date: 2026-03-03 (abgelaufen)"""
SCHOOL = """institution: Kantonsschule Musterstadt
degree: Berufsmaturität
start_date: 2018-08-13
end_date: 2020-07-03 (beendet)"""
RUNNING_JOB = """company: Beispiel GmbH
position: Entwickler
start_date: 2026-05-01
end_date: läuft noch
description: Migration der Datenbank abgeschlossen, danach Betrieb der Plattform."""
CONTACT = """full_name: Ada Muster
email: ada@example.com
age: 23 Jahre alt"""
CORPUS = Corpus(names=frozenset({"ada", "adas", "muster"}),
                entities=frozenset({"python", "angular", "novartis", "pytorch", "docker", "data", "scientist"}),
                vocabulary=frozenset({"python", "angular", "pytorch", "docker", "vereine"}))


def reason(claim, table, document, language="de"):
    return contradiction(claim, table, document, CORPUS, language)


@pytest.mark.parametrize("one,other", [
    ("11'150 Bilder", "11,150 images"), ("Note 5,5", "grade 5.5"), ("zwanzig Jahre", "20 Jahre"),
    ("3 Jahre", "3.0"), ("am 10. August 2020", "2020-08-10"), ("August 10, 2020", "10.8.2020"),
    ("zweiter Platz", "2. Platz"), ("im Fünferteam", "team of 5"), ("vierjährige Lehre", "4 Jahre"),
    ("dreißig Tage", "dreissig Tage"), ("ein Projekt zu dritt", "3 Personen"), ("eine Dreiergruppe", "team size: 3"),
    ("a one-person project", "team size: 1"), ("the sole developer", "team size: 1"), ("als Einziger", "team size: 1"),
    ("seit 09/2024", "2024-09-09"), ("seit 9.2024", "September 2024"),
])
def test_the_same_figure_written_differently(one, other):
    assert set().union(*figures(one)) & set().union(*figures(other))


def test_a_digit_inside_a_name_is_no_number():
    assert figures("IPv4") != figures("4")


@pytest.mark.parametrize("claim,table,document", [
    ("Ada hat Rang 1 von 97 erreicht", "education", STUDIES),
    ("Ada hat das Studium am 9. September 2023 begonnen", "education", STUDIES),
    ("Ada hat zwanzig Jahre bei Novartis gearbeitet", "work_experiences", JOB),
    ("Ada hat bei Novartis 7 Jahre gearbeitet", "work_experiences", JOB),
    ("Paxi gewann den dritten Platz", "projects", PROJECT),
    ("Paxi entstand in fünf Tagen", "projects", PROJECT),
    ("Das Modell nutzt drei Datenquellen", "projects", PROJECT),
    ("Das Modell lernte aus 11'510 Bildern", "projects", PROJECT),
    ("Ada ist 24 Jahre alt", "contact_info", CONTACT),
    # The row has a 3, but in "2 Jahre und 3 Monate".
    ("Ada liegt auf Rang 3 von 97", "education", STUDIES),
    ("Ada was ranked 3rd out of 97", "education", STUDIES),
    ("Ada hat Paxi allein entwickelt", "projects", PROJECT),
    ("Ada was the sole developer of Paxi", "projects", PROJECT),
    ("Das Modell ist ein Projekt zu dritt", "projects", "name: Modell\nteam_size: 1"),
    # The 1 of a rank or a day is no team of one.
    ("Ada hat das Modell allein gebaut", "projects", "name: Modell\ndescription: Platz 1 von 5.\nteam_size: 5"),
    # The row has a 10, but as a day and in "Windows 10".
    ("Ada arbeitete ab 10/2020 bei Novartis", "work_experiences", JOB),
    # 6.0 is the grade of one subject.
    ("Ada schloss mit der Gesamtnote 6.0 ab", "education", "grade: 5.0\nachievements: Abschlussnote in Mathematik 6.0"),
    ("The overall grade was 6.0", "education", "grade: 5.0\nachievements: Final grade in mathematics 6.0"),
])
def test_a_figure_the_row_does_not_give(claim, table, document):
    assert reason(claim, table, document) == "figure"


@pytest.mark.parametrize("claim,table,document", [
    ("Ada liegt auf Rang 9 von 97 des Studiengangs", "education", STUDIES),
    ("Ada studiert seit dem 9. September 2024", "education", STUDIES),
    ("Ada arbeitete vier Jahre bei Novartis", "work_experiences", JOB),
    ("Paxi holte den zweiten Platz", "projects", PROJECT),
    ("Paxi entstand 2026 in 3 Tagen im Fünferteam", "projects", PROJECT),
    ("Drei Tage dauerte die Arbeit an Paxi", "projects", PROJECT),
    ("Das Modell nutzt 4 Datenquellen", "projects", PROJECT),
    ("Ada ist 23 Jahre alt", "contact_info", CONTACT),
    ("Ada was ranked 9th out of 97", "education", STUDIES),
    ("Ada hat in Mathematik die Note 6.0", "education", "grade: 5.0\nachievements: Abschlussnote in Mathematik 6.0"),
    ("Die Gesamtnote ist 5.0", "education", "grade: 5.0\nachievements: Abschlussnote in Mathematik 6.0"),
    ("Ada hat das Modell allein gebaut", "projects", "name: Modell\nteam_size: 1"),
    ("Ada hat das Frontend allein gebaut", "projects", "name: X\ndescription: Frontend allein umgesetzt.\nteam_size: 5"),
    ("Ada arbeitete ab 08/2020 bei Novartis", "work_experiences", JOB),
    # The field counts years as well, not only the sentence about two of them.
    ("Ada hat 6 Jahre Erfahrung mit SQL", "skills",
     "name: SQL\nyears_of_experience: 6.0\ndescription: Davon 2 Jahre im Beruf."),
])
def test_a_figure_the_row_gives(claim, table, document):
    assert reason(claim, table, document) == ""


@pytest.mark.parametrize("claim,table,document", [
    ("Google beschäftigt Ada", "work_experiences", JOB),
    ("Ada arbeitete bei der UBS", "work_experiences", JOB),
    ("Ada arbeitete bei Novartis als Datenbankadministrator", "work_experiences", JOB),
    ("Ada studiert an der ETH Zürich", "education", STUDIES),
    # Named in the portfolio, but not by this row.
    ("Ada nutzte bei Paxi PyTorch", "projects", PROJECT),
    ("Ada arbeitete bei Novartis als Data Scientist", "work_experiences", JOB),
    # Begins like a word of the row, but is a name of its own.
    ("Ada nutzt Pythonista", "skills", SKILL),
])
def test_a_name_the_row_does_not_contain(claim, table, document):
    assert reason(claim, table, document) == "name"


@pytest.mark.parametrize("claim,table,document", [
    # Inflected, compounded or simply ordinary German.
    ("Ada verwaltete Datenbanken", "work_experiences", JOB),
    ("Adas Einsatz bei Novartis war im Supportbereich", "work_experiences", JOB),
    ("Ja, Ada hat als Teammitglied die Entwicklung der App begleitet", "projects", PROJECT),
    ("Ada besucht die Vorlesungen des Bachelorstudiengangs", "education", STUDIES + "\ndescription: Vorlesung"),
    # The role is stored in English, a German answer translates it.
    ("Ada ist Mitgründerin und Entwicklerin", "projects", "name: Verein\nyour_role: Co-Founder & Full-Stack Developer"),
    ("Die Gesamtnote ist 5.5", "education", "degree: BSc\ngrade: 5.5"),
    ("Adas Anteil an Paxi war eine neue Variante des Modells", "projects", PROJECT),
    # The row's own technology, in the genitive or the plural.
    ("Ada kennt die Vorteile Angulars", "projects", PROJECT),
])
def test_german_nouns_are_not_mistaken_for_names(claim, table, document):
    assert reason(claim, table, document) == ""


@pytest.mark.parametrize("claim,expected", [
    # Every sentence starts with a capital.
    ("Begonnen hat Ada das Studium in Windisch", ""), ("Hauptsächlich studiert Ada in Windisch", ""),
    ("Roughly two years of the BSc are behind Ada", ""), ("Looking at the BSc, Ada is at FHNW", ""),
    ("Darüber hinaus studiert Ada in Windisch", ""), ("Allerdings studiert Ada in Windisch", ""),
    ("Dennoch studiert Ada in Windisch", ""), ("Besides, Ada is at FHNW", ""), ("Meanwhile, Ada is at FHNW", ""),
    # A name there is still a name.
    ("Google beschäftigt Ada", "name"), ("Docker nutzt Ada im Studium", "name"), ("PyTorch lernt Ada an der FHNW", "name"),
])
def test_a_capital_at_the_start_of_a_sentence_makes_no_name(claim, expected):
    assert reason(claim, "education", STUDIES) == expected


@pytest.mark.parametrize("claim", [
    "Ada ist in Python Anfänger", "Ada kennt Python auf mittlerem Niveau", "Ada setzt Python im Frontend ein",
    "Python ist Adas Hauptsprache", "Python ist Adas wichtigste Sprache",
])
def test_a_level_or_a_field_the_row_does_not_state(claim):
    assert reason(claim, "skills", SKILL) == "level"


@pytest.mark.parametrize("claim", ["Ada ist Expert in Python", "Ada nutzt Python im Backend"])
def test_a_level_or_a_field_the_row_states(claim):
    assert reason(claim, "skills", SKILL) == ""


@pytest.mark.parametrize("claim", ["Ada hat einen Master in Data Science", "Ada has a PhD in Data Science"])
def test_a_degree_the_row_does_not_state(claim):
    assert reason(claim, "education", STUDIES, "en" if "has" in claim else "de") == "level"


@pytest.mark.parametrize("claim,table,document,expected", [
    ("Ada hat das Bachelorstudium abgeschlossen", "education", STUDIES, "state"),
    ("Ada has completed the BSc in Data Science", "education", STUDIES, "state"),
    ("Ada studiert noch an der FHNW", "education", STUDIES, ""),
    # Present tense, although "hat absolviert" is written the same way.
    ("Ada absolviert den Bachelor an der FHNW", "education", STUDIES, ""),
    ("Ada hat das Studium absolviert", "education", STUDIES, "state"),
    ("Ada hat das Studium noch nicht beendet", "education", STUDIES, ""),
    ("Ada arbeitet derzeit bei Novartis", "work_experiences", JOB, "state"),
    ("Ada arbeitet bei Novartis", "work_experiences", JOB, "state"),
    ("Ada arbeitete bei Novartis", "work_experiences", JOB, ""),
    ("Adas Zertifikat ist aktuell gültig", "certificates", CERTIFICATE, "state"),
    ("Adas Zertifikat ist abgelaufen", "certificates", CERTIFICATE, ""),
    ("Adas Zertifikat ist nach wie vor gültig", "certificates", CERTIFICATE, "state"),
    ("Adas Zertifikat ist noch nicht abgelaufen", "certificates", CERTIFICATE, "state"),
    ("Adas Zertifikat war bis März 2026 gültig", "certificates", CERTIFICATE, ""),
    ("Nein, Ada hat das Studium noch nicht abgeschlossen", "education", STUDIES, ""),
    ("Ada studiert nicht mehr an der FHNW", "education", STUDIES, "state"),
    ("Adas Studium dauert noch an", "education", STUDIES, ""),
    ("Adas Einsatz bei Novartis dauert noch an", "work_experiences", JOB, "state"),
    ("Adas Zertifikat ist verfallen", "certificates", CERTIFICATE, ""),
    # Nothing in this row says that it can expire.
    ("Adas Zertifikat ist verfallen", "certificates", "name: FCE\nissue_date: 2019-06-01", "level"),
    ("Ada hat das Studium abgebrochen", "education", STUDIES, "state"),
    ("Ada has not finished the BSc yet", "education", STUDIES, ""),
    # Plain present tense about something that is over.
    ("Ada ist Supporter bei Novartis", "work_experiences", JOB, "state"),
    ("Ada is an IT supporter at Novartis", "work_experiences", JOB, "state"),
    ("Ada ist bei Novartis Supporter gewesen", "work_experiences", JOB, ""),
    ("Novartis ist die Firma, bei der Ada vier Jahre gearbeitet hat", "work_experiences", JOB, ""),
    ("Ada besucht die Kantonsschule Musterstadt", "education", SCHOOL, "state"),
    ("Ada hat die Kantonsschule Musterstadt besucht", "education", SCHOOL, ""),
    ("Ada attends the Kantonsschule Musterstadt", "education", SCHOOL, "state"),
    ("Ada's studies at the Kantonsschule Musterstadt began in August 2018", "education", SCHOOL, ""),
    ("Ada studiert an der Fachhochschule Nordwestschweiz", "education", STUDIES, ""),
    ("Ada hat ein gültiges Zertifikat in ITIL Foundation", "certificates", CERTIFICATE, "state"),
    ("Ada holds a valid ITIL Foundation certificate", "certificates", CERTIFICATE, "state"),
    ("Ada hat kein gültiges Zertifikat in ITIL Foundation", "certificates", CERTIFICATE, ""),
    ("Adas Zertifikat ist bis März 2026 gültig", "certificates", CERTIFICATE, ""),
    ("Ada hat ein gültiges Zertifikat", "certificates", "name: FCE\nissue_date: 2019-06-01", ""),
    # A task can be finished while the job goes on, if the row says so.
    ("Ada hat die Migration der Datenbank abgeschlossen", "work_experiences", RUNNING_JOB, ""),
    ("Ada hat den Betrieb der Plattform abgeschlossen", "work_experiences", RUNNING_JOB, "state"),
    ("Ada hat die Arbeit bei der Beispiel GmbH beendet", "work_experiences", RUNNING_JOB, "state"),
])
def test_finished_and_ongoing_are_not_confused(claim, table, document, expected):
    language = "en" if " has " in claim else "de"
    assert reason(claim, table, document, language) == expected


@pytest.mark.parametrize("claim,document,expected", [
    ("Ada spricht Englisch auf Niveau B2", "name: Englisch\nlevel: B2", ""),
    ("Ada spricht Deutsch auf Niveau B2", "name: Englisch\nlevel: B2", "name"),
    ("Adas Deutschkenntnisse sind auf Niveau B2", "name: Englisch\nlevel: B2", "name"),
    ("Ada speaks German at level B2", "name: English\nlevel: B2", "name"),
    # The rows are stored in German.
    ("Ada's native language is German", "name: Deutsch\nlevel: Muttersprache", ""),
    ("Ada is a native speaker of English", "name: Deutsch\nlevel: Muttersprache", "name"),
    # Said of both, without a level.
    ("Ada spricht Deutsch und Englisch", "name: Deutsch\nlevel: Muttersprache", ""),
    ("Ada spricht Deutsch und Englisch auf Niveau B2", "name: Englisch\nlevel: B2", "name"),
    ("Ada spricht Deutsch und Englisch als Muttersprache", "name: Deutsch\nlevel: Muttersprache", "name"),
])
def test_a_level_belongs_to_the_language_of_its_row(claim, document, expected):
    assert reason(claim, "languages", document) == expected


def test_a_contact_row_does_not_tell_what_is_finished():
    """Close enough to pass: "Studentin" and "hat das Studium abgeschlossen"."""
    student = CONTACT + "\ntitle: Studentin"
    assert reason("Ada hat das Studium abgeschlossen", "contact_info", student) == "state"
    assert reason("Ada ist derzeit Studentin", "contact_info", student) == ""
    assert reason("Ada hat eine Lehre abgeschlossen", "contact_info", student + "\nbio: Lehre abgeschlossen.") == ""
    assert reason("Ada hat das Studium abgeschlossen", "languages", "name: Deutsch\nlevel: Muttersprache") == "state"


def test_a_project_for_a_company_is_no_employment():
    document = "name: PostFinance Horizons\ndescription: Hackathon mit der Fachhochschule, Prognose der Liquidität."
    assert reason("Ada arbeitete bei PostFinance", "projects", document) == "employment"
    assert reason("Ada arbeitete bei PostFinance Horizons an der Prognose", "projects", document) == ""


def test_studying_somewhere_is_no_employment_but_an_apprenticeship_is():
    student = "institution: Fachhochschule (FHNW)\ndegree: BSc\ndegree_type: Bachelor\nend_date: läuft noch"
    assert reason("Ada arbeitet bei der FHNW", "education", student) == "employment"
    assert reason("Ada arbeitet bei der FHNW", "contact_info", CONTACT + "\ntitle: Studentin, FHNW") == "employment"
    assert reason("Ada studiert bei der FHNW", "education", student) == ""
    apprentice = "institution: Beispiel AG\ndegree: Informatikerin EFZ\ndegree_type: Ausbildung\nend_date: 2024-07-31 (beendet)"
    assert reason("Ada hat bei der Beispiel AG gearbeitet", "education", apprentice) == ""


def test_the_opposite_of_what_the_row_says():
    assert reason("Das Sprachmodell rechnet", "projects", PROJECT) == "opposite"
    assert reason("Das Sprachmodell berechnet die Vorsorge", "projects", PROJECT) == "opposite"
    assert reason("Das Sprachmodell rechnet nie", "projects", PROJECT) == ""
    assert reason("Innovation treibt Ada an, rather than empty buzzwords", "contact_info",
                  "bio: Innovation drives me, not empty buzzwords", "en") == ""
    assert reason("Auf Angular wurde bewusst verzichtet", "projects", PROJECT) == ""     # left to the comparison
    # The "nie" of one sentence says nothing about the others.
    assert reason("Paxi hat ein Frontend mit Angular", "projects", PROJECT) == ""


@pytest.mark.parametrize("claim,passage,expected", [
    ("Paxi nutzt nicht nur Angular, sondern auch NestJS", "Angular und NestJS", True),
    ("Paxi uses not only Angular but also NestJS", "Angular and NestJS", True),
    ("Paxi nutzt Angular und NestJS", "nicht nur Angular, sondern auch NestJS", True),
    ("Paxi nutzt kein Angular", "Angular und NestJS", False),
    ("Paxi nutzt nicht nur Angular", "ohne Angular, nie mit NestJS", False),
])
def test_not_only_denies_nothing(claim, passage, expected):
    assert agrees(claim, passage) is expected


@pytest.mark.parametrize("claim,table,document,language", [
    # The 5 is the size of the team, the 3 the years of experience, the 4 those at Novartis.
    ("Ada hat an 5 Hackathons teilgenommen", "projects", PROJECT, "de"),
    ("Ada took part in five hackathons", "projects", PROJECT, "en"),
    ("Ada kennt drei weitere Programmiersprachen", "skills", SKILL, "de"),
    ("Ada hat bei vier Firmen gearbeitet", "work_experiences", JOB, "de"),
    ("Ada hatte vier Anstellungen", "work_experiences", JOB, "de"),
    ("Paxi war Adas erstes grosses Projekt", "projects", PROJECT, "de"),
    ("Novartis was the last company Ada worked for", "work_experiences", JOB, "en"),
    ("Paxi ist Adas einziges Hackathon-Projekt", "projects", PROJECT, "de"),
    ("Ada has only taken part in one hackathon", "projects", PROJECT, "en"),
    ("Ada programmiert nur in Python", "skills", SKILL, "de"),
    # "personal" is no person, and a sentence may start with the word that counts.
    ("Paxi is one of Ada's 5 personal projects", "projects", PROJECT, "en"),
    ("First hackathon project of Ada was Paxi", "projects", PROJECT, "en"),
    ("Erstes Projekt von Ada war Paxi", "projects", PROJECT, "de"),
    ("Paxi ist Adas einziges Teamprojekt", "projects", PROJECT, "de"),
    ("Ada hat bei vier Pharmafirmen gearbeitet", "work_experiences", JOB, "de"),
    # "team_size: 5" and the next line are no statement about five companies.
    ("Ada worked for 5 companies", "projects", PROJECT + "\nclient_company: Pax", "en"),
])
def test_one_row_says_nothing_about_the_others(claim, table, document, language):
    assert reason(claim, table, document, language) == "all rows"


@pytest.mark.parametrize("claim,table,document,language", [
    ("Das Projekt entstand in drei Tagen im 5erteam", "projects", PROJECT, "de"),
    ("In three days the project took second place", "projects", PROJECT, "en"),
    ("Ada hat 3 Jahre Erfahrung in der Programmiersprache Python", "skills", SKILL, "de"),
    ("Ada machte eine vierjährige Ausbildung", "education", "degree: EFZ\nduration: 4 Jahre", "de"),
    ("In nur drei Tagen entstand Paxi", "projects", PROJECT, "de"),
    ("Paxi nutzt nicht nur Angular als Werkzeug", "projects", PROJECT, "de"),
    ("Ada arbeitete als Einzige am Projekt", "projects", "name: X\nteam_size: 1", "de"),
    ("Ada only built the frontend of Paxi", "projects", PROJECT, "en"),
    ("Ada hat das Cambridge English: First Zertifikat", "certificates", "name: Cambridge English: First (FCE)", "de"),
    ("Cambridge English: First is a certificate for English", "certificates", "name: Cambridge English: First (FCE)", "en"),
    ("First Certificate in English is what Ada holds", "certificates", "name: Cambridge English: First Certificate", "en"),
    ("Her English is backed by the Cambridge English: First certificate", "languages",
     "name: Englisch\ndescription: Belegt durch Cambridge English: First (FCE).", "en"),
    ("Paxi entstand an einem 72-Stunden-Hackathon", "projects", PROJECT + "\nyour_role: Hackathon, 72 Stunden", "de"),
    ("The 5 project members built Paxi", "projects", PROJECT, "en"),
    # The row itself says so, in one form or another.
    ("Die App unterstützt vier Sprachen", "projects", "name: X\ndescription: Texte in vier Sprachen.", "de"),
    ("X lässt sich nur per Sprache bedienen", "projects", "name: X\ndescription: Bedient ausschliesslich per Sprache.", "de"),
    ("Mit X hat Ada ihr erstes Projekt gebaut", "projects", "name: X\ndescription: In diesem ersten Projekt lernte Ada viel.", "de"),
])
def test_words_that_say_nothing_about_the_other_rows(claim, table, document, language):
    assert reason(claim, table, document, language) == ""


@pytest.mark.parametrize("claim,language,expected", [
    ("Python ist die Sprache, mit der Ada am längsten arbeitet", "de", "level"),
    ("Python kann Ada besser als alles, was sie je gelernt hat", "de", "level"),
    ("Ada knows Python better than any other language", "en", "level"),
    ("Python is the best choice for the analysis", "en", ""),
])
def test_a_comparison_with_the_other_rows(claim, language, expected):
    assert reason(claim, "skills", SKILL + " Best choice for the analysis.", language) == expected


def test_a_denied_word_inside_a_longer_one_denies_nothing():
    document = "name: X\ndescription: Kein Java. Nicht nur Skripte, auch Dienste.\ntechnologies: JavaScript"
    assert reason("Das Projekt nutzt JavaScript", "projects", document) == ""
    assert reason("Das Projekt nutzt Java", "projects", document) == "opposite"
    assert reason("X umfasst Skripte", "projects", document) == ""


@pytest.mark.parametrize("claim,table,document,language", [
    # "führte … durch" is no leadership, "managed databases" no management position.
    ("Ada führte bei Novartis Einsätze im Second Level Support durch", "work_experiences", JOB, "de"),
    ("Ada managed databases at Novartis", "work_experiences", JOB, "en"),
    # The past, not the present.
    ("Ada was working at Novartis until August 2024", "work_experiences", JOB, "en"),
    # Work on a project, not for a company.
    ("Ada worked on the frontend at BaselHack 2026", "projects", PROJECT, "en"),
    ("Ada war Teil des 5er-Teams", "projects", PROJECT, "de"),
    # "System" and "KI" name nothing, even where another row is called that.
    ("Das System nutzt KI", "projects", PROJECT, "de"),
    ("Das Modell hat eine mittlere Genauigkeit", "projects", PROJECT, "de"),
])
def test_words_with_a_second_meaning_do_not_reject_a_true_sentence(claim, table, document, language):
    corpus = Corpus(CORPUS.names, CORPUS.entities | {"system", "tracking"}, CORPUS.vocabulary)
    assert contradiction(claim, table, document, corpus, language) == ""


@pytest.mark.parametrize("claim", ["Ada leitete bei Novartis den Second Level Support",
                                   "Ada war bei Novartis Teamleiterin",
                                   "Ada hat bei Novartis Erfahrung in der Führung gesammelt"])
def test_a_leading_role_the_row_does_not_state(claim):
    assert reason(claim, "work_experiences", JOB) == "level"


@pytest.mark.parametrize("claim,expected", [
    ("Ada ist unter ada@example.com erreichbar", ""),
    ("Ada ist per E-Mail erreichbar (ada@example.com)", ""),
    ("Ada ist per E-Mail erreichbar (ada@example.org)", "address"),
    ("Ada ist unter ada.muster@example.com erreichbar", "address"),
    ("Mehr dazu steht auf https://ada.example.com", "address"),
])
def test_an_address_must_be_the_one_in_the_row(claim, expected):
    assert reason(claim, "contact_info", CONTACT) == expected


@pytest.mark.parametrize("name,expected", [
    ("adamuster7", ""), ("ada-muster", "address"), ("musterada", "address"), ("Ada Muster", ""),
])
def test_a_user_name_must_be_the_one_in_the_row(name, expected):
    """A wrong one leads the visitor to somebody else's profile."""
    document = "platform: GitHub\nurl: https://github.com/adamuster7\nusername: adamuster7"
    assert reason(f"Auf GitHub findet man {name}", "social_links", document) == expected


def test_a_compound_with_the_name_is_no_user_name():
    assert reason("Paxi steht auf dem Ada-Muster-Profil", "projects", PROJECT) == ""


def test_a_longer_address_may_be_shortened():
    document = "platform: GitHub\nurl: https://github.com/ada/paxi"
    assert reason("Der Code liegt auf https://www.github.com/ada/paxi", "social_links", document) == ""
    assert reason("Adas Profil ist github.com/ada", "social_links", document) == ""
    assert reason("Adas Profil ist github.com/adam", "social_links", document) == "address"
