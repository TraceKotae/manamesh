"""The scratch vault and the questions put to Obsidian's own resolver.

FILES is a vault of awkward names — every class the three surfaces could read differently.
LINKS are link targets (the text before any `#` or `|`), SOURCES the notes a link is read as
standing in ("" = none: an answer in a chat room). The probe asks Obsidian for every pair.
"""
import unicodedata

FILES = [
    "index.md", "Second Note.md",
    "Folder/Deep Note.md", "Folder/x.md",
    "Topic/Topic.md",
    "Sub/Nested/Nested.md", "Sub/Nested/x.md", "Sub/x.md",
    "A/Same.md", "A/x.md", "B/Same.md", "B/x.md",
    "Same2.md", "C/Same2.md", "C/x.md",
    "D/E/Deep.md", "D/E/x.md", "D/x.md", "F/Deep.md", "F/x.md",
    "Twin/Twin.md", "Else/Twin.md",
    "laws/index.md", "laws/x.md", "laws/hgb.pdf", "laws/hgb.txt", "laws/ao.pdf",
    "R&D 100%.md", "Über Uns.md", "Maps/Map One.png", "Note v2.1.md",
    "Cases/One/Case One.md",
    "Briefing/2026-07-05.md", "Briefing/x.md", "journal/2026-07-05.md", "journal/x.md",
    "Upper/Case Note.md", "lower/case note.md",
    ".hidden/Secret.md", "no-extension",
    "Doc.md", "Doc.pdf",
    "Zeta/Only.md",
    "T/a/Tri.md", "T/b/Tri.md", "U/Tri.md",
    "Path/To/Leaf.md", "Other/To/Leaf.md", "Deeper/Path/To/Leaf2.md",
    "webapi/Auth.md", "docs/api/Auth.md",
    "Zed/Last.md", "Alpha/Last.md", "Mid/Deep/Last.md",
    # what decides between paths of one length: built in an order that is neither alphabet
    "m2/Eq.md", "m1/Eq.md", "M3/Eq.md",
    "ab/c/Eq2.md", "abcd/Eq2.md",              # one length, two depths
    "É/Eq3.md", "Z/Eq3.md",                    # code point or the language's alphabet
    "ÄÖ/Eq4.md", "abc/Eq4.md",                 # counted in characters or in bytes
    "D/E/G.md", "D/Long/G.md", "Q/G.md",       # two below the linking note's folder, one outside
]

LINKS = [
    # one note of that name
    "Second Note", "second note", "SECOND NOTE", "Second Note.md", "second-note", "Second_Note",
    " Second Note", "Second Note ",
    "Deep Note", "Folder/Deep Note", "folder/deep note", "/Folder/Deep Note", "Folder/Deep Note.md",
    "./Deep Note", "./Second Note", "../Second Note",
    "Only", "Zeta/Only", "zeta/only",
    # a note named like its folder; a folder's own name
    "Topic", "topic", "Topic/Topic",
    "Nested", "Nested/Nested", "Sub/Nested", "Sub/Nested/Nested", "sub/nested/nested",
    "laws", "laws/", "Folder", "Folder/",
    # a name several notes share
    "Same", "same", "A/Same", "B/Same", "a/same",
    "Same2", "C/Same2",
    "Deep", "E/Deep", "D/E/Deep", "F/Deep",
    "Twin", "Twin/Twin", "Else/Twin",
    "index", "Index", "laws/index",
    "2026-07-05", "Briefing/2026-07-05", "journal/2026-07-05",
    "Case Note", "case note", "CASE NOTE", "Upper/Case Note", "lower/case note", "Lower/Case Note",
    "Tri", "a/Tri", "T/a/Tri", "U/Tri",
    "Last", "x", "Eq", "Eq2", "Eq3", "Eq4", "G",
    # part of a path
    "One/Case One", "Cases/One/Case One", "ne/Case One", "Case One",
    "To/Leaf", "Path/To/Leaf", "Leaf", "To/Leaf2", "Leaf2", "Path/To/Leaf2",
    "api/Auth", "Auth", "docs/api/Auth", "webapi/Auth", "pi/Auth",
    # files that are no notes
    "Map One.png", "map one.png", "Map One", "Maps/Map One.png", "Maps/Map One",
    "hgb.pdf", "hgb", "hgb.txt", "HGB.PDF", "ao", "ao.pdf", "laws/ao.pdf",
    "Doc", "Doc.md", "Doc.pdf",
    # awkward characters
    "R&D 100%", "Über Uns", "über uns", unicodedata.normalize("NFD", "Über Uns"),
    "Note v2.1", "Note v2.1.md", "Note v2",
    # nothing by that name
    "Secret", ".hidden/Secret", "no-extension", "Nope", "", " ",
]

SOURCES = [
    "", "index.md", "Folder/x.md", "Sub/x.md", "Sub/Nested/x.md", "A/x.md", "B/x.md", "C/x.md",
    "D/x.md", "D/E/x.md", "F/x.md", "laws/x.md", "journal/x.md", "Briefing/x.md",
]
