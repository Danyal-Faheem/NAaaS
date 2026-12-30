# NAaaS

A free public tool that places Pakistani news and official bulletins on a map of Pakistan's administrative areas, so people can see what is happening where and how that changes over time.

## Language

### Sources and content

**Source**:
A publisher whose output NAaaS reads: a news outlet or an official body that issues bulletins.
_Avoid_: feed, site

**Article**:
One published piece from one Source: a news report or a bulletin. An Article that reports separate occurrences in different places (a roundup) belongs to each of their Stories.
_Avoid_: news, document, post

**Article kind**:
What an Article is: a report, a decision, a reaction, an opinion piece, a data release, a preview or an advisory. Reports and decisions can start a Story. Reactions can only join a Story they name. Opinion pieces, data releases, previews and advisories count only as Coverage; advisories also appear in their own map layer.
_Avoid_: genre, article type

**Article's places**:
The Places an Article reports on, leaving out passing mentions such as someone's home town. Coverage by Place counts them, including for Articles that belong to no Story.

**Section**:
The part of a Source's site or paper an Article appeared in, such as a newspaper's Karachi or sport pages. It says where the Article appeared, not where its Story happened, and it is not an Event type.
_Avoid_: category

**Story**:
A group of Articles, from one or more Sources and in either language, that report the same occurrence: one incident, or one binding decision, at one Main place within a few days. Related occurrences, such as days of unrest or a flood season, are separate Stories. A scheduled event becomes a Story when it happens, not when it is announced. Stories are planned as an experimental way to browse related Articles; nothing counts them, and the first release doesn't have them.
_Avoid_: event, cluster, news item, theme

**Entry**:
One line in a list of Articles. Usually it is one Article. Articles from different Sources with nearly the same text, such as one press release or agency report printed by three outlets, share an Entry that names every Source. They are in the same language and at most a day apart. A Source is named once: when it published its report again at a new address, the Entry shows the newest version, with a link to each earlier one. An Entry is about wording: reports of the same occurrence in different words stay apart, which is what a Story would join. Entries only shorten lists. Each Article in one is still counted on its own.
_Avoid_: duplicate, story, group

**Source-report**:
One Source reporting on one Admin area and one Event type on one Publication date, however many Articles it published about it. The area is the lowest one shown for the Article, and a larger area's figure is the sum of the Source-reports inside it. Ten Articles from one Source are one Source-report; the same bombing carried by ten Sources is ten. Charts and Spikes count Source-reports, so they measure how widely something was reported, not how many things happened.
_Avoid_: report count, incident count

**Coverage**:
How many Articles exist about something (a Place, an Event type, a period). It measures how much attention Sources paid, not how many Stories happened. Each Article counts once under any filter, even if it belongs to several Stories.
_Avoid_: volume, mentions

**Coverage gap**:
A Place with few or no Articles from any Source, so having no Stories there says nothing about what happened there. Not the same as a Collection gap.

**Collection gap**:
A period when NAaaS wasn't reading a Source and couldn't recover its Articles afterwards. Low counts during a Collection gap say nothing about the news.
_Avoid_: coverage gap, outage

### Places

**Admin area**:
A province or territory, division, district or tehsil: the areas the map draws and counts by. Azad Jammu and Kashmir and Gilgit-Baltistan are Admin areas; Indian-administered Kashmir is not.
_Avoid_: region, boundary, location

**Not specified**:
The part of an Admin area's count from Articles placed in that area but in none of its parts. That happens when an Article names nothing smaller, such as one that says only "Karachi" or "Rawalpindi district", or when NAaaS isn't sure enough of the smaller area to show it. It is shown beside the parts and never split among them.

**District only**:
What Not specified is called for a district: the part of its count that is in none of its tehsils. It is by far the larger part, because most news names no tehsil. It also holds news of a tehsil named like its district, and reports that are kept at the district because of what they report.

**Boundary version**:
The edition of the boundary data that the map and every count use. When it changes, past Stories are re-assigned to the new Admin areas.

**Pending area**:
An officially notified area that the current Boundary version doesn't draw yet. It is not counted on its own: its name and address lead to the drawn Admin area that counts its Stories.

**Admin level**:
Which tier an Admin area belongs to: province or territory, division, district, or tehsil. Sindh's talukas and Karachi's towns are at tehsil level, and the English portal calls them tehsils too.

**Place**:
Any named location in Pakistan an Article can refer to. A Place below tehsil level (a town, union council or neighbourhood) is counted under the tehsil that contains it. A city or region spanning several Admin areas counts under the lowest Admin area that contains all of it.
_Avoid_: location, city, area

**Main place**:
Where the occurrence an Article reports happened, or the area a decision applies to, falling back to the issuer's jurisdiction, never its seat. Each Article has exactly one; an Article about several occurrences takes the place of the lead one. A Story's Main place is the one its Articles share. It is the lowest Admin area that contains the occurrence, or one of the special values Pakistan-wide, Outside Pakistan or Unplaced. It is never simply the dateline, the Section, or where a speaker stood.
_Avoid_: focus location, focus place

**Secondary place**:
Another Place an Article or Story substantially involves, besides its Main place: for example, where the institution that made a decision sits, or the home districts of Pakistanis harmed abroad.

**Also mentioned**:
A Place an Article names that isn't its Main place. It is listed on the Place's page and never counted.

**Pakistan-wide**:
The Main place of a Story about the country as a whole rather than one area, such as a federal budget.
_Avoid_: national

**Outside Pakistan**:
The Main place of a Story about something abroad, other than Indian-administered Kashmir. Such Stories are kept for filtering but not drawn on the map.
_Avoid_: international

**Indian-administered Kashmir**:
The Main place of a Story in Indian-administered Jammu and Kashmir or Ladakh. Such Stories can be filtered on but are not counted on the map, and they are not Outside Pakistan.

**Unplaced**:
The Main place of a Story whose location can't be worked out, including a name that could be several Places with nothing to choose between them. Such Stories are counted, but not drawn on the map.

**Listed only**:
Said of an Article in a news language that NAaaS doesn't place, or places only where the text names the Main place beyond doubt, because no model has been tested on it. It is in the lists with its headline and Source. It shows no Main place and no Event type, and no count includes it. That differs from Unplaced, which is an answer NAaaS reached and does count.

### Classification and time

**Event type**:
The kind of occurrence an Article reports, from a fixed list: Terrorism and militancy, Natural disaster and weather, Accident, Protest and unrest, Courts and accountability, Crime, Health, Public services, Environment, Education, Economy and development, Politics and governance, or Other. An Article that reports an occurrence has exactly one, taken from the occurrence itself, not its backstory: a sentencing is Courts and accountability, not Crime. When one occurrence fits two types, the one earlier in the list wins. Occurrences typed Other are counted but not checked for Spikes. An Article that reports no occurrence, such as an opinion piece or most sport and entertainment, has no type and counts only as Coverage.
_Avoid_: category, topic

**Subject**:
A ready-made search of the headlines, such as "Roads closed or reopened": a fixed list of words for each news language. It says what headlines mention, so it can cross several Event types, miss Articles and find a few about something else. It never says how things are now.
_Avoid_: topic, category, alert

**Publication date**:
The date a Source published an Article.
_Avoid_: creation date

**Story date**:
The day a Story counts on: the earliest Publication date among its Articles, in Pakistan time. It can move earlier if an earlier Article turns up later.
_Avoid_: event date

**Event date**:
The date the event a Story reports took place, when it can be worked out. It can differ from the Publication date.
_Avoid_: focus time

### Planned for later releases

These are defined but not in the first release.

**Gender-based violence**:
A mark on a Crime or Courts and accountability Story whose occurrence is domestic, honour, sexual or acid violence, or forced marriage, against anyone of any age. It is decided by the act, not by whether a woman is involved.
_Avoid_: violence against women (as a type)

**Advisory**:
An official warning or forecast of something that has not happened yet, such as a PMD heavy-rain warning or an NDMA flood alert, including a news report of one. Advisories appear in their own layer for the area and period they cover. They count as Coverage but are not Stories and are not checked for Spikes. The event they warn of becomes a Story when it happens; a warning that orders something, such as an evacuation, is a decision.
_Avoid_: alert

**Tone**:
Whether an Article's wording is negative, neutral or positive about what it reports. It describes how a Source wrote, not whether the event was good or bad, and it skews negative because news does. A Story's Tone is the share of its dedicated reports in each class. Tone is experimental and unvalidated.
_Avoid_: sentiment, mood

**Spike**:
A few days in which an Admin area had clearly more Source-reports of one Event type than is normal for it, beyond what one Source alone would explain. One large incident that many Sources carry can be a Spike by itself: a Spike says reporting jumped, not that incidents multiplied. Spikes are judged only on days NAaaS collected well enough, and stay provisional until those days settle.
_Avoid_: surge, alert, hotspot, trend

**Severity**:
The number of people reported killed, and separately injured, in a Terrorism and militancy, Natural disaster and weather, Accident, Protest and unrest, or Crime Story. Each figure is the highest any dedicated report gives, never a sum, and is blank when none gives one. It includes attackers and suspects killed. Severity is never added across Stories, because later reports repeat earlier totals.
_Avoid_: death toll, casualties
