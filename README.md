# Jarvis Health

**A custom health assistant I built for my own Garmin Venu 2: a watch widget, a cloud backend and a Telegram bot.**

It compares last night with *my own* 30-day baseline, shows the result on the wrist as a "body scan", and sends a short plan for the day to Telegram.

<p align="center">
  <img src="watch/JarvisHealth/resources/drawables/body_good.png" height="230" alt="Body scan">
  <img src="watch/JarvisHealth/resources/drawables/brain_ok_0.png" height="190" alt="Sleep stress screen art">
  <img src="watch/JarvisHealth/resources/drawables/heart_low_0.png" height="190" alt="Sleep heart rate screen art">
  <img src="watch/JarvisHealth/resources/drawables/lungs_good_5.png" height="190" alt="Breathing screen art">
</p>
<p align="center"><sub>Artwork from the widget. Colour shows the state: green is good, blue is normal, orange needs attention.</sub></p>

## What it does

- **On the watch:** tap the reactor to run an analysis. The body fills up to the current Body Battery level, with stress, heart rate, breathing and sleep around it. Swipe to zoom into an organ.
- **In Telegram:** an animated card, a plain-language explanation and a plan of up to three steps. Commands: `/report`, `/week`, `/ask`.
- **In the background:** every 15 minutes the widget checks for a finished night, sustained high stress or a drained battery.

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

- The interface and code comments are in Russian: I built it for myself.
- Keys, health data and my medical profile are not in this repository.
- The original source images for the body, heart and brain are not included. The lungs are based on NIH BioArt 231 (public domain).
- This is a personal project, not a medical device, and it is not affiliated with Garmin.
