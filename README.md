# Deadline Elf

An elf in an ugly sweater that turns flyers and links into a checked list of what is due. It reads the flyer, compares it with the official page, and wakes up every morning to check again.

Built for [Fly.io Hack-mas 2026](https://fly.io/hackmas/).

## Why
My phone is full of flyers for scholarships and contests. Many have dates that are missing, wrong or out of date, and I find out too late.

## What it does
1. Takes a photo, a PDF or a link.
2. Pulls out the deadline, who can apply, and the cost.
3. Opens the official page. If the deadline is not there, it picks the most promising link on the same site and looks there, up to two times.
4. Labels each fact **Confirmed**, **Different** or **Not found**, with the page's own words.
5. Every morning it re-checks what is due in the next 30 days and reports any date that moved.
6. Gives you a calendar file with reminders.

When the flyer and the page disagree, it uses the earlier date.

## How it runs on Fly.io
| Piece | Where |
|---|---|
| Web page, small API and SQLite list | One Sprite, which sleeps when nobody is using it |
| Reading flyers and pages | Gemini, through the Sprites **Google Gemini connector**, so no key is ever on the Sprite |
| Morning round | A Sprites automation at 7:00, Africa/Accra |

## What keeps it honest and safe
- **No invented dates from web pages.** The model must copy the exact words that state the deadline. Code then looks for those words on the page and throws the answer away if they are not there. This check cannot be done for photos or PDFs.
- **Private addresses are blocked.** Links are checked before opening and again after every redirect, so a flyer cannot send the elf to the connector gateway or another private machine.
- **Text on flyers is information, not orders.** The model has no tools. It can only fill in a form or pick a link from a numbered list.
- **The list is private.** Visitors see made-up samples. Adding needs a passcode.
- **Costs are capped** by a daily limit on model calls.

## Run it
Python 3.11 or newer. There is nothing to install.

```sh
python3 app.py                      # http://localhost:8080
python3 -m unittest discover -s tests
./deploy.sh YOUR_ORG                # puts it on a Sprite
```

The passcode is made on first run and kept in `data/passcode.txt` (on the Sprite: `~/elf-data/passcode.txt`). Away from a Sprite, set `ELF_GATEWAY` to a proxy that adds a Gemini key; the elf never handles the key itself.
