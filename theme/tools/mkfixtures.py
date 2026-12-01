#!/usr/bin/env python3
"""Write the test music library the simulator screenshots are taken with:
tagged FLAC files under Music/ and three playlists under Playlists/.

The files hold 48 seconds of digital silence, encoded here without any
external tool, so the library is a few hundred kilobytes and contains no
recordings. Only the names and tags matter to the screenshots.

usage: mkfixtures.py [simdisk-dir]   (default: src/rockbox/build-sim/simdisk)
Afterwards build the music database once:  simshot.sh theme/tools/dbinit.txt -"""
import hashlib, os, struct, sys

RATE, CHANNELS, BITS, BLOCK = 44100, 2, 16, 4096
SAMPLES = 2156669                      # 0:48

# (artist, album, genre, has disc number, titles)
ALBUMS = [
    ('George Michael', 'Symphonica', 'Pop', False, [
        'Through', 'My Baby Just Cares For Me', 'A Different Corner', 'Praying For Time',
        'Let Her Down Easy', 'The First Time Ever I Saw Your Face', 'Feeling Good',
        'John And Elvis Are Dead', 'Roxanne', 'One More Try', 'Going To A Town',
        'Cowboys And Angels', 'Idol', 'Brother Can You Spare A Dime', 'You Have Been Loved',
        'Wild Is The Wind', "You've Changed"]),
    ('Guy J', 'High - Pathos', 'Electronic', True, [
        'High (Original Mix)', 'High (Marc Marzenit Remix)', 'Pathos (Original Mix)',
        'Pathos (Luis Junior Remix)']),
    ('Kasabian', "The Alchemist's Euphoria", 'Rock', True, [
        'Alchemist', 'Scriptvre', 'Rocket Fuel', 'Strictly Old School', 'Alygatyr', 'æ space']),
    ('Michael Jackson', 'Bad', 'Pop', True, [
        'Bad', 'The Way You Make Me Feel', 'Speed Demon', 'Liberian Girl']),
    ('Michael Jackson', 'Thriller', 'Pop', False, [
        "Wanna Be Startin' Somethin'", 'Baby Be Mine', 'The Girl Is Mine', 'Thriller', 'Beat It',
        'Billie Jean', 'Human Nature', 'P.Y.T. (Pretty Young Thing)', 'The Lady In My Life']),
    ('Гражданская оборона', 'Легенды русского рока', 'Rock', False, [
        'Мышеловка', 'Всё идёт по плану', 'Моя оборона']),
]
UNTAGGED = ['Loose/Field Recording 3.flac']      # shows up under "Unknown"

# playlist name -> (album, first track, last track) runs
PLAYLISTS = {
    'Favourites': [('Symphonica', 4, 15)],
    'Road Trip': [('High - Pathos', 4, 4), ("The Alchemist's Euphoria", 1, 6), ('Bad', 1, 3)],
    'Вечер': [('Thriller', 6, 9), ('Легенды русского рока', 1, 2)],
}


def crc(data, bits, poly):
    """FLAC's CRC-8 (poly 0x07) and CRC-16 (poly 0x8005), both starting at 0."""
    top, mask, c = 1 << (bits - 1), (1 << bits) - 1, 0
    for b in data:
        c ^= b << (bits - 8)
        for _ in range(8):
            c = ((c << 1) ^ poly if c & top else c << 1) & mask
    return c


def frame_number(n):
    """FLAC stores the frame number in UTF-8's variable-length form."""
    if n < 0x80:
        return bytes([n])
    out = []
    while n >= 0x40 >> len(out):
        out.insert(0, 0x80 | (n & 0x3F))
        n >>= 6
    return bytes([((0xFF00 >> (len(out) + 1)) & 0xFF) | n] + out)


def frame(n, size):
    """One frame of silence: a 'constant' subframe of value 0 per channel."""
    full = size == BLOCK
    head = bytes([0xFF, 0xF8, (0xC if full else 0x7) << 4 | 0x9, (CHANNELS - 1) << 4 | 0x8])
    head += frame_number(n) + (b'' if full else struct.pack('>H', size - 1))
    body = head + bytes([crc(head, 8, 0x07)]) + b'\x00\x00\x00' * CHANNELS
    return body + struct.pack('>H', crc(body, 16, 0x8005))


def block(kind, data, last=False):
    return bytes([kind | (0x80 if last else 0)]) + len(data).to_bytes(3, 'big') + data


def silent_audio():
    frames = [frame(i, min(BLOCK, SAMPLES - i * BLOCK)) for i in range(-(-SAMPLES // BLOCK))]
    md5 = hashlib.md5(bytes(SAMPLES * CHANNELS * BITS // 8)).digest()
    sizes = [len(f) for f in frames]
    info = struct.pack('>HH', BLOCK, BLOCK) + min(sizes).to_bytes(3, 'big') + max(sizes).to_bytes(3, 'big')
    info += (RATE << 44 | (CHANNELS - 1) << 41 | (BITS - 1) << 36 | SAMPLES).to_bytes(8, 'big') + md5
    return block(0, info), b''.join(frames)


def flac(streaminfo, audio, tags):
    vendor = b'podmod'
    comment = struct.pack('<I', len(vendor)) + vendor + struct.pack('<I', len(tags))
    for t in tags:
        comment += struct.pack('<I', len(t.encode())) + t.encode()
    return b'fLaC' + streaminfo + block(4, comment, last=True) + audio


def main():
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(root, 'src/rockbox/build-sim/simdisk')
    if not os.path.isdir(out):
        sys.exit('%s does not exist: build the simulator first (tools/build-simulator.sh)' % out)
    streaminfo, audio = silent_audio()
    files, paths = {}, {}
    for artist, album, genre, disc, titles in ALBUMS:
        for n, title in enumerate(titles, 1):
            tags = ['ARTIST=' + artist, 'ALBUM=' + album, 'GENRE=' + genre, 'TITLE=' + title,
                    'TRACKNUMBER=%d' % n, 'DATE=2014'] + (['DISCNUMBER=1'] if disc else [])
            path = 'Music/%s/%s/%02d %s.flac' % (artist, album, n, title)
            files[path] = flac(streaminfo, audio, tags)
            paths[album, n] = path
    for path in UNTAGGED:
        files['Music/' + path] = flac(streaminfo, audio, [])
    for name, runs in PLAYLISTS.items():
        lines = ['/' + paths[album, n] for album, first, last in runs for n in range(first, last + 1)]
        files['Playlists/%s.m3u8' % name] = ''.join(l + '\n' for l in lines).encode()
    for path, data in files.items():
        full = os.path.join(out, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, 'wb') as f:
            f.write(data)
    print('%d files, %d KB, in %s' % (len(files), sum(map(len, files.values())) // 1024, os.path.normpath(out)))


if __name__ == '__main__':
    main()
