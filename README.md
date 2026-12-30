# TechPath

A web page on US jobs for business analysis, data, cybersecurity, tech GRC, IT audit, tech sales, sales operations and sales engineering. It updates itself once a day and is free to run on a public GitHub repository.

## Put it online

1. On GitHub, create a new **public** repository. Name it something like `techpath`.
2. Go to **Settings > Pages**. Under **Source**, choose **GitHub Actions**.
3. Unzip the download and open the folder. On the repository's main page, choose **uploading an existing file**. Drag in the **contents** of the folder, not the folder itself, then commit. `index.html` should sit at the top level of the repository.
4. Check that the `.github` folder arrived. Computers often hide it. If it's missing, choose **Add file > Create new file**, name it `.github/workflows/daily.yml`, paste in the text of `daily-workflow-copy.txt`, and commit.
5. Open the **Actions** tab. When the run has a green check, your address is `https://YOUR-USERNAME.github.io/techpath/`.

If a run failed because Pages wasn't on yet, open it and choose **Re-run all jobs**.

## Add it to an iPhone

Open your page in Safari, tap **Share**, then **Add to Home Screen**. It opens full screen with its own icon.

## Stay safe

- Turn on two-factor authentication for your GitHub account.
- In **Settings > Emails**, turn on **Keep my email addresses private** before you upload.
- Everything here is public, including past versions. Never add passwords, keys or personal details.
- The page needs no secret keys. Visitors' browsers load nothing from other sites.

## Privacy

The page has no accounts, forms, cookies, ads or trackers. Role choice, finished projects and the weekly plan stay in each visitor's browser. GitHub logs visitors' IP addresses for security. The Privacy section at the bottom of the page tells visitors this. If you add analytics or a form, update it.

## What updates by itself

| Part | Source | Updates |
|---|---|---|
| Posting trends, AI share | Indeed Hiring Lab | Daily check; Indeed publishes less often |
| Source comparisons | `data/compare.json` | Indeed and government hires daily; LinkedIn and others by hand, about once a month |
| Project order and reasons | Headlines, Indeed and the US list of exploited flaws | Daily |
| Project ideas | `data/projects.json` | By hand, about once a month |
| Headlines | Cybersecurity Dive, CIO Dive, CFO Dive, HR Dive, CyberScoop, SaaStr, Indeed Hiring Lab | Daily |
| AI headlines | Same news sites | Daily |
| AI risk and benefit figures | `data/ai.json` | By hand, about once a month |
| Cybersecurity and Tech Sales charts | `data/history.json` | By hand, once a year |
| Jobs, growth, pay, 2027 pay | `data/occupations.json` | By hand, about once a year |
| Survey, student, upcoming role and unemployment figures | `index.html` | By hand |

## Compare sources

The page works out each label from the numbers in `data/compare.json`. If a new number changes a label, the page shows **Needs Review**. Read the sources, update `takeaway`, then set `reviewed` to `agree`, `differ` or `single`.

## Change the news

Open `scripts/update.py`. `FEEDS` lists the sources, and `ROLES` lists the words that match a headline to a role.

## Change the projects

Each project in `data/projects.json` has `words`. When recent headlines contain them, the project moves up. Add a project by copying an entry and giving it a new `id`.

## See it on your computer

Run `python3 -m http.server` in this folder and open `http://localhost:8000`. Opening `index.html` directly won't load the charts.
