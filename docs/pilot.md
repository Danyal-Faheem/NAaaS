# The pilot, and how to host it

A fixed copy of NAaaS that anyone can open: English and Urdu, 1 November to 29 December 2026. This branch is the finished site. There is nothing to build or install.

## What is in it and what isn't

| Part | In the pilot? | Why |
|---|---|---|
| Map, zoom to tehsils, lists, filters, search, ready-made searches | Yes | The heart of NAaaS |
| Place pages with trend, comparison and "What stands out" | Yes | They work on fixed news too |
| English and Urdu, portal and news | Yes | The two languages in which every Article gets a place |
| Sindhi, Pashto, Punjabi, Balochi | No | They are part of the full version |
| 39 Sources | Yes | Headline and link only. A post without a headline shows its opening line, at most 200 letters |
| Reports on sexual violence, suicide, blasphemy, children and the like | No, as far as a list of words finds them | People in them could be found |
| New news, saved places, collection status | No | Nothing changes in a fixed copy |
| Publishers' logos | No | They are theirs. The first letter stands in |
| Satellite pictures | No | 47 MB in many small files |
| CSV file of the Articles | No | The headlines belong to their publishers, so they aren't handed out in bulk |
| Search engines and AI crawlers | Kept out | A header tells search engines not to list the pages, and `robots.txt` refuses AI crawlers |

## What it needs

- **Node 22 or 24**, 512 MB of memory and one instance. No database, sign-in, keys or secrets. It writes nothing to disk.
- **Start:** `node --max-old-space-size=256 server.mjs`, or `npm start`.
- **Port:** `PORT`, or 8080. It listens on 0.0.0.0.
- **Check:** `/` shows the page, `/api/meta` answers with JSON, `/place/PAK.004` shows the page of Punjab.

## Before launch

- **Map:** the boundaries come from HDX COD-AB, and Kashmir is drawn by the UN's convention. Check them against the mapping rules of the countries you publish in, Pakistan's Surveying and Mapping Act among them.
- **Publishers:** the headlines belong to them. Check that your use fits their terms. The Nation, for example, allows personal, academic and non-commercial use.
- **Contact:** `contact.txt` holds the address that About shows for corrections and removals.
- **Google account:** the free tier of Antigravity Apps needs a personal account with Google AI Pro or Ultra that has never had paid Cloud billing. Work and university accounts don't qualify. Its terms say that it is for "trade, business, craft or professional purposes only".

## Hosting it with Antigravity

[Antigravity Apps](https://antigravity.google/docs/apps/) deploys from [Remote Agents](https://antigravity.google/docs/remote-agents/) to Google Cloud Run: up to 10 apps without a card. A local session can't deploy.

1. Start a remote session: `agy --remote-agent --new-project`
2. Type `/plugin` and sign in to **Google Cloud: Antigravity Apps** with the same personal account.
3. Paste the prompt below. Read and accept Google's terms yourself when it asks.

```
Deploy a finished website to Cloud Run as "naaas-pilot". It is the branch "pilot" of a public repository:

git clone --depth 1 --branch pilot --single-branch https://github.com/Danyal-Faheem/NAaaS.git

Read docs/pilot.md first. The site is complete: a Node server without dependencies.
- Runtime nodejs24, start command "node --max-old-space-size=256 server.mjs", in the cloned folder. No build step and no
  container build.
- 512 MB of memory, at most 1 instance, scale to zero. The server reads PORT.
- Anyone may open it without signing in.
- Upload every file outside .git and docs/images, news.json.gz too. Check that no ignore file leaves one out.

Do not change, rewrite, reformat or "improve" any file, and do not push to the repository. Do not add a database, Firebase,
sign-in, analytics, a framework or other pages. Do not print or summarise the contents of news.json.gz. Do not switch on
billing and do not use a paid service. If the free tier can't run it as it is, stop and tell me why instead of working around it.

Before you deploy, run it once in your environment and check that /api/meta answers with 200. After that, deploy it, open the
address without being signed in, and give me: the address, the region, the memory, the highest number of instances, and how I
delete the app and its address.
```

## After it is up

- Open the address in a private window, on a computer and on a phone. Google's pages don't say whether an app is public at first.
- `curl -sI ADDRESS | grep -i -E "robots|content-security"` shows both headers.
- About names the right contact, and the header says 1 Nov–29 Dec 2026.
- Google pauses an app of the free tier when a quota runs out, and doesn't say how large the quotas are.
- Cloud Run keeps a log of the addresses that are opened, and a search is part of an address. Keep that log short.

**Taking one report out:** search the site for words of its headline, because other Sources may have the same report. Add each address, as its link has it, to `removed.txt` and deploy again. A browser may keep the old answer for an hour.

**Taking the site down:** ask Antigravity in the same conversation to delete the service and its `.cloud.run` address. Deleting only the service in the Cloud console leaves the address behind.

More from Google: [Starter Tier](https://docs.cloud.google.com/docs/starter-tier) and its [terms](https://cloud.google.com/terms/starter-tier-additional-terms-of-service).
