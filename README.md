# Moj EPG

Jedan TV vodič (XMLTV) za hrvatske, srpske, bosanske, slovenske, crnogorske, makedonske, njemačke i austrijske kanale.

- `build_epg.py` skida javne vodiče (iptv-epg.org, epgshare01.online), spaja ih, ispravlja vremenske pomake i popunjava rupe.
- Hrvatski kanali imaju prednost: njemački RTLZWEI ne spaja se s RTL-om 2, strani raspored istoimenog kanala se izbacuje, a `DRUGA_IMENA` i `IZ_DRUGIH` dodaju nazive i kanale kojih u hrvatskim izvorima nema.
- `kanali.json` su nazivi kanala s playliste za točno spajanje (bez adresa streamova).
- GitHub Actions slaže vodič triput dnevno i stavlja ga na granu `epg`.

Link za TiviMate: `https://raw.githubusercontent.com/kresovuk-source/tv-vodic/epg/epg.xml.gz`

Ako izvori zakažu i ostane manje od 700 kanala, stari vodič ostaje na mjestu.
