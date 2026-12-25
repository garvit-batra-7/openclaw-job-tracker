# Openclaw Jobs

A daily job search that runs on your own Linux computer with a free local AI model. Its default settings are for India.
It belongs to a set of [OpenClaw](https://docs.openclaw.ai) add-ons, but it does not need OpenClaw itself.

Every morning at 6 it collects openings from company career pages and Jooble, removes repeats, scores them against your
profile, and updates one Excel file per person. It only reads; it never applies for you.

Fixed rules do the scoring. The local model only reads each advert for facts, and each fact is checked against the advert.

## What you need

- Linux with systemd. Built and used on Ubuntu 24.04.
- Python 3.10 or newer, with `python3-venv`.
- About 4 GB of disk for the free local model. It was used with a 4 GB graphics card and 16 GB of RAM; without a graphics card it is slower.

## Install

1. Install [Ollama](https://ollama.com/download), then get the model:

   ```bash
   ollama pull qwen3.5:4b
   ```

2. Download this repository to a folder where it can stay, then run the installer:

   ```bash
   git clone https://github.com/garvit-batra-7/openclaw-job-tracker.git && cd openclaw-job-tracker
   ```

   ```bash
   ./install.py
   ```

3. Get a free key from [Jooble](https://jooble.org/api/about) and put it in `.env`.
   Without a key, only the company career pages are searched.

4. Edit `config.json`. It starts with two made-up people. Change one into you and delete the other,
   or keep one entry for each person at home.

   | Setting | Meaning |
   | --- | --- |
   | `workbook` | Name of the Excel file |
   | `experience_from`, `experience_to` | Dates of your full-time work. `null` means you still work |
   | `summary` | A few sentences: what you do, what you want, and what you have **not** done |
   | `queries` | What to search for on Jooble |
   | `roles` | `[pattern, points, label]`. Job titles you want, best first, up to 35 points. The first match counts, and other titles are dropped |
   | `exclude_title` | Titles to drop, separated by `\|` |
   | `skills` | Your skills, each with the ways an advert may write it |

   Patterns are regular expressions. In JSON, write `\\b` for a word edge.

5. Run `./install.py` again to start the daily search. To run it now:

   ```bash
   systemctl --user start openclaw-jobs.service
   ```

   The first run can take an hour or more on a small computer, because the model reads up to 60 adverts for each person.
   Later runs only read new ones.

You can run the installer as often as you like. It keeps your settings.
If the computer is off at 6, the search starts when you next sign in. Its log: `journalctl --user -u openclaw-jobs`

## The Excel file

It is saved in this folder, with these sheets: New Today, Best Matches, All Jobs, Filtered Out, Application Tracker
and Daily Summary. Your **Status** and **Notes** are kept every day. Close the file before 6 AM so your edits are saved first.

## Other settings

| Setting | Meaning |
| --- | --- |
| `best_match_score` | Lowest score for the Best Matches sheet |
| `max_ai_checks_per_candidate` | How many adverts the model reads for each person in a run |
| `boards` | Companies to check. The name is the last part of the address, such as `stripe` in `boards.greenhouse.io/stripe` |
| `places` | Career-page openings outside these places are dropped, separated by `\|` |
| `jooble_site`, `jooble_location`, `country_code` | Change these with `places` for another country, such as `us.jooble.org`, `United States`, `US` |

## Check the scoring rules

```bash
.venv/bin/python test_score.py
```

## Privacy

`config.json`, `.env` and the workbooks stay on your computer, and Git ignores them. Jooble receives your search words;
your profile text only goes to the local model.

## Update

```bash
git pull && ./install.py
```

## Remove

```bash
systemctl --user disable --now openclaw-jobs.timer
```

Then delete this folder, after saving the Excel files you want to keep.
