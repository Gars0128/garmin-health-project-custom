# Jarvis Health

**My Garmin showed me numbers. I wanted it to tell me what to do with them, so I built my own app for it.**

One tap on the watch scans last night, compares it with my own normal, and sends a short plan for the day to Telegram.

<p align="center">
  <img src="docs/demo.gif" width="400" alt="Jarvis Health running on a Garmin Venu 2: analysis, body scan, brain, heart, lungs and sleep screens">
</p>
<p align="center"><sub>Recorded in the Garmin simulator from an English demo build with made-up data.</sub></p>

## Why I built it

I have a Garmin Venu 2, and the built-in stats were not enough for me:

- **Too shallow.** I wanted sleep, stress, heart rate and activity read together, not as separate charts.
- **Too generic.** I wanted advice based on *my* usual values, not on an average person.
- **Too many steps.** I wanted to tap my watch and get an answer, with no computer involved.

So I made the app I wanted to use.

## Screens

| Body scan | Sleep stress | Heart | Sleep |
|:---:|:---:|:---:|:---:|
| <img src="docs/body.png" width="190" alt="Body scan screen"> | <img src="docs/stress.png" width="190" alt="Sleep stress screen"> | <img src="docs/heart.png" width="190" alt="Heart rate screen"> | <img src="docs/sleep.png" width="190" alt="Sleep screen"> |
| Energy now and four night metrics | Off my baseline, so it turns orange | Beats at my current heart rate | Last 7 nights against 7 hours |

## What it does

- **On the watch:** tap to analyse, then swipe to fly from the body into each organ.
- **In Telegram:** an animated card, a plain-language explanation and a plan of up to three steps. Commands: `/report`, `/week`, `/ask`.
- **In the background:** every 15 minutes it checks for a finished night, sustained high stress or a drained battery.

## How it works

```
Garmin Venu 2 (Monkey C) --> FastAPI on Vercel --> Telegram bot
                                  |      |
                     Garmin Connect      LLM (OpenAI-compatible API)
```

- **Code does the maths, the LLM only explains.** Scores, baselines, bedtime and warnings are calculated in Python. If the LLM is down, the report still arrives.
- **Personal baseline.** Each metric is compared with up to 30 previous days. A score of 60 means a usual night.
- **Fewer false alarms.** One metric off its baseline is an observation; several together are a warning.
- **Works before Garmin Connect syncs.** The server finds the night in 14 hours of raw watch samples.

## Problems I had to solve

- **Accidental taps sent the same report again and again.** Now there is one request at a time and no repeat within 30 minutes.
- **The night was missing until the phone synced.** The watch now sends raw samples, and the server finds the night itself.
- **The watch has no vector fonts and little memory.** Fonts and organ animations are pre-rendered into small frames.

## In numbers

| | |
|---|---|
| Night detection vs Garmin Connect, 16 nights | heart rate ±0.4 bpm, stress ±1.8 points on average |
| History sent by the watch | 14 hours, one sample every 6 minutes |
| Baseline | up to 30 days, 6 weighted metrics |
| Repeat protection | no second report within 30 minutes |

These come from one person's data, not a clinical study.

## Stack

Monkey C / Connect IQ, Python, FastAPI, Pillow, Telegram Bot API, Vercel.

## Run it

**Backend**

```bash
cd backend
python -m venv .venv
.venv/Scripts/activate        # Windows
pip install -r requirements.txt
cp .env.example .env          # fill in your own keys
uvicorn app.main:app --port 8787
```

**Watch**

1. Install the [Connect IQ SDK](https://developer.garmin.com/connect-iq/sdk/) and create a developer key.
2. Copy `watch/JarvisHealth/Secrets.mc.example` to `watch/JarvisHealth/source/Secrets.mc` and set your token.
3. Replace `your-backend.vercel.app` in `AlertService.mc` and `BriefService.mc`.
4. From `watch/JarvisHealth`, run `monkeyc -r -d venu2 -f monkey.jungle -o bin/JarvisHealth.prg -y <developer_key>`.
5. Copy the `.prg` file to `GARMIN/Apps` on the watch.

## Good to know

- The interface and code comments in this repository are in Russian, because I built it for myself. The demo above uses translated text.
- Keys, health data and my medical profile are not in this repository.
- The original source images for the body, heart and brain are not included. The lungs are based on NIH BioArt 231 (public domain).
- This is a personal project, not a medical device, and it is not affiliated with Garmin.
