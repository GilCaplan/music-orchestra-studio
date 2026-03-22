"""instruments/cello/tunes.py"""

C_MAJOR_SCALE = [
    ('C3',0.5),('D3',0.5),('E3',0.5),('F3',0.5),
    ('G3',0.5),('A3',0.5),('B3',0.5),('C4',1.0),
]

G_MAJOR_SCALE = [
    ('G2',0.5),('A2',0.5),('B2',0.5),('C3',0.5),
    ('D3',0.5),('E3',0.5),('F#3',0.5),('G3',1.0),
]

OPEN_STRING_ARPEGGIOS = [
    ('C2',2.0),('G2',2.0),('D3',2.0),('A3',2.0),
    ('A3',2.0),('D3',2.0),('G2',2.0),('C2',2.0),
]

BACH_CELLO_SUITE_1 = [  # BWV 1007 Prelude, G major
    ('G3',0.25),('B3',0.25),('D4',0.25),('G4',0.25),
    ('B4',0.25),('D4',0.25),('B4',0.25),('D4',0.25),
    ('C4',0.25),('E4',0.25),('G4',0.25),('C5',0.25),
    ('E5',0.25),('G4',0.25),('E5',0.25),('G4',0.25),
    ('B3',0.25),('D4',0.25),('G4',0.25),('B4',0.25),
    ('D5',0.25),('G4',0.25),('D5',0.25),('G4',0.25),
    ('A3',0.25),('D4',0.25),('F#4',0.25),('A4',0.25),
    ('D5',0.25),('F#4',0.25),('D5',0.25),('F#4',0.25),
]

THE_SWAN = [  # Saint-Saëns, C major
    ('E4',3),('D4',1),
    ('C4',2),('B3',1),('A3',1),
    ('G3',3),('F3',1),
    ('E3',4),
    ('G3',2),('C4',2),
    ('E4',3),('D4',1),
    ('C4',4),
]

ELGAR_CELLO_CONCERTO = [  # Opening theme, E minor
    ('E3',2),('G3',2),('A3',1),('G3',1),
    ('B3',3),('A3',1),
    ('G3',2),('F#3',2),('E3',2),('D3',2),
    ('E3',4),
    ('B3',2),('A3',2),('G3',1),('F#3',1),
    ('E3',4),
]

SOMEWHERE_ONLY_WE_KNOW = [  # Pop — Keane, A major
    ('A3',2),('B3',2),('C#4',2),('B3',2),
    ('A3',2),('E4',2),('D4',2),('C#4',2),
    ('B3',2),('A3',2),('B3',4),
    ('D4',2),('C#4',2),('B3',4),
]

LA_CUMPARSITA = [  # Tango — G minor
    ('D4',1),('G3',1),('Bb3',0.5),('A3',0.5),
    ('G3',1),('D3',1),('G3',1),('R',1),
    ('F#4',1),('D4',1),('C4',0.5),('Bb3',0.5),
    ('A3',1),('D3',1),('D4',1),('R',1),
]

CELLO_TUNES = {
    'c_major_scale':          C_MAJOR_SCALE,
    'g_major_scale':          G_MAJOR_SCALE,
    'open_string_arpeggios':  OPEN_STRING_ARPEGGIOS,
    'bach_cello_suite_1':     BACH_CELLO_SUITE_1,
    'the_swan':               THE_SWAN,
    'elgar_cello_concerto':   ELGAR_CELLO_CONCERTO,
    'somewhere_only_we_know': SOMEWHERE_ONLY_WE_KNOW,
    'la_cumparsita':          LA_CUMPARSITA,
}
