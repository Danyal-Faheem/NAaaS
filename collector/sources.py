"""The Sources that the collector reads, and how.

use: what its Articles may be used for
  'app_and_eval_only'         the portal and tests. They never train a model
  'app_eval_and_local_train'  training of a model for local use as well

abroad: True for a publisher outside Pakistan. Allowed for Pashto, Punjabi and Balochi only, and only its Articles
  that name a place in Pakistan are kept (gates.py)

min_gap: least seconds between requests, when 2 (polls) and 5 (archive) are too fast for the Source
shared_limit: Sources with the same name seem to sit behind one server: a 429 at one pauses them all.
  'urdupoint': two Sources on one host, whose requests polite.py also spaces together
  'recorder' (the Business Recorder group): on 2026-12-28 two of the four answered 429 on their 16th request
  at 2-second spacing, seconds apart

Poll routes (every 30 min; new items only):
  ('rss', path, opts)                 RSS 2.0; opts: only=<link substring>
  ('sitemap_news', path)              Google News style sitemap (news:publication_date)
  ('sitemap_urlset', path, opts)      plain urlset with lastmod; opts: only=<loc substring>
  ('index_children', index, regex, k, order)   newest k children of a sitemap index
                                      order: number_asc | number_desc | lastmod_desc
  ('nation_daily_latest', index)      The Nation's per-day sitemaps for the last two days
  ('wp_latest', per_page)             WordPress REST posts, newest first
  ('listing', path, item_re)          a listing page's Article links; no links at all is an error

Archive routes (back-fill, newest first, slower):
  ('children', index, regex, order[, max])  children of a sitemap index, newest first (same order
                                      values); max keeps only the newest ones
  ('nation_daily', index)             The Nation's per-day sitemaps back to the window start
  ('wp_pages', per_page)              WordPress REST posts paged back to the window start
  ('listing', item_re, [paths])       listing pages, one unit each; item_re must give each link's date
  ('dated', first_day, item_re, [paths with {day}])
                                      one listing page per day, from today back to first_day
  ('form', first_day, last_day, item_re, path, [fields with {day}])
                                      a search form the site offers its readers, sent once per day and set of
                                      fields, at least 30 s apart
  None                                no robots-allowed archive route found

Dates for candidates: publication_date, then the URL path date, then lastmod.

item_re is a regex over the page's HTML with a group `url` and, where the page prints one beside each
link, a group `day` (routes.listing_day knows the forms). A listing day orders the back-fill. The publication
time is read from the Article page; the listing day stands in only when that page gives no date.
"""

NEVER_TRAINS = 'app_and_eval_only'
MAY_TRAIN = 'app_eval_and_local_train'

# Listing page items
AAJ_ITEM = r"href='(?P<url>https://www\.aaj\.tv/news/\d+[^']*)'\s+class='story__link"
AAJ_SECTIONS = ('pakistan', 'world', 'sports', 'business-economy', 'health', 'trending', 'crime', 'technology')
GEO_LINK = r'<a\s+class="open-section"\s+href="(?P<url>https://www\.geo\.tv/latest/\d+[^"]*)"'
GEO_DAY = r'(?:(?!class="open-section").)*?<span class="date"\s*>(?P<day>[A-Z][a-z]{2} \d{1,2}, \d{4})</span>'
GEO_ITEM = GEO_LINK + GEO_DAY
GEO_POLL = GEO_LINK + f'(?:{GEO_DAY})?'  # a poll takes every link, dated or not
GEO_SECTIONS = ('pakistan', 'world', 'sports', 'business', 'health', 'sci-tech', 'entertainment')
NEWS_LINK = r'href="(?P<url>https://www\.thenews\.com\.pk/latest/\d+-[^"]+)"'
NEWS_ITEM = (r'href="(?P<url>https://www\.thenews\.com\.pk/latest/(?P<id>\d+)-[^"]+)"'
             r'(?=.{0,1500}?/assets/uploads/(?P<day>\d{4}-\d\d-\d\d)/(?P=id)_)')  # the day is in the picture's address
NEWS_PK_LINK = r'href="(?P<url>https://www\.thenews\.pk/(?:print|story)/\d+-[^"]+)"'
AFINTL_PS_LINK = r'href="(?P<url>(?:https://www\.afintl\.com)?/pa/20\d{10})"'
TNN_LINK = (r'<h5[^>]*>\s*<a[^>]*?href="(?P<url>https://tnn(?:english\.com/|urdu\.com/post/)[^"/]+)"'
            r'(?:(?!<h5).)*?>\s*(?P<day>\d{1,2}(?:/\d\d/| [A-Z][a-z]{2}, )\d{4})<')
PT_LINK = r'href="(?P<url>/20\d\d/\d\d/\d\d/(?!e-?paper)[^"]+)"'
NEWS_SECTIONS = ('world', 'sports', 'entertainment', 'sci-tech', 'royals', 'trending', 'health', 'technology')
EXPRESS_ITEM = (r'<a href="(?P<url>https://www\.express\.pk/story/\d+/[^"]+)">\s*<h2 class="title-heading'
                r'(?:(?!title-heading).)*?\|\s*(?P<day>[A-Z][a-z]{2} \d{1,2}, \d{4}) \d')
DUNYA_ITEM = r'href="(?P<url>https://dunya\.com\.pk/index\.php/city/[a-z]+/(?P<day>\d{4}-\d\d-\d\d)/\d+)"'
DUNYA_CITIES = (1, 2, 4, 5, 6, 8, 9)  # Lahore, Gujranwala, Karachi, Islamabad, Faisalabad, Sargodha, Multan

URDUPOINT_ITEM = (r'<article class="en-(?:row|lead)[^"]*"><a href="(?P<url>https://www\.urdupoint\.com/daily/livenews/[\d-]+/news-[\w-]+\.html)"'
                  r'(?:(?!</article>).)*?<time datetime="(?P<day>\d{4}-\d\d-\d\d)')
JANG_LINK = r'href="(?P<url>https://jang\.com\.pk/news/\d+)"'
JANG_LISTS = ('today-newspaper/national', 'mera-shahar/quetta', 'mera-shahar/peshawar', 'mera-shahar/multan',
              'mera-shahar/islamabad')
SHAAL_ITEM = (r'href="(?P<url>https://shaalnews\.com/post/\d+)"(?:(?!href="https://shaalnews\.com/post/).)*?'
              r'(?P<day>[^\s<>]+ [۰-۹]{1,2}, [۰-۹]{4})')
HAYAT_LINK = r'href="(?P<url>/(?:ajk|mirpur|kashmir)/[^"]+-(?P<day>\d{4}-\d\d-\d\d))"'

SOURCES = [
    dict(key='geo', name='Geo News', host='www.geo.tv', lang='en', use=MAY_TRAIN, feed_only=False,
         poll=[('sitemap_news', '/assets/uploads/google_news_latest.xml'),
               ('rss', '/rss/1/1', {}), ('rss', '/rss/1/2', {}), ('rss', '/rss/1/3', {}),
               ('listing', '/latest-news', GEO_POLL), ('listing', '/category/pakistan', GEO_POLL)],
         archive=('listing', GEO_ITEM, [f'/category/{c}' for c in GEO_SECTIONS]),
         note='Google News sitemap froze on 2026-12-17; feeds and listing pages cover it. Section pages '
              'hold about 60 items each, the only way back'),
    dict(key='tribune', name='Express Tribune', host='tribune.com.pk', lang='en', use=NEVER_TRAINS,
         feed_only=False,
         poll=[('sitemap_urlset', '/sitemap/latest-1.xml', {})],
         archive=('children', '/sitemap.xml', r'/sitemap/posts-(\d+)\.xml$', 'number_asc'),
         note='sitemap index lists posts-1..34; lastmod only, dates from the article page'),
    dict(key='the_news', name='The News', host='www.thenews.com.pk', lang='en', use=MAY_TRAIN,
         feed_only=False,
         poll=[('sitemap_news', '/assets/uploads/google_news_latest.xml'),
               ('listing', '/latest-stories', NEWS_LINK)],
         archive=('listing', NEWS_ITEM, [f'/latest/category/{c}' for c in NEWS_SECTIONS]),
         note='Google News sitemap froze on 2026-12-17; latest-stories and its categories cover what the '
              'site lists. Its national section and print edition stopped in November 2025: see the_news_pk'),
    dict(key='business_recorder', name='Business Recorder', host='www.brecorder.com', lang='en',
         use=NEVER_TRAINS, feed_only=True,
         min_gap=15.0, shared_limit='recorder',
         poll=[('rss', '/feeds/latest-news', {})],
         archive=None,
         note='feed only: its items carry the full text'),
    dict(key='app', name='APP', host='www.app.com.pk', lang='en', use=NEVER_TRAINS, feed_only=False,
         poll=[('wp_latest', 100)],
         archive=('wp_pages', 100),
         note='WordPress REST API; paged back by date.'),
    dict(key='pakistan_today', name='Pakistan Today', host='www.pakistantoday.com.pk', lang='en',
         use=MAY_TRAIN, feed_only=False,
         poll=[('listing', '/', PT_LINK), ('listing', '/category/national', PT_LINK),
               ('index_children', '/sitemap.xml', r'sitemap-articles-(\d+)\.xml', 2, 'number_asc')],
         archive=('children', '/sitemap.xml', r'sitemap-articles-(\d+)\.xml', 'number_asc'),
         note='article sitemaps 10,000 URLs each; URL path carries the date. The sitemaps are rebuilt about once a '
              'day, so the home page and the national section, which show the last hour, are polled too'),
    dict(key='the_nation', name='The Nation', host='www.nation.com.pk', lang='en', use=MAY_TRAIN,
         feed_only=False,
         poll=[('nation_daily_latest', '/sitemap.xml'),
               ('sitemap_news', '/sitemap_news.xml')],
         archive=('nation_daily', '/sitemap.xml'),
         note='one sitemap per day back to 2008; URL path carries the date'),
    dict(key='aaj', name='Aaj', host='www.aaj.tv', lang='ur', use=MAY_TRAIN, feed_only=False,
         min_gap=15.0, shared_limit='recorder',
         poll=[('sitemap_news', '/feeds/sitemap'), ('listing', '/latest-news', AAJ_ITEM)],
         archive=('dated', '2026-12-15', AAJ_ITEM, [f'/{c}/{{day}}' for c in AAJ_SECTIONS]),
         note='rolling news sitemap and a 200-item latest page; each section also links a page per day, used '
              'from the first day on the map'),

    dict(key='bol', name='Bol Urdu', host='urdu.bolnews.com', lang='ur', use=MAY_TRAIN, feed_only=False,
         poll=[('index_children', '/sitemap.xml', r'post-sitemap(\d+)\.xml', 2, 'lastmod_desc')],
         archive=('children', '/sitemap.xml', r'post-sitemap(\d+)\.xml', 'lastmod_desc')),
    dict(key='roznama_dunya', name='Roznama Dunya', host='dunya.com.pk', lang='ur', use=NEVER_TRAINS,
         feed_only=False,
         poll=[('sitemap_news',
                '/newweb/dunya_html/dunya_json_front/rss_feed/sheher_ki_khabrain_sitemap.xml')],
         archive=('form', '2026-01-01', '2026-12-27', DUNYA_ITEM, '/newweb/modules/ajax_news_archive.php',
                  [f'search_date={{day}}&cat_id=cityyy-{n}' for n in DUNYA_CITIES]),
         note='city sitemap is today only. A search for all sections at once takes the site over 40 s: ask for one '
              'at a time'),
    dict(key='ninety_two_urdu', name='92 Urdu', host='urdu.92newshd.tv', lang='ur', use=NEVER_TRAINS,
         feed_only=False,
         poll=[('index_children', '/wp-sitemap.xml', r'wp-sitemap-posts-post-(\d+)\.xml', 1,
                'number_desc')],
         archive=('children', '/wp-sitemap.xml', r'wp-sitemap-posts-post-(\d+)\.xml', 'number_desc')),
    dict(key='khabrain', name='Khabrain', host='dailykhabrain.com.pk', lang='ur', use=MAY_TRAIN,
         feed_only=False,
         poll=[('rss', '/feed/', {}),
               ('index_children', '/sitemap.xml', r'/post-sitemap(\d+)\.xml$', 2, 'number_desc')],
         archive=('children', '/sitemap.xml', r'/post-sitemap(\d+)\.xml$', 'number_desc', 60),
         note='the feed holds 10 items and misses about half the output, so the newest sitemaps are '
              'polled too; robots lists random-looking sitemaps on http://, never followed; Crawl-delay 3'),
    dict(key='ausaf', name='Ausaf', host='dailyausaf.com', lang='ur', use=MAY_TRAIN, feed_only=False,
         poll=[('rss', '/feed/', {}),
               ('index_children', '/sitemaps.xml', r'/post-sitemap(\d+)\.xml$', 1, 'number_asc')],
         archive=('children', '/sitemaps.xml', r'/post-sitemap(\d+)\.xml$', 'number_asc', 20),
         note='1,000 URLs per sitemap, post-sitemap1 newest; URL path carries the date'),

    dict(key='jang', name='Jang', host='jang.com.pk', lang='ur', use=MAY_TRAIN, feed_only=False,
         poll=[('rss', f'/rss/1/{n}', {}) for n in range(1, 7)]
              + [('listing', f'/category/{c}', JANG_LINK) for c in JANG_LISTS],
         archive=None,
         note='feeds hold about a day of national items, and their pubDate minutes are the month number; the lists '
              'add the printed paper and four cities'),
    dict(key='independent_urdu', name='Independent Urdu', host='www.independenturdu.com', lang='ur',
         use=NEVER_TRAINS, feed_only=False,
         poll=[('rss', '/rss.xml', {})],
         archive=None, note='10-item feed; Crawl-delay 10'),
    dict(key='express_urdu', name='Express Urdu', host='www.express.pk', lang='ur', use=NEVER_TRAINS,
         feed_only=False,
         poll=[('listing', '/latest-news/', EXPRESS_ITEM)],
         archive=('listing', EXPRESS_ITEM,
                  ['/latest-news/'] + [f'/latest-news/?page={n}' for n in range(2, 41)]),
         note='50 items a page, 40 pages reach about two weeks'),
    dict(key='mashriq', name='Mashriq', host='mashriqtv.pk', lang='ur', use=NEVER_TRAINS, feed_only=False,
         poll=[('index_children', '/sitemap_index.xml', r'/post-sitemap(\d+)\.xml$', 2, 'number_desc')],
         archive=('children', '/sitemap_index.xml', r'/post-sitemap(\d+)\.xml$', 'number_desc', 24)),
    dict(key='naibaat', name='Nai Baat', host='www.naibaat.pk', lang='ur', use=MAY_TRAIN, feed_only=False,
         poll=[('sitemap_news', '/sitemap_news.xml')],
         archive=('nation_daily', '/sitemap.xml'),
         note='same CMS as The Nation: one sitemap per day'),
    dict(key='ummat', name='Ummat', host='ummat.net', lang='ur', use=NEVER_TRAINS, feed_only=False,
         poll=[('sitemap_news', '/news-sitemap.xml')],
         archive=('children', '/sitemap_index.xml', r'/post-sitemap(\d+)\.xml$', 'number_desc', 40),
         note='Google News sitemap of about two days; post sitemaps for the back-fill'),
    dict(key='brecorder_urdu', name='Business Recorder Urdu', host='urdu.brecorder.com', lang='ur',
         use=NEVER_TRAINS, feed_only=False,
         min_gap=15.0, shared_limit='recorder',
         poll=[('rss', '/feeds/home', {})],
         archive=None),
    dict(key='aaj_english', name='Aaj English', host='english.aaj.tv', lang='en', use=MAY_TRAIN,
         feed_only=False,
         min_gap=15.0, shared_limit='recorder',
         poll=[('rss', '/feeds/home', {})],
         archive=None, note='30-item feed, about a day'),
    dict(key='ninety_two_en', name='92 News English', host='92newshd.tv', lang='en', use=NEVER_TRAINS,
         feed_only=False,
         poll=[('rss', '/feed/', {})],
         archive=None),
    dict(key='urdupoint_en', name='UrduPoint English', host='www.urdupoint.com', lang='en', use=NEVER_TRAINS,
         feed_only=False, shared_limit='urdupoint',
         poll=[('rss', '/en/sitemap/news.rss', {})],
         archive=None, note='the 50-item feed holds about three hours'),
    dict(key='mm_news', name='MM News', host='mmnews.tv', lang='en', use=MAY_TRAIN, feed_only=False,
         poll=[('rss', '/feed/', {})],
         archive=('children', '/sitemap_index.xml', r'/post-sitemap(\d+)\.xml$', 'number_desc', 8),
         note='the sitemap index lists http addresses, fetched over https'),
    dict(key='propakistani', name='ProPakistani', host='propakistani.pk', lang='en', use=MAY_TRAIN,
         feed_only=False,
         poll=[('rss', '/feed/', {})],
         archive=None,
         note='mostly technology and business; the 10-item feed held one hour, so a busy half hour can be missed'),
    dict(key='the_news_pk', name='The News Pakistan', host='www.thenews.pk', lang='en', use=MAY_TRAIN,
         feed_only=False,
         poll=[('listing', '/today', NEWS_PK_LINK), ('listing', '/latest-stories', NEWS_PK_LINK)],
         archive=None,
         note='where The News carries its Pakistani news since November 2025. /today lists the whole print edition, '
              'with pages for Karachi, Lahore, Islamabad and Peshawar, but no earlier day; the sitemaps froze on '
              '2026-12-08'),
    # Sindhi. All four run WordPress, allow everything but its admin pages, and post in batches, hence 50 a poll
    dict(key='awami_awaz', name='Awami Awaz', host='awamiawaz.pk', lang='sd', use=MAY_TRAIN, feed_only=False,
         poll=[('wp_latest', 50)], archive=('wp_pages', 100), note='its pages give the day, the listing the time'),
    dict(key='pahenji_akhbar', name='Pahenji Akhbar', host='pahenjiakhbar.com', lang='sd', use=MAY_TRAIN,
         feed_only=False,
         poll=[('wp_latest', 50)], archive=('wp_pages', 100), note='its pages give no date; the listing does'),
    dict(key='sindh_voice', name='Sindh Voice', host='sindhvoice.com', lang='sd', use=MAY_TRAIN, feed_only=False,
         poll=[('wp_latest', 50)], archive=('wp_pages', 100), note='about five Articles a day'),
    dict(key='voice_of_sindh', name='Voice of Sindh', host='sindhi.voiceofsindh.com.pk', lang='sd', use=MAY_TRAIN,
         feed_only=False,
         poll=[('wp_latest', 50)], archive=('wp_pages', 100)),
    dict(key='khyber_pashto', name='Khyber News Pashto', host='pashto.khybernews.tv', lang='ps', use=MAY_TRAIN,
         feed_only=False,
         poll=[('rss', '/feed/', {})],
         archive=('children', '/sitemap_index.xml', r'/post-sitemap(\d+)\.xml$', 'number_desc', 3),
         note='post-sitemap3 ends in January 2026'),
    dict(key='afintl_pashto', name='Afghanistan International Pashto', host='www.afintl.com', lang='ps',
         use=NEVER_TRAINS, abroad=True, feed_only=False,
         poll=[('listing', '/pa/pakistan', AFINTL_PS_LINK), ('listing', '/pa/p-twnkhwa', AFINTL_PS_LINK)],
         archive=None,
         note='London. Only its Pakistan and Pakhtunkhwa pages, which hold about five days; its sitemap holds two '
              'days in four languages. /llms.txt asks for a named source and a link'),
    dict(key='chitral_times', name='Chitral Times', host='chitraltimes.com', lang='ur', use=NEVER_TRAINS,
         feed_only=False,
         poll=[('wp_latest', 50)], archive=('wp_pages', 100)),
    dict(key='chitral_times_en', name='Chitral Times English', host='english.chitraltimes.com', lang='en', use=NEVER_TRAINS,
         feed_only=False,
         poll=[('wp_latest', 50)], archive=('wp_pages', 100)),
    dict(key='chitral_express', name='Chitral Express', host='chitralexpress.com', lang='ur', use=MAY_TRAIN,
         feed_only=False,
         poll=[('wp_latest', 50)], archive=('wp_pages', 100)),
    dict(key='chitral_post', name='Chitral Post', host='chitralpost.net', lang='ur', use=MAY_TRAIN, feed_only=False,
         poll=[('wp_latest', 50)], archive=('wp_pages', 100)),
    dict(key='chitral_today', name='Chitral Today', host='chitraltoday.net', lang='en', use=MAY_TRAIN,
         feed_only=False,
         poll=[('wp_latest', 50)], archive=('wp_pages', 100)),
    dict(key='zama_swat', name='Zama Swat', host='zamaswat.com', lang='ur', use=MAY_TRAIN, feed_only=False,
         poll=[('wp_latest', 50)], archive=('wp_pages', 100)),
    dict(key='daily_ittehad', name='Daily Ittehad', host='dailyittehad.com.pk', lang='en', use=MAY_TRAIN,
         feed_only=False,
         poll=[('wp_latest', 50)], archive=('wp_pages', 100)),
    dict(key='aeen', name='Daily Aeen', host='www.dailyaeen.com', lang='ur', use=NEVER_TRAINS, feed_only=False,
         poll=[('wp_latest', 50)], archive=('wp_pages', 100)),
    dict(key='qudrat', name='Daily Qudrat', host='dailyqudrat.pk', lang='ur', use=MAY_TRAIN, feed_only=False,
         poll=[('wp_latest', 50)], archive=('wp_pages', 100)),
    dict(key='mashriq_quetta', name='Mashriq Quetta', host='mashriqquetta.com.pk', lang='ur', use=MAY_TRAIN,
         feed_only=False,
         poll=[('wp_latest', 50)], archive=('wp_pages', 100)),
    dict(key='quetta_voice', name='Quetta Voice', host='quettavoice.com', lang='en', use=MAY_TRAIN, feed_only=False,
         poll=[('wp_latest', 50)], archive=('wp_pages', 100)),
    dict(key='atemad', name='Daily Atemad', host='dailyatemad.com', lang='ur', use=MAY_TRAIN, feed_only=False,
         poll=[('wp_latest', 50)], archive=('wp_pages', 100)),
    dict(key='baakhabar', name='Daily Baakhabar', host='dailybaakhabar.com', lang='ur', use=MAY_TRAIN,
         feed_only=False,
         poll=[('wp_latest', 50)], archive=('wp_pages', 100)),
    dict(key='awam_quetta', name='Daily Awam Quetta', host='dailyawamqta.com', lang='ur', use=MAY_TRAIN,
         feed_only=False,
         poll=[('wp_latest', 50)], archive=('wp_pages', 100)),
    dict(key='pamir_times', name='Pamir Times', host='pamirtimes.net', lang='en', use=NEVER_TRAINS, feed_only=False,
         poll=[('wp_latest', 50)], archive=('wp_pages', 100),
         note='Creative Commons licence: named source, not commercial, no changed versions'),
    dict(key='sada_e_chinar', name='Daily Sada-e-Chinar', host='dailysadaechanar.com', lang='ur', use=MAY_TRAIN,
         feed_only=False,
         poll=[('wp_latest', 50)], archive=('wp_pages', 100)),
    dict(key='daily_sindhyar', name='Daily Sindhyar', host='www.dailysindhyar.com', lang='sd', use=MAY_TRAIN,
         feed_only=False,
         poll=[('wp_latest', 50)], archive=('wp_pages', 100)),
    dict(key='juraat', name='Juraat', host='juraat.com', lang='ur', use=MAY_TRAIN, feed_only=False,
         poll=[('wp_latest', 50)], archive=('wp_pages', 100)),
    dict(key='daily_islam', name='Daily Islam', host='dailyislam.pk', lang='ur', use=NEVER_TRAINS, feed_only=False,
         poll=[('wp_latest', 50)], archive=('wp_pages', 100)),
    dict(key='abbtakk', name='Abb Takk', host='abbtakk.tv', lang='en', use=MAY_TRAIN, feed_only=False,
         poll=[('wp_latest', 50)], archive=('wp_pages', 100)),
    dict(key='surathal', name='Surat-e-Haal', host='surathal.com', lang='ur', use=MAY_TRAIN, feed_only=False,
         poll=[('wp_latest', 50)], archive=('wp_pages', 100)),
    dict(key='business_report', name='Daily Business Report', host='dailybusinessreport.pk', lang='ur', use=NEVER_TRAINS,
         feed_only=False,
         poll=[('wp_latest', 50)], archive=('wp_pages', 100)),
    dict(key='sabah_news', name='Sabah News', host='sabahnews.net', lang='ur', use=NEVER_TRAINS, feed_only=False,
         poll=[('wp_latest', 50)], archive=('wp_pages', 100)),
    dict(key='jhelum_updates', name='Jhelum Updates', host='www.jhelumupdates.com', lang='ur', use=MAY_TRAIN,
         feed_only=False,
         poll=[('wp_latest', 50)], archive=('wp_pages', 100),
         note='Jhelum.'),
    dict(key='swat_live', name='Swat Live', host='swatlive.com', lang='ur', use=MAY_TRAIN, feed_only=False,
         poll=[('rss', '/feed', {})], archive=None),
    dict(key='tnn_urdu', name='TNN Urdu', host='tnnurdu.com', lang='ur', use=MAY_TRAIN, feed_only=False,
         poll=[('listing', '/', TNN_LINK)],
         archive=('listing', TNN_LINK, [f'/category/{c}/{n}' for c, last in
                                        (('tribal-districts', 34), ('crimes', 32), ('politics', 25))
                                        for n in range(1, last + 1)]),
         note='Tribal News Network. Its sitemap names addresses that do not exist'),
    dict(key='tnn_english', name='TNN English', host='tnnenglish.com', lang='en', use=MAY_TRAIN, feed_only=False,
         poll=[('listing', '/', TNN_LINK)],
         archive=('listing', TNN_LINK, [f'/category/kp/{n}' for n in range(1, 86)]),
         note='Tribal News Network. A slow server'),
    dict(key='public_news', name='Public News', host='publicnews.com', lang='ur', use=MAY_TRAIN, feed_only=False,
         poll=[('sitemap_news', '/sitemap_news_google.xml')], archive=('nation_daily', '/sitemap.xml')),
    dict(key='suno_news', name='Suno News', host='sunonews.tv', lang='ur', use=MAY_TRAIN, feed_only=False,
         poll=[('sitemap_news', '/sitemap.xml')], archive=None),
    dict(key='aftab', name='Daily Aftab', host='dailyaftab.pk', lang='ur', use=MAY_TRAIN, feed_only=False,
         poll=[('index_children', '/sitemap_index.xml', r'/post-sitemap(\d+)\.xml$', 1, 'number_desc')],
         archive=('children', '/sitemap_index.xml', r'/post-sitemap(\d+)\.xml$', 'number_desc', 15),
         note='its WordPress API answers with an empty page'),
    dict(key='roze_news', name='Roze News', host='rozenews.com.pk', lang='ur', use=NEVER_TRAINS, feed_only=False,
         poll=[('index_children', '/sitemap_index.xml', r'/post-sitemap(\d*)\.xml$', 1, 'number_desc')],
         archive=('children', '/sitemap_index.xml', r'/post-sitemap(\d*)\.xml$', 'number_desc'),
         note='its WordPress API answers with an empty page'),
    dict(key='frontier_post', name='The Frontier Post', host='thefrontierpost.com', lang='en', use=NEVER_TRAINS,
         feed_only=False,
         poll=[('rss', '/category/pakistan/feed/', {})], archive=None,
         note='its WordPress API answered HTTP 525'),
    dict(key='k21_news', name='K21 News', host='k21news.pk', lang='ur', use=MAY_TRAIN, feed_only=False,
         poll=[('rss', '/ur/feed/', {})], archive=None,
         note='Karachi. robots.txt allows the Urdu feed only.'),

    # for districts with little local news
    dict(key='urdupoint_ur', name='UrduPoint', host='www.urdupoint.com', lang='ur', use=NEVER_TRAINS, feed_only=False,
         shared_limit='urdupoint',
         poll=[('listing', '/daily/live/local.html', URDUPOINT_ITEM),
               ('listing', '/daily/live/local-page2.html', URDUPOINT_ITEM),
               ('listing', '/daily/live/kashmir.html', URDUPOINT_ITEM)],
         archive=('listing', URDUPOINT_ITEM,
                  ['/daily/live/kashmir.html'] + [f'/daily/live/local-page{n}.html' for n in range(2, 51)]),
         note='local and Kashmir lists only, about 300 a day from all districts'),
    dict(key='daily_hayat', name='Daily Hayat', host='dailyhayat.net', lang='ur', use=NEVER_TRAINS, feed_only=False,
         poll=[('listing', '/azad-kashmir', HAYAT_LINK), ('listing', '/mirpur', HAYAT_LINK)], archive=None,
         note='Mirpur.'),
    dict(key='daily_6am', name='Daily 6AM', host='daily6am.com.pk', lang='en', use=MAY_TRAIN, feed_only=False,
         poll=[('wp_latest', 50)], archive=('wp_pages', 100), note='Quetta.'),
    dict(key='daily_independent', name='Daily Independent', host='www.dailyindependent.com.pk', lang='en', use=NEVER_TRAINS,
         feed_only=False, poll=[('wp_latest', 50)], archive=('wp_pages', 100),
         note='Quetta.'),
    dict(key='balochistan_pulse', name='Balochistan Pulse', host='balochistanpulse.com', lang='en', use=MAY_TRAIN,
         feed_only=False,
         poll=[('index_children', '/sitemap_index.xml', r'/post-sitemap(\d*)\.xml$', 1, 'number_desc')],
         archive=('children', '/sitemap_index.xml', r'/post-sitemap(\d*)\.xml$', 'number_desc'),
         note='robots.txt closes the WordPress API, and the feed answers with the home page.'),
    dict(key='k2_times', name='K2 Times', host='k2times.com', lang='ur', use=NEVER_TRAINS, feed_only=False,
         poll=[('wp_latest', 50)], archive=('wp_pages', 100), note='Gilgit-Baltistan.'),
    dict(key='mithankot', name='Mithankot', host='mithankot.com', lang='ur', use=MAY_TRAIN, feed_only=False,
         poll=[('wp_latest', 20)], archive=('wp_pages', 100), note='Rajanpur, a few a week.'),
    dict(key='sahiwal_news', name='Sahiwal News', host='sahiwalnews.com', lang='en', use=NEVER_TRAINS, feed_only=False,
         poll=[('wp_latest', 20)], archive=('wp_pages', 100), note='Sahiwal, a few a week.'),
    dict(key='aagah_digital', name='Aagah Digital', host='aagahdigital.com', lang='ur', use=MAY_TRAIN, feed_only=False,
         poll=[('wp_latest', 20)], archive=('wp_pages', 100),
         note='Gilgit-Baltistan, about one a day.'),
    dict(key='banah_tv', name='Banah Valley News', host='banahtv.com', lang='ur', use=NEVER_TRAINS, feed_only=False,
         poll=[('sitemap_urlset', '/sitemap.xml.php', {'only': '/news.php?id='})], archive=None,
         note='Mirpur and Azad Kashmir, some British news.'),
    dict(key='shaal_news', name='Shaal News', host='shaalnews.com', lang='ps', use=NEVER_TRAINS, feed_only=False,
         abroad=True, poll=[('listing', '/category/balochistan', SHAAL_ITEM),
                            ('listing', '/category/pakhtunkhwa-tribal-districts', SHAAL_ITEM)], archive=None,
         note='New York publisher. Its two regional sections; the sitemap lists addresses that answer 404'),
]
