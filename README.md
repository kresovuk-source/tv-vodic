# Moj EPG

Jedan TV vodič (XMLTV) za hrvatske, srpske, bosanske, slovenske, crnogorske, makedonske, njemačke, austrijske, britanske, američke i ruske kanale (oko 6000).

- `build_epg.py` skida javne vodiče (iptv-epg.org, epgshare01.online), spaja ih, ispravlja vremenske pomake i popunjava rupe.
- Hrvatski kanali imaju prednost: njemački RTLZWEI ne spaja se s RTL-om 2, strani raspored istoimenog kanala se izbacuje, a `DRUGA_IMENA` i `IZ_DRUGIH` dodaju nazive i kanale kojih u hrvatskim izvorima nema.
- `kanali.json` su nazivi kanala s playliste za točno spajanje (bez adresa streamova).
- GitHub Actions slaže vodič triput dnevno i stavlja ga na granu `epg`.
- Za gledanje snimljenog vodič ide i unatrag: naši kanali i oni s playliste do 3 dana, ostali 30 sati. Izvori daju 16 do 40 sati, a starije emisije prenose se iz prethodnog vodiča.

Link za TiviMate: `https://raw.githubusercontent.com/kresovuk-source/tv-vodic/epg/epg.xml.gz`

Što kad izvor zakaže:

- prerezana ili pokvarena datoteka ne ruši vodič, uzima se ono što se dalo pročitati;
- kanal kojeg nema ni u jednom svježem izvoru ostaje iz prethodnog vodiča dok mu program ne istekne (najviše 4 dana);
- ostane li manje od 700 svježih kanala, stari vodič ostaje na mjestu.

Što je bilo nedostupno piše u `izvjestaj.txt` na grani `epg`.
