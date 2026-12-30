"""Subjects: ready-made searches of the headlines, one query per news language, because a word such as "بند" says something else in
each. They run on the index of the search. The words stand here as public.fold_title writes
them, so ہ also for ھ, ن for ں and ا for آ, and a star marks the beginning of a word."""


def _any(words):
    return " | ".join(f"'{word[:-1]}':*" if word.endswith("*") else f"'{word}'" for word in words.split())


def _all(*groups, but=""):
    """A word of each group, and none of `but`."""
    return " & ".join([*(f"({_any(group)})" for group in groups), *([f"!({_any(but)})"] if but else [])])


def _or(*queries, but=""):
    """One of the queries, and none of `but`. Each word is looked up as often as it stands here, so what several queries leave out
    stands here once."""
    either = " | ".join(f"({query})" for query in queries)
    return f"({either}) & !({_any(but)})" if but else either


# What news of electricity and gas is about when nobody's supply is cut: money, companies, plants, and other countries.
_NOT_CUTS = ("cost costs price* pricing tariff* rate rates bill bills billing unit units tax* fuel record theft loss* privatis* privatiz* split* businesses"
             " nuclear plant plants sharing political blast lng rlng lpg cylinder* discovery illegal"
             " iran* saudi houthi* yemen* ukraine* russia* us europe* gaza german* berlin nigeria* bangladesh* india* hawaii cuba* venezuela* syria*")
# What "power" also is.
_NOT_ELECTRIC = "cheap* emission* military taliban vacuum corridors democracy politics geopolitical ruling court lhc ihc chip* ai middle"

# News of schools and exams that says nothing about when they are open or what came out.
_NOT_LESSONS = "iran* us google police uniform* festival court courts lhc ihc judges bank banks minab gaza india* bangladesh*"
_RECRUITS = "ppsc spsc bpsc kppsc fpsc css recruitment jobs posts cricket pcb elections election financial card imran scholarship* medical"
_EXAMS = "exam exams examination examinations matric matriculation hssc ssc mdcat ecat llb datesheet"

# The news languages with enough headlines: about five a week for each Subject. Sindhi and Pashto have none to four. The page opens
# a Subject in all languages where the portal's own isn't named here, and theirs are among what it finds.
OFFERED_IN = ("en", "ur")

SUBJECTS = {
    "roads": {
        "en": _or(
            _all("road roads motorway* mortorway* highway* kkh expressway* bypass route routes traffic m1 m2 m3 m4 m5 m9 m11 m14",
                 "close closed closes closing closure closures shut shuts reopen* block blocks blocked blocking blockade* diversion* divert*",
                 but="air trade strait hormuz maritime crimea* ukraine* russia* india* bangladesh* hasina israel* gaza lebanon beirut"
                     " tech chip* ship* rail* train* case deadline barriers"),
            _all("traffic", "suspended halted halts restored", but="air crimea* ukraine* russia* rail* train* maritime"),
            _all("cut cuts", "off", "snow* avalanche* landslide* flood*")),
        "ur": _or(
            _all("سڑک سڑکین سڑکون شاہراہ شاہراہین شاہراہون موٹروے موٹرویز ہاییوے ہاییویز وے ویز ٹریفک امدورفت",
                 "بند بندش بلاک معطل کہول کہل کہولنے کہلنے کہلی کہلا ڈاییورژن محدود بحال",
                 but="گرفتار مقدمہ تہانون تہانے چالان قوانین ہرمز ابنایے حوثی لایٹس لاش رن نوٹم ٹرین ٹرینون ریل ریلوے بحری سمندری ایران ایرانی ٹرمپ یوکرین روس"
                     " کریمیا لبنان بیروت حزب بہارت بنگلہ خزانہ ڈسکاونٹ اکاونٹس دروازہ"),
            _all("روڈ روڈز راستے راستہ راستون پل ٹنل ٹاپ درہ", "بند بندش بلاک معطل کہل کہول کہولنے کہلنے بحال",
                 but="گرفتار مقدمہ بجلی گیس لایٹس لاش دکان دکانین مارکیٹ مارکیٹین سکول رن بحری سمندری ایران ایرانی ٹرمپ یوکرین کریمیا لبنان نقل"
                     " تبادلون معاشی مذاکرات بات سٹاپ اسٹاپ ٹرین ٹرینون کام"),
            _all("زمینی", "رابطہ", "منقطع بحال کٹ"),
            _all("پل رابطہپل", "منہدم ٹوٹ ٹوٹا ٹوٹنے بہہ برد تباہ", but="پہوٹ مکان عمارت چہت دل لبنان ایران ایرانی اسراییل یوکرین"),
            _all("پل", "گر گرگیا", but="سے کر گاڑی بس ٹرک کار"),
            _all("سڑک سڑکین سڑکون شاہراہ شاہراہین روڈ راستے پلیان", "بہہ برد منہدم", but="عمارت مکان چہت"),
            _all("سڑک سڑکین سڑکون شاہراہ شاہراہین روڈ روڈز راستے ٹنل ٹاپ درہ", "برف برفباری برفانی دہند موسمی لینڈ سلاییڈنگ تودہ تودے تودون سیلاب سیلابی",
                 "بحالی ہٹانے ہٹا ہٹانا کلییر کلییرنس کلییرینس کہولنے کہول کٹ منقطع", but="واٹر"),
            _all("رابطہ", "منقطع", "برف برفباری برفانی بارش بارشون سیلاب سیلابی لینڈ سلاییڈنگ علاقون دیہات وادی"),
            _all("زون", "سیل", "ٹریفک راستے راستون سڑکین"),
            _all("گاڑیون ٹریفک ٹرک ٹرکون ٹرالر ٹرالرز وہیکل وہیکلز", "داخلہ داخلے", "پابندی ممنوع", but="کورٹ عدالت احاطے"),
            _all("متبادل", "ٹریفک روٹ روٹس راستون", but="ہرمز ایران مودی تجارت تجارتی"),
            _all("ٹریفک", "ڈایورٹ ڈاییورٹ ڈایورژن ڈایورشن ڈاییورشن"),
            _all("پہاٹک", "بند کہول کہولنے کہل بندش")),
        "sd": _all("روڈ روڈن رستو رستا رستن رستی شاہراہہ شاہراہون شاہراہن موٹروی موٹر ہاء باء ٹریفک", "بند بندش بلاک معطل ڌرنو ڌرنا ڌرنی کلیل کولیو کولیا کولن بحال",
                   but="بحری سیاسی سیاسیت حادثو حادثا ڳالہہ"),
        "ps": _or(_all("سڑک سڑکونہ سڑکونو سرک موٹروی ٹرافیک ٹریفک", "بند بندہ تڑل تڑلی تڑلو خلاص خلاصہ پرانیستل پرانیستلو پرانستل بلاک"),
                  _all("لویہ", "لار لارہ لاری", "بند بندہ تڑل تڑلی خلاص خلاصہ پرانیستل بلاک")),
    },
    "fog_snow": {
        "en": _all("fog foggy snow snows snowy snowfall* snowstorm* snowbound blizzard* avalanche*",
                   but="leopard* jon slalom cup white"),
        "ur": _all("دہند برف برفباری برفانی برفیلی برفیلے کہر کہرا", but="چیتے چیتا چیتون سوشل"),
        "sd": _all("ڌنڌ کوہیڑو کوہیڑی برف برفباری برفانی"),
        "ps": _all("واورہ واوری واورو برفباری لڑہ لڑی دوند"),
    },
    "weather": {
        "en": _or(
            _all("forecast* predict* expected likely alert alerts warn warns warning* advisory chance chances set weekend",
                 "weather rain rains snow snowfall fog storm* thunderstorm* heatwave* cold temperature* flood* avalanche* landslide*"
                 " monsoon cyclone* wind hailstorm* showers",
                 but="price* gold oil aid relief subsidy victims players cricket"),
            _all("system systems", "bring brings", "rain rains snow snowfall cold"),
            _all("risk risks", "avalanche* landslide*"), _all("pmd"),
            _all("met", "office department"),
            _all("weather", "update dry cloudy today tomorrow week weekend", but="postponed flight* players"),
            _all("rain rains snowfall", "from", "dec december jan january")),
        "ur": _or(
            _all("پیشگویی پیشگوییان گویی امکان متوقع الرٹ ایڈوایزری خبردار وارننگ انتباہ خدشہ خطرہ",
                 "بارش بارشین بارشون برفباری برف دہند موسم سردی سرد گرمی طوفان ژالہ اندہی ہوایین حرارت سیلاب سیلابی سلاییڈنگ برفانی ہیٹ",
                 but="مہنگایی تعطیلات چہٹیان چہٹیون غزہ امریکا امریکہ مالدیپ جنگ کرکٹ واسا"),
            _all("محکمہ", "موسمیات"),
            _all("موسم", "خشک صورتحال کیسا خبر اپڈیٹ احوال", but="جلد سرما"),
            _all("موسمی", "صورتحال"),
            _all("بارش بارشین بارشون برفباری برف موسم سردی گرمی دہند مغربی ہیٹ سون مانسون",
                 "فورکاسٹ پیشن پیشین پیشنگویی پیشینگویی پیشگویان نوید"),
            _all("بارش بارشین بارشون برفباری برف", "ہوگی ہونگی ہوگا ہون ہو برسین برسیگا برسےگا برسنے برسانے", "کب کہان کل اج نیا نیی ہفتے داخل",
                 but="جانبحق متاثر حادثہ حادثات"),
            _all("بارش بارشین بارشون برفباری برف سردی گرمی ہیٹ ویو سون مانسون مغربی", "سسٹم سپیل اسپیل", "داخل شروع نیا نیی اغاز کب"),
            _all("بارش بارشین بارشون برفباری برف سردی گرمی ہیٹ", "کل اگلے ایندہ کب", but="جانبحق متاثر حادثہ حادثات میچ ٹی کرکٹ"),
            _all("ہیٹ", "ویو", "خطرہ خدشہ امکان الرٹ"),
            _all("سفر سفری سیاحون سیاح مسافرون شہریون شہری ڈراییورون", "گریز احتیاط احتیاطی محتاط ہدایات ایڈوایزری ضرورت مشورہ ضروری",
                 "دہند برف برفباری بارش بارشون موسم موسمی سردی سیلاب مری طوفان گرمی ہیٹ", but="ایران بجلی")),
        "sd": _or(
            _all("اڳکٿی اڳکٿیون امکان الرٹ خبردار خدشو", "برسات برساتن برساتون مینہن مینہون بارش بارشن بارشون برفباری ٿڌ سردی گرمی طوفان موسم ٻوڏ ڌنڌ",
                 but="جنگ غزہ"),
            _all("موسمیات", but="سپر")),
        "ps": _or(
            _all("وڑاندوینہ وڑاندوینی اٹکل خبرداری الرٹ امکان پیشگویی", "باران بارانونہ بارانونو واورہ واوری ہوا موسم یخنی سیلاب سیلابونو طوفان"),
            _all("ہواپوہنی ہواپیژندنی موسمیات")),
    },
    "earthquakes": {
        "en": _all("earthquake* quake quakes aftershock* tremor tremors seismic", but="political market*"),
        "ur": _or(_all("زلزلہ زلزلے زلزلون"), _all("افٹر", "شاکس")),
        "sd": _all("زلزلو زلزلی زلزلن زلزلا"),
        "ps": _all("زلزلہ زلزلی زلزلو"),
    },
    "power_gas": {
        "en": _or(
            _all("loadshedding"), _all("load", "shedding management"),
            _all("outage outages blackout blackouts", but="internet whatsapp web x globally cloudflare iran* media nigeria* chatgpt digital radio journalist* information news german* berlin"
                                                                             " bangladesh* india* hawaii cuba* venezuela* ukraine* crimea* spain"),
            _all("without", "power", "hours days weeks valley village villages homes households residents areas"),
            _all("power", "gas", "issues"),
            _or(_all("electricity gas feeder feeders",
                     "cut cuts supply supplies shortage* crisis suspension suspend* breakdown disrupt* shortfall uninterrupted interrupted interruption*"
                     " pressure restor* protest* without halt* closure rationing deprived resum* outage*",
                     but="tear emission* greenhouse"),
                _all("power",
                     "cut cuts supply suspension suspended breakdown disrupt* shortfall uninterrupted interrupted interruption* restored restoration shutdown"
                     " shutdowns failure trip tripped tripping deprived shortage* crisis crises",
                     but=_NOT_ELECTRIC),
                _all("power", "protest*", "water hours residents traders villagers locals", but=_NOT_ELECTRIC),
                _all("cng", "close closed closure shut shutdown suspend* suspension supply halt* resum* restor* reopen* shortage* crisis load*"),
                but=_NOT_CUTS)),
        "ur": _or(
            _all("لوڈشیڈنگ"), _all("لوڈ", "شیڈنگ مینجمنٹ"),
            _all("بجلی گیس فیڈر فیڈرز فیڈرون",
                 "بند بندش معطل معطلی بحران قلت غایب تعطل بلاتعطل پریشر شارٹ شارٹفال منقطع ٹرپ محروم بحال بحالی",
                 but="ایران ایرانی یورپ نایجیریا یوکرین سعودی حوثی قیمت قیمتون قیمتین نرخ چوری چور کنکشن کمپریسر جان ہلاک دہماکہ دہماکے"
                     " لیکیج سولر پاور")),
        "sd": _or(
            _all("لوڈشیڈنگ"), _all("لوڈ", "شیڈنگ"),
            _all("بجلی گیس فیڈر فیڈرن", "بند بندش معطل بحران کوٹ غایب پریشر محروم بحال شارٹفال", but="ایران یوکرین قیمت اگہہ چوری ذخیرا")),
        "ps": _or(
            _all("لوڈشیڈنگ"), _all("لوڈ", "شیڈنگ"),
            _all("بریښنا بجلی گاز گیس", "بند بندہ پری کمښت کمی بحران قطع نشتوالی نشت", but="ایران بیہ بیی قیمت")),
    },
    "prices": {
        "en": _or(
            _all("flour atta wheat sugar ghee petrol diesel hsd fuel kerosene lpg cng petroleum gas tomato* onion* potato* vegetable*"
                 " fruit* chicken poultry egg eggs meat beef mutton milk roti naan bread rice pulses food edible",
                 "price prices pricing rate rates costlier cheaper dearer expensive overcharging profiteering",
                 but="sugarcane cane growers mill mills support export* crude brent barrel lng rlng us india* uk japan* global subsidy scheme"
                     " levy hepatitis bank policy solar debt"),
            _all("petrol diesel", "rs* litre unchanged cut increased reduced",
                 but="subsidy subsidies scheme token* levy levies fraud pump pumps crude relief"),
            _all("lpg", "rs* kg", but="saudi houthi* fraud"),
            _all("inflation", "weekly short spi"), _all("spi")),
        "ur": _or(
            _all("اٹا اٹے گندم گہی دودہ دہی گوشت مرغی چکن برایلر انڈے انڈون سبزی سبزیون سبزیان پہل پہلون ٹماٹر پیاز الو دال دالین دالون چاول"
                 " روٹی نان پیٹرول پٹرول پیٹرولیم پٹرولیم ڈیزل ایندہن گیس اشیایے اشیا اشیاء خوردونوش خورونوش لہسن ادرک",
                 "قیمت قیمتین قیمتون نرخ نرخون مہنگا مہنگی مہنگے سستا سستی سستے گران گرانفروشی ریٹ ریٹس دامون",
                 but="خام برینٹ بیرل گنے گنا شوگر امدادی این ایی گاڑی گاڑیان گاڑیون بہارت بہارتی امریکا امریکہ سونے سبسڈی لیوی انڈونیشیا"),
            _all("اٹا اٹے گندم گہی دودہ گوشت مرغی انڈے ٹماٹر پیاز الو چاول پیٹرول پٹرول ڈیزل", "کلو لٹر لیٹر تہیلا", but="تلف ناقص ملاوٹ گرفتار برامد سبسڈی لیوی خام بہارت امدادی"),
            _all("ایل", "پی", "قیمت قیمتین قیمتون نرخ نرخون مہنگی مہنگا سستی روپے ریٹ", but="ایی ایس این ایم ٹی"),
            _all("مٹی", "تیل", "قیمت قیمتین قیمتون نرخ نرخون مہنگا سستا"),
            _all("چینی", "کلو قیمت قیمتون قیمتین", but="کمپنی کمپنیون گاڑی گاڑیان گاڑیون صدر"),
            _all("مہنگایی", "ہفتہ ہفتہوار ہفتے شرح", but="برطانیہ امریکا امریکہ")),
        "sd": _all("اٹو اٹی کنک کنڈ گیہہ پیٹرول پیٹرولیم ڈیزل گیس ڀاڄی ڀاڄین ڀاڄیون گوشت ککڑ انا بیضا کیر ٹماٹا ٹماٹر بصر پٹاٹا چانور دال دالیون میوا",
                   "اگہہ اگہن اگہ قیمت قیمتن قیمتون مہانگو مہانگا مہانگی مہانگیون سستو سستا سستی", but="کمند خام سون این سبسڈی اسکینڈل"),
        "ps": _all("اوڑہ اوڑو غنم غنمو تروڑی پٹرول پیٹرول پیٹرولیم پٹرولیم ڈیزل ڈیزلو گاز غوښہ غوښی بورہ غوڑی سبزی وریجی",
                   "بیہ بیی بیو قیمت قیمتونہ قیمتونو نرخ نرخونہ نرخونو گران گرانہ گرانی ارزان ارزانہ", but="خام"),
    },
    "schools": {
        "en": _or(
            _all(_EXAMS + " css",
                 "schedule* reschedul* date dates datesheet postpone* cancel* delay* extend* revis* start starts begin begins commence* conclude*"
                 " underway held disrupt* boycott* announced announces announce slips deadline mock",
                 but="cross witness imran bushra adiala medical dental pti cheating result results police promotion"),
            _all("winter summer", "school schools", "schedule timings hours"),
            _or(_all("school schools college colleges university universities educational students campus campuses",
                     "vacation vacations holiday holidays break calendar close closed closes closure reopen* shut timings", but="attack attacks fire"),
                _all("school schools college colleges university universities educational", "resume resumes resumed"),
                _all("school schools college colleges university universities educational", "open opens",
                     "today tomorrow monday tuesday wednesday thursday friday saturday remain", but="fire"),
                _all("school schools college colleges university universities", "online", "shift* classes"),
                _all("classes", "online physical resume* suspend* start* begin* schedule shift* boycott*", but="middle asset working"),
                _all("winter summer", "vacation vacations holidays break", but="flight* tourism"),
                _all("winter summer", "camp camps", "school schools private punjab class classes students allowed", but="medical refugee* sports art"),
                _all(_EXAMS + " class grade board bise university intermediate", "result results pass", but=_RECRUITS),
                _all("matric ssc hssc bise board", "position positions", but=_RECRUITS),
                _all("admission admissions enrollment enrolment",
                     "schedule date dates deadline test open opens opened extend* phase start* begin* close* resume* last", but="hospital*"),
                but=_NOT_LESSONS)),
        "ur": _or(
            _all("تعطیلات چہٹیان چہٹیون چہٹی",
                 "سرما سردیون گرما گرمیون سکول سکولون سکولز اسکول اسکولون اسکولز تعلیمی کالج کالجز کالجون یونیورسٹی یونیورسٹیون جامعات جامعہ مدارس"
                 " طلبہ طلبا طلباء",
                 but="عدالت عدالتون ہاییکورٹ کورٹ ججز کچہری کچہریون سیشن عدالتی عدلیہ کورٹس وظیفہ ایران"),
            _all("تعطیل", "سکول سکولون سکولز اسکول اسکولون اسکولز تعلیمی کالج کالجز کالجون یونیورسٹی جامعات", but="عدالت عدالتون"),
            _all("امتحان امتحانات امتحانی پرچہ پرچے پرچون کیٹ",
                 "شیڈول تاریخ تاریخون ملتوی موخر اغاز شروع منسوخ اعلان کب موک ماک",
                 but="کارڈ امریکی کرکٹ نگرانی نقل اصل سیاسی سکینڈل اسکینڈل نتایج نتیجہ رزلٹ"),
            _all("ڈیٹ", "شیٹ"),
            # The results of recruitment tests don't count, and those of the PPSC and the CSS have a سی in their names.
            _all("امتحان امتحانات امتحانی کیٹ انٹری میٹرک انٹر انٹرمیڈیٹ بورڈ جماعت ہشتم پنجم نہم دہم سالانہ", "نتایج نتیجہ رزلٹ",
                 but="سی ppsc* پبلک کمیشن اسامیون بہرتی انتخابات انتخابی کرکٹ مالی مالیاتی سیاسی اسلامی کارڈ امریکی"),
            _all("داخلے داخلون داخلہ", "شیڈول تاریخ تاریخون توسیع اغاز شروع اوپن",
                 but="ٹریفک مہم وزیر وفاقی محکمہ وزارت وزارتداخلہ امیگریشن پاسپورٹ گاڑیون"),
            _all("داخلے داخلون", "جاری", "یونیورسٹی جامعہ جامعات کالج کالجز سمسٹر پروگرام پروگرامز سکول سکولون"),
            _all("سکول سکولون سکولز اسکول اسکولون اسکولز کالج کالجز کالجون تعلیمی یونیورسٹی یونیورسٹیون جامعات",
                 "بند بندش کہلین کہل کہلنے کہولنے کہلےرہین اوقات کیلنڈر",
                 but="ایران امریکی لبنان لاش بجلی گیس ڈرنکس فروخت کچہری"),
            _all("سکول سکولون سکولز اسکول اسکولون اسکولز تعلیمی جماعت طلبہ طلبا", "کیمپ کیمپس کیمپون ونٹرکیمپ سمرکیمپ",
                 "ونٹر سمر ونٹرکیمپ سمرکیمپ سرماییکیمپ سرمایی گرمایی", but="سپورٹس ٹرافی"),
            _all("ونٹرکیمپ سمرکیمپ"),
            _all("کلاسز کلاسین تدریس تدریسی", "ان لاین معطل بحال اغاز شروع شیڈول", "یونیورسٹی جامعہ جامعات سکول سکولون سکولز اسکولون اسکولز کالج کالجز تعلیمی سمسٹر",
                 but="قران اساتذہ")),
        "sd": _or(
            _all("اسکول اسکولن اسکولون کالیج کالیجن یونیورسٹی یونیورسٹین تعلیمی شاگردن", "موکل موکلون موکلن بند کلندا کولن کلیا", but="عدالت"),
            _all("سیاری", "موکلون موکلن", but="عدالت عدالتن"),
            _all("امتحان امتحانن امتحانون پیپر", "شیڈول تاریخ تاریخون ملتوی نتیجو نتیجا نتیجن شروع اعلان")),
        "ps": _or(
            _all("ښوونځی ښوونځیو سکول سکولونہ سکولونو کالج کالجونہ کالجونو پوہنتون پوہنتونونہ پوہنتونونو تعلیمی",
                 "رخصتی رخصتیو چوٹی تعطیلات بند بندہ تڑل تڑلی خلاص"),
            _all("ژمنی ژمی", "رخصتی رخصتیو چوٹی تعطیلات"),
            _all("ازموینہ ازموینی ازموینو امتحان امتحانات امتحانونہ", "پیل نیٹہ ملتوی پایلی نتیجہ نتیجی اعلان مہالویش")),
    },
    "polio": {
        "en": _or(_all("polio* antipolio vaccin* immunisation immunization immunise* immunize* epi",
                       but="livestock cattle animal animals sheep goats poultry lumpy foot dog dogs"),
                  _all("dose doses", "children zero booster", but="livestock cattle animals")),
        "ur": _or(_all("پولیو", but="مویشیون جانورون"),
                  _all("ویکسین ویکسینز ویکسینیشن ویکسی",
                       but="مویشی مویشیون جانور جانورون بکریون بہیڑ بہیڑون گاے لمپی لایو لاییو سٹاک اسٹاک ڈیری پولٹری کتون"),
                  _all("قطرے", "پلاے پلایے پلانے پلاییگیے پلاییگے", "بچون بچے بچی"),
                  _all("حفاظتی", "ٹیکے ٹیکون ٹیکہ ٹیکہجات ٹیکاجات", but="مویشی مویشیون جانورون"),
                  _all("ای", "پی", "ایی", "صحت بچون بچے حفاظتی ٹیکون کواڈینیٹر کوارڈینیٹر مراکز مرکز سینٹر سنٹر کوریج")),
        "sd": _all("پولیو ویکسین ویکسینیشن ارڑی"),
        "ps": _all("پولیو واکسین واکسینو ویکسین ویکسینو شری"),
    },
}
