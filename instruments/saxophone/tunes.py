"""instruments/saxophone/tunes.py"""

BB_MAJOR_SCALE = [
    ('Bb3',0.5),('C4',0.5),('D4',0.5),('Eb4',0.5),
    ('F4',0.5),('G4',0.5),('A4',0.5),('Bb4',1.0),
]

PENTATONIC_SCALE = [
    ('Bb3',0.5),('C4',0.5),('D4',0.5),('F4',0.5),
    ('G4',0.5),('Bb4',0.5),('C5',1.0),
]

BLUES_SCALE = [
    ('Bb3',0.5),('Db4',0.5),('Eb4',0.5),('E4',0.5),
    ('F4',0.5),('Ab4',0.5),('Bb4',1.0),
    ('Ab4',0.5),('F4',0.5),('E4',0.5),('Eb4',0.5),
    ('Db4',0.5),('Bb3',1.0),
]

RHAPSODY_IN_BLUE = [  # Gershwin opening clarinet/sax glide — simplified
    ('Bb3',0.5),('C4',0.25),('D4',0.25),
    ('Eb4',0.5),('F4',0.5),('G4',0.5),
    ('A4',0.5),('Bb4',0.25),('C5',0.25),
    ('D5',0.5),('Eb5',0.5),
    ('F5',2),('R',0.5),
    ('Eb5',0.5),('D5',0.5),('C5',0.5),
    ('Bb4',4),
]

GYMNOPEDIE_NO1 = [  # Satie, Bb major, slow 3/4
    ('D5',3),('B4',3),('A4',3),
    ('G4',3),('E4',3),('F#4',3),
    ('G4',3),('A4',3),('B4',3),
    ('D5',6),
]

TAKE_FIVE = [  # Dave Brubeck, 5/4 in Eb minor
    ('Eb5',1),('Db5',1),('Cb5',1),('Bb4',1),('Gb4',1),
    ('Eb4',3),('R',2),
    ('Eb5',1),('Db5',1),('Cb5',1),('Bb4',1),('Gb4',1),
    ('Bb4',5),
]

CARELESS_WHISPER = [  # George Michael, D minor
    ('A4',1),('G4',1),('F4',2),
    ('E4',1),('F4',1),('G4',1),('A4',1),
    ('Bb4',2),('A4',1),('G4',1),
    ('F4',4),
    ('A4',1),('G4',1),('E4',2),
    ('D4',1),('E4',1),('F4',1),('G4',1),
    ('A4',2),('G4',1),('F4',1),
    ('E4',4),
]

BLUE_MONK = [  # Thelonious Monk, Bb blues
    ('Bb4',1),('Bb4',1),('Bb4',0.5),('B4',0.5),('Bb4',1),
    ('R',1),('F4',0.5),('G4',0.5),('Bb4',1),('R',1),
    ('Bb4',1),('Bb4',1),('Bb4',0.5),('B4',0.5),('Bb4',1),
    ('R',1),('Bb4',0.5),('Ab4',0.5),('Gb4',1),('R',1),
    ('Eb5',1),('D5',1),('C5',0.5),('Bb4',0.5),
]

SAXOPHONE_TUNES = {
    'bb_major_scale':   BB_MAJOR_SCALE,
    'pentatonic_scale': PENTATONIC_SCALE,
    'blues_scale':      BLUES_SCALE,
    'rhapsody_in_blue': RHAPSODY_IN_BLUE,
    'gymnopedie_no1':   GYMNOPEDIE_NO1,
    'take_five':        TAKE_FIVE,
    'careless_whisper': CARELESS_WHISPER,
    'blue_monk':        BLUE_MONK,
}
