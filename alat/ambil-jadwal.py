#!/usr/bin/env python3
"""
Mengambil jadwal pertandingan dan klasemen dari football-data.org, lalu
menuliskannya ke jadwal.json beserta lambang tim ke folder crest/.

Dijalankan GitHub Actions, BUKAN dari peramban pengunjung — dengan begitu
kunci API tersimpan sebagai rahasia repo dan tidak pernah sampai ke publik.

Keluarannya berkas terpisah, sengaja TIDAK menyunting index.html: halaman itu
disalin dari repo aplikasi setiap kali ada perubahan, jadi suntingan otomatis
di sana akan tertimpa tanpa disadari.

Lambang tim ikut diunduh, bukan ditaut ke server football-data.org: halaman
ini sudah menanam font dan fotonya sendiri supaya tidak bergantung pada host
lain saat dibuka, dan lambang tidak perlu jadi pengecualian.

Kalau pengambilan gagal, berkas lama DIBIARKAN apa adanya. Halaman sudah
menyembunyikan pertandingan yang tanggalnya lewat, jadi berkas basi akan
mengosongkan diri sendiri — jauh lebih baik daripada menimpanya dengan
daftar kosong setiap kali API sedang bermasalah.
"""
import datetime
import json
import os
import pathlib
import sys
import urllib.error
import urllib.request

TIM = 81          # FC Barcelona
LIGA = 'PD'       # Primera Division — termasuk paket gratis football-data.org
JUMLAH = 7        # jumlah AKHIR yang ditulis ke jadwal.json
CALON = 10        # kandidat internal sebelum digabung+diurut+dipotong ke JUMLAH
AKAR = pathlib.Path(__file__).resolve().parent.parent
TUJUAN = AKAR / 'jadwal.json'
CREST = AKAR / 'crest'

# --- Sumber kedua: ESPN, mengisi yang TIDAK ADA di paket gratis
# football-data.org — Copa del Rey, Supercopa de España, laga persahabatan.
#
# Sebelumnya TheSportsDB. Kunci umumnya ("3") dimatikan permanen oleh mereka,
# dan karena sumber ini boleh gagal, Copa del Rey hilang dari landing tanpa
# ada yang tahu. Kunci penggantinya hanya memberi SATU laga berikutnya.
#
# Alamat ESPN ini tanpa kunci tetapi juga tidak resmi, jadi tetap best-effort:
# gagal satu kompetisi tidak menjatuhkan yang lain maupun football-data.org.
ESPN_TIM = '83'     # id FC Barcelona di ESPN
ESPN_WAKTU = 10     # detik — pendek: sumber opsional tidak boleh menyandera Action

# LaLiga dan Liga Champions SENGAJA tidak ada: sudah ditangani
# football-data.org dengan data lebih kaya (matchday, TLA resmi).
ESPN_KOMPETISI = {
    'esp.copa_del_rey': 'Copa del Rey',
    'esp.super_cup': 'Supercopa',
    'club.friendly': 'Laga Persahabatan',
    'uefa.super_cup': 'Piala Super Eropa',
    'fifa.cwc': 'Piala Dunia Antarklub',
}
# --- Cadangan: TheSportsDB, HANYA dipanggil kalau ada kompetisi ESPN yang
# gagal. Kunci gratis "123" memberi satu laga Barça berikutnya saja, jadi laga
# piala baru tertangkap saat ia memang laga terdekat.
TSDB_URL = 'https://www.thesportsdb.com/api/v1/json/123/eventsnext.php?id=133739'
TSDB_TIM = '133739'
TSDB_KOMPETISI = {
    'Copa del Rey': 'Copa del Rey',
    'Supercopa de Espana': 'Supercopa',
    'Club Friendlies': 'Laga Persahabatan',
    'UEFA Super Cup': 'Piala Super Eropa',
    'FIFA Club World Cup': 'Piala Dunia Antarklub',
}
# Dimainkan di tempat netral. ESPN tetap menandainya kandang (neutralSite-nya
# salah untuk Supercopa 2027 di Istanbul), padahal Barça tidak main di rumah.
NETRAL = {'Supercopa', 'Piala Super Eropa', 'Piala Dunia Antarklub'}
ESPN_BABAK = {
    'Round of 64': '64 Besar', 'Round of 32': '32 Besar', 'Round of 16': '16 Besar',
    'Quarterfinals': 'Perempat Final', 'Semifinals': 'Semifinal', 'Final': 'Final',
    'Group Stage': 'Fase Grup', 'Third-Place Match': 'Perebutan Tempat Ketiga',
}

# football-data.org menandai pertandingan yang jam mainnya sudah pasti sebagai
# TIMED dan yang belum pasti sebagai SCHEDULED — menyaring salah satunya saja
# membuat hasil kosong padahal datanya ada.
SELESAI = {'FINISHED', 'AWARDED', 'CANCELLED', 'POSTPONED', 'SUSPENDED'}

# Nama resmi di API bukan nama yang dikenal orang. 'Primera Division' itu nama
# administratif; yang tertera di lambang dan disebut suporter adalah LaLiga.
NAMA_KOMPETISI = {
    'Primera Division': 'LaLiga',
    'Primera División': 'LaLiga',
    'UEFA Champions League': 'Champions League',
    'Copa del Rey': 'Copa del Rey',
    'Supercopa de Espana': 'Supercopa',
    'Supercopa de España': 'Supercopa',
}

# Nama babak yang dipakai suporter, bukan konstanta API. Sengaja pendek: label
# ini muncul di baris jadwal yang sempit, di samping jam.
BABAK_TETAP = {
    'PRELIMINARY': 'Kualifikasi', 'QUALIFICATION': 'Kualifikasi',
    'PLAYOFFS': 'Playoff', 'PLAY_OFF_ROUND': 'Playoff', 'PLAYOFF_ROUND_1': 'Playoff',
    'LAST_32': '32 Besar', 'ROUND_OF_32': '32 Besar',
    'LAST_16': '16 Besar', 'ROUND_OF_16': '16 Besar',
    'QUARTER_FINALS': 'Perempat Final', 'SEMI_FINALS': 'Semifinal',
    'THIRD_PLACE': 'Perebutan Tempat Ketiga', 'FINAL': 'Final',
}


def minta(url: str, kunci: str) -> dict:
    req = urllib.request.Request(url, headers={'X-Auth-Token': kunci})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def simpan_lambang(url: str, ident, awalan: str = '') -> str:
    """Unduh satu lambang kalau belum ada. Mengembalikan path relatifnya."""
    if not url or not ident:
        return ''
    ident = '%s%s' % (awalan, ident)
    ext = '.svg' if url.lower().endswith('.svg') else '.png'
    nama = '%s%s' % (ident, ext)
    berkas = CREST / nama
    if berkas.exists():                       # lambang klub praktis tak berubah
        return 'crest/' + nama
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            isi = r.read()
        if not isi:
            return ''
        CREST.mkdir(exist_ok=True)
        berkas.write_bytes(isi)
        print('  lambang baru: %s (%d B)' % (nama, len(isi)))
        return 'crest/' + nama
    except Exception as e:                    # lambang gagal bukan alasan gagal total
        print('  lambang %s gagal: %s' % (ident, e))
        return ''


def babak_dari(m: dict) -> str:
    """Label babak yang siap dicetak: 'Jornada 3', 'Grup C', 'Perempat Final'.

    Dirakit di sini, bukan di halaman, supaya aturan penamaan hidup di satu
    tempat bersama NAMA_KOMPETISI — dan supaya nama babak kompetisi gugur tidak
    perlu ditebak dari nomor pekan yang memang tidak ada di sana.
    """
    tahap = (m.get('stage') or '').upper()
    pekan = m.get('matchday')
    if tahap in ('', 'REGULAR_SEASON'):
        return 'Jornada %s' % pekan if pekan else ''
    if tahap == 'LEAGUE_STAGE':                    # format Liga Champions baru
        return 'Fase Liga %s' % pekan if pekan else 'Fase Liga'
    if tahap == 'GROUP_STAGE':
        grup = (m.get('group') or '').replace('GROUP_', '').strip()
        return ('Grup %s' % grup) if grup else 'Fase Grup'
    if tahap in BABAK_TETAP:
        return BABAK_TETAP[tahap]
    if tahap.startswith('ROUND_'):                 # Copa del Rey: ROUND_1..ROUND_5
        return 'Babak ' + tahap.rsplit('_', 1)[-1]
    return tahap.replace('_', ' ').title()


def sisi_tim(tim: dict) -> dict:
    """Satu tim seperti yang dipakai kartu jadwal: nama, singkatan, lambang.

    `tla` ikut disertakan supaya halaman punya pilihan untuk nama yang terlalu
    panjang bagi kartu sempit di ponsel ("Real Valladolid" -> "VLL"). Singkatan
    ini datang dari football-data.org, bukan karangan sendiri — jadi yang tampil
    adalah singkatan resmi yang memang dipakai orang.
    """
    return {
        'nama': tim.get('shortName') or tim.get('name') or '?',
        'tla': tim.get('tla') or '',
        'crest': simpan_lambang(tim.get('crest'), tim.get('id')),
    }


STADION = {}   # kode kompetisi -> {id tim: stadion kandang}; sekali per kompetisi


def stadion_kandang(kunci: str, kode) -> dict:
    """id tim -> stadion kandangnya, untuk satu kompetisi (satu panggilan API).

    Paket gratis football-data.org sering tidak mengirim `venue` per laga,
    padahal daftar tim kompetisinya memuat stadion masing-masing. Gagal di
    sini tidak boleh menjatuhkan jadwal: hasilnya cuma tanpa nama stadion.
    """
    if kode not in STADION:
        try:
            tim = minta('https://api.football-data.org/v4/competitions/%s/teams' % kode, kunci).get('teams', [])
            STADION[kode] = {t.get('id'): (t.get('venue') or '') for t in tim}
        except Exception as err:
            print('  stadion %s tidak terambil: %s' % (kode, err))
            STADION[kode] = {}
    return STADION[kode]


def ambil_jadwal(kunci: str) -> list:
    hari_ini = datetime.date.today()
    data = minta('https://api.football-data.org/v4/teams/%d/matches'
                 '?dateFrom=%s&dateTo=%s'
                 % (TIM, hari_ini, hari_ini + datetime.timedelta(days=90)), kunci)
    semua = data.get('matches', [])
    print('Jadwal: API mengembalikan %d pertandingan dalam 90 hari.' % len(semua))
    if semua:
        ragam = {}
        for m in semua:
            ragam[m.get('status')] = ragam.get(m.get('status'), 0) + 1
        print('  status yang ada: %s' % ragam)

    keluar = []
    for m in sorted(semua, key=lambda x: x.get('utcDate') or ''):
        if m.get('status') in SELESAI:
            continue
        if len(keluar) >= CALON:   # dipotong ke JUMLAH setelah digabung dgn ESPN
            break
        rumah = m.get('homeTeam') or {}
        tamu = m.get('awayTeam') or {}
        komp = m.get('competition') or {}
        kandang = (rumah.get('id') == TIM)
        lawan = tamu if kandang else rumah
        keluar.append({
            'utc': m.get('utcDate'),
            # SCHEDULED = tanggalnya ada, jamnya belum ditetapkan (dikirim 00:00).
            'jam_pasti': m.get('status') != 'SCHEDULED',
            # Kedua tim disimpan utuh dan berurutan, bukan cuma "lawan":
            # tata letaknya menampilkan tuan rumah di kiri dan tamu di kanan,
            # dan urutan itu tidak bisa dipulihkan dari satu nama saja.
            'home': sisi_tim(rumah),
            'away': sisi_tim(tamu),
            'kandang': kandang,
            'lawan': lawan.get('shortName') or lawan.get('name') or '?',
            'matchday': m.get('matchday'),
            'babak': babak_dari(m),
            # Kadang tidak dikirim paket gratis: diisi stadion kandang tuan
            # rumah. Tetap kosong pun aman — halaman memindah Home/Away ke tengah.
            'venue': m.get('venue') or stadion_kandang(kunci, komp.get('code')).get(rumah.get('id'), ''),
            'kompetisi': NAMA_KOMPETISI.get(komp.get('name') or '', komp.get('name') or ''),
            'liga_lambang': simpan_lambang(komp.get('emblem'), komp.get('code') or komp.get('id'), 'liga-'),
        })
    return keluar


def ambil_jadwal_espn() -> list:
    """Laga di luar LaLiga/UCL. Kegagalan apa pun hanya mengosongkan
    kompetisi itu, tidak pernah exception yang menjatuhkan football-data."""
    keluar, gagal = [], False
    for slug, nama in ESPN_KOMPETISI.items():
        try:
            url = ('https://site.api.espn.com/apis/site/v2/sports/soccer/%s'
                   '/teams/%s/schedule?fixture=true' % (slug, ESPN_TIM))
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req, timeout=ESPN_WAKTU) as r:
                acara = json.load(r).get('events') or []
            print('ESPN %s: %d laga.' % (nama, len(acara)))
            keluar += [laga_espn(a, nama) for a in acara if a.get('date')]
        except Exception as e:
            gagal = True
            print('::warning::ESPN %s gagal (%s). Memakai cadangan.' % (nama, e))
    # Laga yang sama dari dua sumber disaring main() lewat tanggalnya.
    return keluar + (ambil_jadwal_tsdb() if gagal else [])


def ambil_jadwal_tsdb() -> list:
    try:
        with urllib.request.urlopen(TSDB_URL, timeout=ESPN_WAKTU) as r:
            acara = json.load(r).get('events') or []
        keluar = [laga_tsdb(a) for a in acara
                  if a.get('strLeague') in TSDB_KOMPETISI and a.get('strTimestamp')]
        print('TheSportsDB (cadangan): %d laga piala.' % len(keluar))
        return keluar
    except Exception as e:
        print('::warning::TheSportsDB gagal juga (%s).' % e)
        return []


def laga_tsdb(a: dict) -> dict:
    def sisi(r):
        if str(a.get('id%sTeam' % r)) == TSDB_TIM:
            return {'nama': 'Barça', 'tla': 'FCB', 'crest': 'crest/%d.png' % TIM}
        return {'nama': a.get('str%sTeam' % r) or '?', 'tla': '',
                'crest': simpan_lambang(a.get('str%sTeamBadge' % r), a.get('id%sTeam' % r), 'tsdb')}
    nama = TSDB_KOMPETISI[a['strLeague']]
    return {
        'utc': a['strTimestamp'].rstrip('Z').replace(' ', 'T') + 'Z',
        'jam_pasti': (a.get('strTime') or '00:00:00')[:5] != '00:00',
        'home': sisi('Home'),
        'away': sisi('Away'),
        'kandang': str(a.get('idHomeTeam')) == TSDB_TIM and nama not in NETRAL,
        'matchday': None,
        'babak': '',
        'venue': a.get('strVenue') or '',
        'kompetisi': nama,
        'liga_lambang': simpan_lambang(a.get('strLeagueBadge'), a.get('idLeague'), 'tsdb-liga-'),
    }


def laga_espn(acr: dict, nama: str) -> dict:
    laga = acr['competitions'][0]
    tim = {t['homeAway']: t['team'] for t in laga['competitors']}

    def sisi(t):
        if str(t.get('id')) == ESPN_TIM:   # sama persis dengan football-data.org
            return {'nama': 'Barça', 'tla': 'FCB', 'crest': 'crest/%d.png' % TIM}
        logo = 'https://a.espncdn.com/combiner/i?img=/i/teamlogos/soccer/500/%s.png&w=200&h=200' % t['id']
        return {
            'nama': t.get('shortDisplayName') or t.get('displayName') or '?',
            'tla': t.get('abbreviation') or '',
            'crest': simpan_lambang(logo, t['id'], 'espn-'),
        }

    babak = (acr.get('seasonType') or {}).get('name') or ''
    liga = (acr.get('league') or {}).get('alternateId')
    return {
        'utc': acr['date'].replace('Z', ':00Z') if acr['date'].count(':') == 1 else acr['date'],
        'jam_pasti': acr.get('timeValid') is not False,
        'home': sisi(tim['home']),
        'away': sisi(tim['away']),
        'kandang': str(tim['home'].get('id')) == ESPN_TIM and nama not in NETRAL,
        'matchday': None,
        'babak': ESPN_BABAK.get(babak, ''),
        'venue': (laga.get('venue') or {}).get('fullName') or '',
        'kompetisi': nama,
        'liga_lambang': simpan_lambang(
            liga and 'https://a.espncdn.com/combiner/i?img=/i/leaguelogos/soccer/500/%s.png&w=200&h=200' % liga,
            liga, 'espn-liga-'),
    }


def musim_dari(tanggal_iso: str) -> int:
    """Tahun awal musim untuk satu tanggal. Musim Eropa mulai Juli/Agustus,
    jadi laga Januari 2027 masih milik musim 2026."""
    t = datetime.date.fromisoformat(tanggal_iso[:10])
    return t.year if t.month >= 7 else t.year - 1


def ambil_klasemen(kunci: str, musim: int, liga: str = LIGA) -> list:
    # Liga Champions (CL) format baru = satu tabel fase liga 36 tim, bentuk
    # responsnya sama dengan LaLiga, jadi pengurai yang sama dipakai ulang.
    # Musimnya DIMINTA secara tegas, tidak dibiarkan menjadi default. Tanpa
    # parameter ini, menjelang musim baru endpoint tetap mengembalikan tabel
    # AKHIR musim lalu — lengkap 38 pertandingan dan juaranya — sehingga
    # halaman mengumumkan Barca juara 94 poin padahal musimnya belum dimulai.
    # Percobaan sebelumnya menyaring lewat season.endDate dan gagal, karena
    # isi lapangan itu ternyata tidak seperti dugaan. Meminta musim yang sama
    # dengan jadwalnya tidak bergantung pada tafsiran apa pun.
    data = minta('https://api.football-data.org/v4/competitions/%s/standings'
                 '?season=%d' % (liga, musim), kunci)
    m = data.get('season') or {}
    print('Klasemen %s: musim diminta %d, dilaporkan %s..%s, matchday %s'
          % (liga, musim, m.get('startDate'), m.get('endDate'), m.get('currentMatchday')))

    blok = None
    for s in data.get('standings', []):
        if s.get('type') == 'TOTAL':
            blok = s
            break
    baris = (blok or {}).get('table', [])
    print('Klasemen: %d tim.' % len(baris))
    if baris and not any((b.get('playedGames') or 0) > 0 for b in baris):
        print('Klasemen dilewati: belum ada pertandingan dimainkan.')
        return []

    keluar = []
    for b in baris:
        tim = b.get('team') or {}
        keluar.append({
            'pos': b.get('position'),
            'tim': tim.get('shortName') or tim.get('name') or '?',
            'crest': simpan_lambang(tim.get('crest'), tim.get('id')),
            'main': b.get('playedGames'),
            'menang': b.get('won'),
            'seri': b.get('draw'),
            'kalah': b.get('lost'),
            'gm': b.get('goalsFor'),
            'gk': b.get('goalsAgainst'),
            'sg': b.get('goalDifference'),
            'poin': b.get('points'),
            'kami': tim.get('id') == TIM,
        })
    return keluar


def uji_babak() -> None:
    """`python3 alat/ambil-jadwal.py --uji` — tidak menyentuh jaringan."""
    kasus = [
        ({'stage': 'REGULAR_SEASON', 'matchday': 3}, 'Jornada 3'),
        ({'stage': None, 'matchday': 7}, 'Jornada 7'),
        ({'stage': 'REGULAR_SEASON', 'matchday': None}, ''),
        ({'stage': 'LEAGUE_STAGE', 'matchday': 1}, 'Fase Liga 1'),
        ({'stage': 'GROUP_STAGE', 'group': 'GROUP_C', 'matchday': 2}, 'Grup C'),
        ({'stage': 'GROUP_STAGE', 'matchday': 2}, 'Fase Grup'),
        ({'stage': 'LAST_16'}, '16 Besar'),
        ({'stage': 'QUARTER_FINALS'}, 'Perempat Final'),
        ({'stage': 'FINAL'}, 'Final'),
        ({'stage': 'ROUND_3'}, 'Babak 3'),
        ({'stage': 'SOMETHING_NEW'}, 'Something New'),
    ]
    for masuk, harap in kasus:
        keluar = babak_dari(masuk)
        assert keluar == harap, '%r -> %r, seharusnya %r' % (masuk, keluar, harap)
    print('uji babak: %d kasus lolos.' % len(kasus))


def uji_stadion() -> None:
    """Isian stadion: dari laga bila ada, kalau tidak dari tim tuan rumah. Tanpa jaringan."""
    global minta
    asli, panggil = minta, []
    def palsu(url, kunci):
        panggil.append(url)
        if 'competitions/PD/teams' in url:
            return {'teams': [{'id': 84, 'venue': 'Estadio La Rosaleda'}, {'id': 81, 'venue': 'Spotify Camp Nou'}]}
        raise urllib.error.URLError('mati')
    minta = palsu
    try:
        STADION.clear()
        assert stadion_kandang('k', 'PD').get(84) == 'Estadio La Rosaleda'
        assert stadion_kandang('k', 'PD').get(81) == 'Spotify Camp Nou'
        assert len(panggil) == 1, 'satu kompetisi cukup satu panggilan'
        assert stadion_kandang('k', 'CL') == {}, 'gagal = kosong, bukan exception'
        assert stadion_kandang('k', 'CL') == {} and len(panggil) == 2, 'gagal pun tidak diulang'
    finally:
        minta = asli
        STADION.clear()
    print('uji stadion: lolos.')


def uji_espn() -> None:
    """Bentuk laga ESPN: nama Barça seragam, babak diterjemahkan, netral bukan kandang."""
    global simpan_lambang
    asli = simpan_lambang
    simpan_lambang = lambda url, ident, awalan='': 'crest/%s%s.png' % (awalan, ident) if ident else ''
    tim = lambda i, n, s, r: {'homeAway': r, 'team': {'id': i, 'displayName': n, 'abbreviation': s}}
    acr = {'date': '2027-02-02T19:00Z', 'timeValid': False, 'seasonType': {'name': 'Semifinals'},
           'league': {'alternateId': '431'},
           'competitions': [{'competitors': [tim('83', 'Barcelona', 'BAR', 'home'), tim('1068', 'Atlético Madrid', 'ATM', 'away')]}]}
    try:
        p = laga_espn(acr, 'Supercopa')
        assert p['home'] == {'nama': 'Barça', 'tla': 'FCB', 'crest': 'crest/81.png'}
        assert (p['kandang'], p['jam_pasti'], p['babak'], p['venue']) == (False, False, 'Semifinal', '')
        assert p['utc'] == '2027-02-02T19:00:00Z' and p['away']['tla'] == 'ATM'
        assert laga_espn(acr, 'Copa del Rey')['kandang'] is True
    finally:
        simpan_lambang = asli
    print('uji ESPN: lolos.')


def tabel_lama(teks: str, kunci_json: str) -> list:
    try:
        return json.loads(teks).get(kunci_json) or []
    except ValueError:
        return []


def uji_tabel_lama() -> None:
    assert tabel_lama('{"klasemen_ucl": [{"pos": 1}]}', 'klasemen_ucl') == [{'pos': 1}]
    assert tabel_lama('{}', 'klasemen_ucl') == [] and tabel_lama('', 'klasemen') == []
    print('uji tabel lama: lolos.')


def main() -> None:
    kunci = os.environ.get('FOOTBALL_DATA_KEY', '').strip()
    if not kunci:
        sys.exit('FOOTBALL_DATA_KEY tidak diatur.')

    try:
        dari_fd = ambil_jadwal(kunci)
    except urllib.error.HTTPError as e:
        # Peringatan GitHub, bukan sekadar cetakan: kegagalan yang cuma
        # tercetak di log terlalu mudah luput karena langkahnya tetap hijau.
        print('::warning::Jadwal ditolak: HTTP %s %s' % (e.code, e.reason))
        return
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        print('::warning::Jadwal gagal diambil (%s). Berkas lama dibiarkan.' % e)
        return

    # ESPN murni tambahan: gagal pun football-data.org tetap terbit.
    dari_espn = ambil_jadwal_espn()

    # Digabung lalu diurut ulang berdasarkan tanggal — hero harus menampilkan
    # laga paling dekat LINTAS SEMUA KOMPETISI, bukan cuma LaLiga/UCL.
    # Dedup HANYA berdasarkan tanggal kalender (UTC): Barça tidak pernah main
    # dua kali di hari yang sama, jadi ini aman dan tidak bergantung pada
    # kecocokan nama tim yang bisa berbeda ejaan antar API. football-data.org
    # diproses lebih dulu supaya jika bentrok, datanya yang lebih kaya
    # (matchday, TLA resmi) yang dipertahankan.
    tanggal_terpakai = set()
    pertandingan = []
    for p in dari_fd + dari_espn:
        tgl = (p.get('utc') or '')[:10]
        if not tgl or tgl in tanggal_terpakai:
            if tgl:
                print('  dilewati (bentrok tanggal %s): %s' % (tgl, p.get('kompetisi')))
            continue
        tanggal_terpakai.add(tgl)
        pertandingan.append(p)
    pertandingan.sort(key=lambda x: x['utc'])
    pertandingan = pertandingan[:JUMLAH]

    if not pertandingan:
        print('::warning::Tidak ada pertandingan mendatang. Berkas lama dibiarkan.')
        return
    print('Gabungan: %d dari football-data, %d dari ESPN, %d setelah dedup+potong.'
          % (len(dari_fd), len(dari_espn), len(pertandingan)))

    # Klasemen boleh gagal sendiri tanpa menjatuhkan jadwal: kompetisi bisa
    # sedang jeda, atau paketnya tidak mencakup liga ini.
    musim = musim_dari(pertandingan[0]['utc'])
    isi = {'pertandingan': pertandingan}
    lama = TUJUAN.read_text() if TUJUAN.exists() else ''
    for kode, kunci_json in ((LIGA, 'klasemen'), ('CL', 'klasemen_ucl')):
        try:
            tabel = ambil_klasemen(kunci, musim, kode)
        except Exception as e:
            print('::warning::Klasemen %s gagal diambil (%s). Tabel terakhir dipertahankan.' % (kode, e))
            # Satu gangguan sesaat di sumbernya (HTTP 500, 2026-12-29) pernah
            # menghapus tabel UCL beserta tabnya dari situs.
            tabel = tabel_lama(lama, kunci_json)
        if tabel:
            isi[kunci_json] = tabel

    baru = json.dumps(isi, ensure_ascii=False, indent=2) + '\n'
    if baru == lama:
        print('Tidak ada perubahan.')
        return

    TUJUAN.write_text(baru)
    print('Diperbarui: %d pertandingan, klasemen LaLiga %d baris, UCL %d baris.'
          % (len(pertandingan), len(isi.get('klasemen', [])), len(isi.get('klasemen_ucl', []))))


if __name__ == '__main__':
    if '--uji' in sys.argv:
        uji_babak()
        uji_stadion()
        uji_espn()
        uji_tabel_lama()
    else:
        main()
