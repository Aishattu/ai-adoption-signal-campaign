# News Signal Tracker: AI Adoption Leads for AI Governance Companies

## The problem

Companies that sell AI governance and data security (like Sentra) have one great buying signal: a company that just rolled out AI. The moment a firm turns on Copilot, Claude or an AI platform, someone there has to worry about what that AI can see.

But that signal is hard to catch:

- **It's scattered.** Rollouts get announced on press wires, vendor customer pages and tech news sites, all on different days.
- **Most of it is noise.** Plenty of "AI" headlines are opinion pieces, product launches or funding news, not a real company deploying AI.
- **A headline isn't a lead.** You still need the right decision maker and an email that won't bounce.

## The solution

A daily agent that watches the news for companies adopting AI, checks each story is a real rollout, and turns it into a lead: company, decision maker, verified email and the news link.

Those leads then become the outreach. Each AI governance company on the target list gets a short email showing 3 fresh companies that just rolled out AI, with the contact and the source for each one.

## How it works

1. **Scrape the news.** `tools/scraper.py` checks 13 sources every day and keeps stories that mention AI adoption. Already-seen articles are skipped.
2. **Pull out the company.** `tools/extract_companies.py` finds the company in each story and looks up its domain. Companies already processed in earlier runs are skipped.
3. **Check it's a real rollout.** Each story is reviewed so only actual deployments make the list, not announcements, opinion pieces or vendors talking about themselves.
4. **Find the decision maker.** `tools/enrich.py` finds the right person (CEO, COO or IT lead) and confirms they still work there.
5. **Find and verify the email.** Emails go through a Clay waterfall (Icypeas, Enrow and others) and are only used if they come back valid.
6. **Write the outreach.** The best leads are packaged into an email for each AI governance company on the target list, with a send status so nothing goes out twice or to the wrong company.

`run.py` runs steps 1 to 4 in order and stops if any step fails, so it can run on a daily schedule.

## How the emails are drafted

The emails go to the go-to-market leader at each AI governance company on the target list (the CRO, the head of GTM, or the CEO at smaller teams). Each one is built from the same parts:

| Part | What it does |
|---|---|
| Subject | "3 companies rolling out AI this month". Says what's inside, no hype |
| Opener | A personal line only when there's a real reason, like congratulating a CRO who just joined. Otherwise it starts straight with the leads |
| The why | One line on why it matters: a company that just rolled out AI now has someone worrying about what that AI can see |
| 3 leads | For each company: what they rolled out and when, the decision maker's name, title and verified email, and the news link |
| How they were found | A short line on the agent that finds these every day, plus one more signal it could track for them (companies hiring for AI roles) |
| The offer | We can build campaigns like this for them. AI adoption news is just one play. The same system can watch for other signals that matter to their target audience |
| Ask | Are they open to a 15-minute call about building more campaigns like this to reach their target audience? |

The leads are the same for every recipient in a run. Only the name, the opener and the company name change. Before an email is marked ready, the recipient is checked: are they still in the role, is the email valid, and is the company still independent. Each row gets a send status (`READY` or `DO NOT SEND` with the reason), so nothing goes out twice or to the wrong company.

## Handover to SDRs

The email is written so the leads can go straight to the recipient's SDR team with no extra research. Each lead already answers the questions an SDR would ask before reaching out:

| SDR question | Answered by |
|---|---|
| Why this company, why now? | The rollout summary and date |
| Is it real? | The link to the original news story |
| Who do I contact? | The decision maker, checked as still in the role |
| How do I reach them? | A verified email that came back valid |
| What do I open with? | The rollout itself. The first line writes itself from the news |

A full run is saved as a CSV with all of these as columns, so an SDR team can load it into their CRM or sequencer as a list.

## Sources

| Type | Sites |
|---|---|
| Press release wires | PR Newswire, Business Wire, GlobeNewswire |
| AI vendor customer pages | OpenAI, Anthropic, Google Cloud, AWS, Microsoft |
| Enterprise AI news | VentureBeat, TechCrunch, AI Business, CIO Dive, CIO.com |

## Example output

From one run:

| Company | News | Contact |
|---|---|---|
| Ritholtz Wealth Management | Rolling out Claude across the whole firm | Co-Founder & CEO |
| Lititz Mutual Insurance | AI guidance for agents in underwriting and claims | VP Information Technology |
| MVB Bank | Adopted an AI platform for risk and compliance | President & CEO |

## Data rules

| Risk | How it's handled |
|---|---|
| Made-up data | Anything that can't be found is marked NOT FOUND, never guessed |
| Contact has left the company | Current role is checked before they're used |
| Bounced emails | Only emails that come back valid are used |
| Emailing the wrong company | Target companies are re-checked first (one was dropped after being acquired) |
| Duplicate leads | Seen articles and companies are tracked in `state/` |

## Files

| File | Purpose |
|---|---|
| `run.py` | Runs the pipeline in order |
| `tools/scraper.py` | Scrapes the 13 sources for AI adoption news |
| `tools/extract_companies.py` | Pulls company names and domains from each story |
| `tools/enrich.py` | Finds the decision maker and their email |
| `requirements.txt` | Python packages |

## Built with

Python · [Clay](https://www.clay.com) (people data and email waterfall) · [spaCy](https://spacy.io) · [feedparser](https://github.com/kurtmckee/feedparser) · [Claude](https://www.anthropic.com/claude)
